from langchain_anthropic import ChatAnthropic
from langchain_community.tools import ShellTool
from langchain_core.messages import SystemMessage, AIMessage, ToolMessage, HumanMessage
from langgraph.graph import END, StateGraph, MessagesState
from langgraph.prebuilt import ToolNode
import logging
import os

logger = logging.getLogger(__name__)

def get_codebase_root():
    """Auto-determine the codebase root path"""
    possible_paths = [
        "/app/jira_mcp_codebase",
        os.path.join(os.getcwd(), "jira_mcp_codebase"),
        os.path.join(os.path.dirname(os.path.dirname(__file__)), "jira_mcp_codebase")
    ]
    
    for path in possible_paths:
        if os.path.exists(path):
            return path
    
    return possible_paths[0]

class AgentContext:
    def __init__(self, trace_path, db_path=None):
        self.trace_path = trace_path
        self.db_path = db_path
        self.codebase_root = get_codebase_root()

def create_agent_graph(context: AgentContext):
    
    shell_tool = ShellTool()
    shell_tool.description = (
        "A Linux Shell. Use this to navigate the file system, read code, and query databases. "
        f"The codebase is located at: {context.codebase_root}"
    )

    tools = [shell_tool]
    
    model = ChatAnthropic(
        model="claude-sonnet-4-5",
        temperature=1,
        thinking={
            "type": "enabled",
            "budget_tokens": 40000
        }
    ).bind_tools(tools)
    
    def call_model(state: MessagesState):
        return {"messages": [model.invoke(state['messages'])]}

    def should_continue(state: MessagesState):
        return "tools" if state['messages'][-1].tool_calls else END  # type: ignore[union-attr]

    workflow = StateGraph(MessagesState)
    workflow.add_node("agent", call_model)
    workflow.add_node("tools", ToolNode(tools))
    
    workflow.add_conditional_edges("agent", should_continue)
    workflow.add_edge("tools", "agent")
    workflow.set_entry_point("agent")
    
    return workflow.compile()

