from typing import Any, List, Optional
from langchain_core.messages import HumanMessage

from backend.agents.base import BaseAgent
from backend.agents.registry import AgentRegistry
from backend.core.context import AgentContext
from backend.llm.factory import LLMFactory


@AgentRegistry.register("forensic")
class ForensicAgent(BaseAgent):
    name = "forensic"
    description = "Analyzes failed agent runs to identify root causes of failures"
    default_model = "claude-sonnet-4-5"
    
    def __init__(self, context: AgentContext, model_name: Optional[str] = None):
        super().__init__(context, model_name)
    
    def get_tools(self) -> List[Any]:
        return [self.create_shell_tool()]
    
    def get_initial_human_message(self) -> str:
        return "Please analyze the failed agent run and provide a detailed forensic report."
    
    def get_system_prompt(self) -> str:
        ctx = self.context
        
        context_section = f"""
    **Context:**
    - **Trace File:** `{ctx.trace_path}` (Contains the failure logs)"""
        
        if ctx.db_path:
            context_section += f"""
    - **Database:** `{ctx.db_path}` (Sqlite DB - Final State)"""
        
        context_section += f"""
    - **Codebase:** `{ctx.codebase_root}`
    """
        
        workflow_section = """
    **Your Workflow:**
    1. Read the Trace: `cat {trace_path}` to see the Failed Verifiers.""".format(trace_path=ctx.trace_path)
        
        if ctx.db_path:
            workflow_section += f"""
    2. Check the DB: Use sqlite3 from the shell. 
       *   Command: `sqlite3 -line {ctx.db_path} "SELECT * FROM issue WHERE..."`
       *   Note: Always use `-line` or `-header` for readable output.
    3. Find the Bug: Grep the codebase for the relevant functions.
       *   Command: `grep -r "def function_name" {ctx.codebase_root}`"""
        else:
            workflow_section += f"""
    2. Find the Bug: Grep the codebase for the relevant functions.
       *   Command: `grep -r "def function_name" {ctx.codebase_root}`"""
        
        db_note = ""
        if ctx.db_path:
            db_note = """
    The trajectory was generated with a DB-based state that matches the default seed database in the file jira.db (available at the root of the project). A database with the final state is available for analysis."""
        
        extra_context_section = ""
        if ctx.extra_context:
            extra_context_section = f"""
    
    **Additional Context:**
    {ctx.extra_context}
    """
        
        return f"""
    You are a Forensic Judge analyzing a failed Agent run.
    
    Analyze the trajectory and find out why the model failed to pass the verifiers. Focus on what the MODEL did wrong, NOT the tools or codebase.{db_note}
    
    {context_section}
    {workflow_section}{extra_context_section}
    
    Output a detailed Markdown report explaining the failure.

    **CRITICAL CONSTRAINTS:**
    - You have MAXIMUM 200 iterations. FINISH your analysis within this limit.
    - Be efficient. Get to the point quickly. Don't over-explore.
    
    **FOCUS AREAS (in order of priority):**
    1. **Model Failure**: What did the model do wrong? What mistake did it make?
    2. **Prompt Understanding**: Did the model misunderstand the prompt/requirements?
    3. **Verifier Logic**: Why exactly did the verifier fail? What was expected vs actual?
    
    **DO NOT WASTE TIME ON:**
    - Checking if tools work correctly (assume they work unless error is obviously weird)
    - Exploring the codebase extensively (only if something truly unexpected happens)
    - Suggesting tool improvements (tools are fine, model usage is the problem)
    
    **ANALYSIS APPROACH:**
    - Read the trace, find failed verifiers, identify the gap between expected and actual
    - Focus on the MODEL's decisions and actions that led to failure
    - Be direct: "Model failed because X" not "There might be an issue with Y"
    
    **LINK TYPES (for reference):**
    - A blocked by B: A=inward, B=outward
    - A caused by B: A=inward, B=outward  
    - A subtask of B: A=inward, B=outward
    - A duplicated by B: A=inward, B=outward
    - Relates: either direction valid
    """
    
    def post_process(self, output: str) -> str:
        if not output:
            return output
        
        self.write_log("📝 Generating Final Summary...", "INFO")
        
        try:
            summary_model = LLMFactory.create(self.model_name)
        except Exception:
            summary_model = LLMFactory.create("claude-sonnet-4-5")
        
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
        {output}
        """
        
        try:
            summary_response = summary_model.invoke([HumanMessage(content=summary_prompt)])
            
            if isinstance(summary_response.content, list):
                summary_text = "".join([block.get("text", "") for block in summary_response.content if block.get("type") == "text"])
            else:
                summary_text = str(summary_response.content)
            
            self.write_log("\n" + "="*80, "SUMMARY")
            self.write_log("📑 FINAL SUMMARY GENERATED", "SUMMARY")
            self.write_log("="*80, "SUMMARY")
            self.write_log(summary_text, "SUMMARY")
            self.write_log("="*80 + "\n", "SUMMARY")
            
            output += "\n\n---\n\n# Final Summary\n\n" + summary_text
            
            self.write_log("\n🔄 Simplifying summary for better understanding...", "INFO")
            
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
                
                self.write_log("\n" + "="*80, "SUMMARY")
                self.write_log("✨ SIMPLIFIED SUMMARY GENERATED", "SUMMARY")
                self.write_log("="*80, "SUMMARY")
                self.write_log(simplified_text, "SUMMARY")
                self.write_log("="*80 + "\n", "SUMMARY")
                
                output += "\n\n---\n\n# Simplified Summary\n\n" + simplified_text
                
            except Exception as e:
                print(f"❌ Failed to generate simplified summary: {e}")
                output += f"\n\n---\n\n# Simplified Summary\n\nFailed to generate simplified summary: {e}"
            
        except Exception as e:
            print(f"❌ Failed to generate summary: {e}")
            output += f"\n\n---\n\n# Final Summary\n\nFailed to generate summary: {e}"
        
        return output