def run_analysis(trace_path, db_path=None, extra_context=None):
    """Called by the Celery Worker"""
    ctx = AgentContext(trace_path, db_path)
    app = create_agent_graph(ctx)
    
    context_section = f"""
    **Context:**
    - **Trace File:** `{trace_path}` (Contains the failure logs)"""
    
    if db_path:
        context_section += f"""
    - **Database:** `{db_path}` (Sqlite DB - Final State)"""
    
    context_section += f"""
    - **Codebase:** `{ctx.codebase_root}`
    """
    
    workflow_section = """
    **Your Workflow:**
    1. Read the Trace: `cat {trace_path}` to see the Failed Verifiers."""
    
    if db_path:
        workflow_section += f"""
    2. Check the DB: Use sqlite3 from the shell. 
       *   Command: `sqlite3 -line {db_path} "SELECT * FROM issue WHERE..."`
       *   Note: Always use `-line` or `-header` for readable output.
    3. Find the Bug: Grep the codebase for the relevant functions.
       *   Command: `grep -r "def function_name" {ctx.codebase_root}`"""
    else:
        workflow_section += f"""
    2. Find the Bug: Grep the codebase for the relevant functions.
       *   Command: `grep -r "def function_name" {ctx.codebase_root}`"""
    
    db_note = ""
    if db_path:
        db_note = """
    The trajectory was generated with a DB-based state that matches the default seed database in the file jira.db (available at the root of the project). A database with the final state is available for analysis."""
    
    extra_context_section = ""
    if extra_context:
        extra_context_section = f"""
    
    **Additional Context:**
    {extra_context}
    """
    
    system_prompt = f"""
    You are a Forensic Judge analyzing a failed Agent run.
    
    I want you to analyze this trajectory attached at the end and find out why the model failed to pass the verifiers. Deduce your analysis based on the verifiers. Why did the model not pass the failed verifier? I want a deep, detailed analysis.{db_note} All the tools used by the model are available in this repo only. So if you feel like there is something wrong with the tool, you can analyze that as well.
    
    {context_section}
    {workflow_section}{extra_context_section}
    
    Output a detailed Markdown report explaining the failure.

    **CRITICAL INSTRUCTIONS:**
    - You have a MAXIMUM of 100 steps to complete this analysis.
    - Be critical of efficiency. If the model wastes iterations, call it out.
    - **USE PARALLEL TOOL CALLS**: Whenever possible, call multiple tools in a single turn to save steps.
    - Do NOT offer "hand-holding" advice on how to use tools better unless the tool is fundamentally broken.
    - Focus on WHY the model failed to use the existing tools/logic correctly.
    - Do NOT suggest improvements to the tools unless necessary. Only suggest improvements if the tool is fundamentally broken.
    - While creating filters, model should use the filter in enhanced_search_get tool to check if the filter is valid, and it is getting the correct results. Based on the results, model should create the filter.
    - If you are saying A is blocked by B, then A is the inward and B is outward. Similarly, if A is caused by B then A is inward and B is outward.
    - For subtasks, If A is subtask of B then A is inward and B is outward
    - For relates either can be inward or outward, the verifier query needs to be flexible to check for both
    - If A is duplicated by B then A is inward and B is outward.
    """
    
    inputs = {"messages": [
        SystemMessage(content=system_prompt),
        HumanMessage(content="Please analyze the failed agent run and provide a detailed forensic report.")
    ]}
    
    config = {"recursion_limit": 100}
    final_output = ""
    
    step_count = 0
    print("\n" + "="*80)
    print("🔍 AGENT ANALYSIS STARTED (Claude Sonnet 4.5 with Extended Thinking)")
    print("="*80 + "\n")
    
    for event in app.stream(inputs, config=config, stream_mode="values"):
        msg = event['messages'][-1]
        
        if isinstance(msg, AIMessage):
            step_count += 1
            print(f"\n{'─'*80}")
            print(f"📍 STEP {step_count}: AGENT REASONING")
            print(f"{'─'*80}")
            
            # --- RECURSION LIMIT CHECKPOINT ---
            if step_count % 10 == 0:
                remaining_steps = 100 - step_count
                print(f"⚠️ CHECKPOINT: {step_count} steps used. {remaining_steps} steps remaining.")
                # Inject a reminder into the message history for the next turn
                inputs['messages'].append(
                    SystemMessage(content=f"SYSTEM UPDATE: You have used {step_count} steps. You have {remaining_steps} steps remaining. Please wrap up your analysis soon.")
                )
            
            if hasattr(msg, 'additional_kwargs') and 'thinking' in msg.additional_kwargs:
                thinking = msg.additional_kwargs['thinking']
                print(f"🧠 Extended Thinking: {thinking[:500]}..." if len(thinking) > 500 else f"🧠 Extended Thinking: {thinking}")
            
            if msg.content:
                content_str = str(msg.content)
                content_preview = content_str[:500] + "..." if len(content_str) > 500 else content_str
                print(f"💭 Response: {content_preview}")
            
            if hasattr(msg, 'tool_calls') and msg.tool_calls:
                print(f"\n🔧 Tool Calls: {len(msg.tool_calls)}")
                for i, tool_call in enumerate(msg.tool_calls, 1):
                    print(f"\n  [{i}] Tool: {tool_call.get('name', 'unknown')}")
                    args = tool_call.get('args', {})
                    if 'commands' in args:
                        for cmd in args['commands']:
                            print(f"      Command: {cmd}")
                    else:
                        print(f"      Args: {args}")
        
        elif isinstance(msg, ToolMessage):
            print(f"\n✅ Tool Result:")
            result_preview = str(msg.content)[:1000] + "..." if len(str(msg.content)) > 1000 else str(msg.content)
            print(f"   {result_preview}")
        
        if msg.content:
            final_output = msg.content
    
    print("\n" + "="*80)
    print("✨ AGENT ANALYSIS COMPLETED")
    print("="*80 + "\n")
    print(f"📊 Total Steps: {step_count}")
    print(f"📝 Report Length: {len(final_output)} characters\n")
    
    # --- FINAL SUMMARY STEP ---
    if final_output:
        print("📝 Generating Final Summary...")
        summary_model = ChatAnthropic(
            model="claude-sonnet-4-5",
            temperature=1,
            thinking={
                "type": "enabled",
                "budget_tokens": 40000
            }
        )
        
        summary_prompt = f"""
        Based on the following forensic analysis report, please write a short 3 paragraph comment on why the model failed.
        
        Here is the structure that you need to follow:
        
        Paragraph 1: What the model did correctly from the prompt
        Paragraph 2: What went wrong or what the model did wrong.
        Paragraph 3: What the model should have done to complete the task, start with "The model should have...", 
        
        No title needed.

        Tone: Plain and easy to read English. No complicated words. NO robotic language. No ambiguity.
        Style: Direct, to the point. Never repeat the same sentence again or overexplain anything, no beating around the bush. Straight to the point. Don't use any fancy words. All statements should be necessary and no fluff.
        
        Restricted: 
        - Never mention the verifiers. 
        - Do not use any dashes.
        - Do NOT suggest improvements to the tools unless they are fundamentally broken.
        
        Important patterns to always include: 
        - Model wastes multiple iterations doing the same exact mistake with the tool calls.
        - Iteration efficiency is paramount along with accuracy.
        - Bad efficiency MUST be criticised.
        - No "hand-holding" language.
        - Should not be more than 300 words, If you feel like you can be more concise, then do so.
        - Words are like currency, so use them wisely.
        - Be Specific don't generalize it.
        - Mistakes are absolute be is small or big, don't compare them.        

        REPORT CONTENT:
        {final_output}
        """
        
        try:
            summary_response = summary_model.invoke([HumanMessage(content=summary_prompt)])
            
            # Handle Anthropic's content block response
            if isinstance(summary_response.content, list):
                summary_text = "".join([block.get("text", "") for block in summary_response.content if block.get("type") == "text"])
            else:
                summary_text = str(summary_response.content)
            
            print("\n" + "="*80)
            print("📑 FINAL SUMMARY GENERATED")
            print("="*80)
            print(summary_text)
            print("="*80 + "\n")
            
            final_output += "\n\n---\n\n# Final Summary\n\n" + summary_text
            
            print("\n🔄 Simplifying summary for better understanding...")
            
            simplify_prompt = f"""
            Take the following summary and simplify it for easier understanding. Make it even more clear and straightforward. This will be sent to senior management, so no fluff, direct to the point, buisness talk.
            
            Requirements:
            - Use simple, everyday language
            - Break down complex ideas into bite-sized pieces
            - Keep the same 3 paragraph structure
            - Stay under 250 words
            - Remove any jargon or technical complexity
            - Be conversational but professional
            - Words are like currency, so use them wisely. 
            - Be Specific don't generalize it.
            - Mistakes are absolute be is small or big, don't compare them.        

            SUMMARY TO SIMPLIFY:
            {summary_text}
            """
            
            try:
                simplified_response = summary_model.invoke([HumanMessage(content=simplify_prompt)])
                
                if isinstance(simplified_response.content, list):
                    simplified_text = "".join([block.get("text", "") for block in simplified_response.content if block.get("type") == "text"])
                else:
                    simplified_text = str(simplified_response.content)
                
                print("\n" + "="*80)
                print("✨ SIMPLIFIED SUMMARY GENERATED")
                print("="*80)
                print(simplified_text)
                print("="*80 + "\n")
                
                final_output += "\n\n---\n\n# Simplified Summary\n\n" + simplified_text
                
            except Exception as e:
                print(f"❌ Failed to generate simplified summary: {e}")
                final_output += f"\n\n---\n\n# Simplified Summary\n\nFailed to generate simplified summary: {e}"
            
        except Exception as e:
            print(f"❌ Failed to generate summary: {e}")
            final_output += f"\n\n---\n\n# Final Summary\n\nFailed to generate summary: {e}"
            
    return final_output
