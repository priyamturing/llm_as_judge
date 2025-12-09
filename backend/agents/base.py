from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional, Type
import subprocess
from langchain_core.tools import BaseTool
from langchain_core.messages import SystemMessage, AIMessage, ToolMessage, HumanMessage
from langgraph.graph import END, StateGraph, MessagesState
from langgraph.prebuilt import ToolNode
from pydantic import BaseModel, Field

from backend.core.config import settings
from backend.core.context import AgentContext
from backend.core.logging import create_log_writer
from backend.llm.factory import LLMFactory
from backend.llm.registry import LLMRegistry


MAX_OUTPUT_LINES = 200


class ShellInput(BaseModel):
    """Input for the shell tool."""
    commands: str = Field(description="The shell command(s) to execute")


class SafeShellTool(BaseTool):
    """Shell tool with output truncation to prevent memory issues."""
    
    name: str = "terminal"
    description: str = "A Linux Shell. Use this to navigate the file system, read code, and query databases."
    args_schema: Type[BaseModel] = ShellInput
    max_lines: int = MAX_OUTPUT_LINES
    
    def _run(self, commands: str) -> str:
        try:
            result = subprocess.run(
                commands,
                shell=True,
                capture_output=True,
                text=True,
                timeout=120
            )
            output = result.stdout + result.stderr
        except subprocess.TimeoutExpired:
            return "Command timed out after 120 seconds."
        except Exception as e:
            return f"Error executing command: {str(e)}"
        
        lines = output.split('\n')
        if len(lines) > self.max_lines:
            truncated = '\n'.join(lines[:self.max_lines])
            truncated += f"\n\n... [OUTPUT TRUNCATED: Showing {self.max_lines} of {len(lines)} lines] ...\n"
            truncated += "Use more specific grep patterns or head/tail to see relevant portions."
            return truncated
        
        return output if output else "(no output)"
    
    async def _arun(self, commands: str) -> str:
        return self._run(commands)


class BaseAgent(ABC):
    name: str = "base"
    description: str = "Base agent class"
    default_model: str = "claude-sonnet-4-5"
    
    def __init__(self, context: AgentContext, model_name: Optional[str] = None):
        self.context = context
        self.model_name = model_name or self.default_model
        self.write_log = create_log_writer(context.log_file_path)
        self.step_count = 0
        
        model_config = LLMRegistry.get(self.model_name)
        if model_config:
            self.write_log(f"🤖 Using model: {model_config.display_name} ({self.model_name})", "INFO")
        else:
            self.write_log(f"⚠️ Model {self.model_name} not in registry, will attempt anyway", "WARNING")
    
    @abstractmethod
    def get_system_prompt(self) -> str:
        pass
    
    @abstractmethod
    def get_tools(self) -> List[Any]:
        pass
    
    def get_recursion_limit(self) -> int:
        return settings.DEFAULT_RECURSION_LIMIT
    
    def get_thinking_budget(self) -> int:
        config = LLMRegistry.get(self.model_name)
        if config and config.thinking_budget > 0:
            return config.thinking_budget
        return settings.THINKING_BUDGET
    
    def get_initial_human_message(self) -> str:
        return "Please begin your analysis."
    
    def create_shell_tool(self) -> SafeShellTool:
        return SafeShellTool(
            description=(
                "A Linux Shell. Use this to navigate the file system, read code, and query databases. "
                f"The codebase is located at: {self.context.codebase_root}. "
                f"Output is limited to {MAX_OUTPUT_LINES} lines - use specific grep patterns or head/tail for large outputs."
            )
        )
    
    def create_model(self, tools: List[Any]) -> Any:
        return LLMFactory.create(
            self.model_name,
            tools=tools,
            thinking_budget=self.get_thinking_budget()
        )
    
    def create_graph(self, tools: List[Any]):
        model = self.create_model(tools)
        
        def call_model(state: MessagesState):
            return {"messages": [model.invoke(state['messages'])]}

        def should_continue(state: MessagesState):
            return "tools" if state['messages'][-1].tool_calls else END

        workflow = StateGraph(MessagesState)
        workflow.add_node("agent", call_model)
        workflow.add_node("tools", ToolNode(tools))
        
        workflow.add_conditional_edges("agent", should_continue)
        workflow.add_edge("tools", "agent")
        workflow.set_entry_point("agent")
        
        return workflow.compile()
    
    def process_stream_event(self, msg: Any) -> Optional[str]:
        if isinstance(msg, AIMessage):
            self.step_count += 1
            self.write_log(f"\n{'─'*80}", "STEP")
            self.write_log(f"📍 STEP {self.step_count}: AGENT REASONING", "STEP")
            self.write_log(f"{'─'*80}", "STEP")
            
            if hasattr(msg, 'additional_kwargs') and 'thinking' in msg.additional_kwargs:
                thinking = msg.additional_kwargs['thinking']
                thinking_preview = thinking[:500] + "..." if len(thinking) > 500 else thinking
                self.write_log(f"🧠 Extended Thinking: {thinking_preview}", "THINKING")
            
            if msg.content:
                content_str = str(msg.content)
                content_preview = content_str[:500] + "..." if len(content_str) > 500 else content_str
                self.write_log(f"💭 Response: {content_preview}", "RESPONSE")
            
            if hasattr(msg, 'tool_calls') and msg.tool_calls:
                self.write_log(f"\n🔧 Tool Calls: {len(msg.tool_calls)}", "TOOL")
                for i, tool_call in enumerate(msg.tool_calls, 1):
                    self.write_log(f"  [{i}] Tool: {tool_call.get('name', 'unknown')}", "TOOL")
                    args = tool_call.get('args', {})
                    if 'commands' in args:
                        cmd = args['commands']
                        cmd_preview = cmd[:300] + "..." if len(cmd) > 300 else cmd
                        self.write_log(f"      Command: {cmd_preview}", "TOOL")
                    else:
                        args_preview = str(args)[:200] + "..." if len(str(args)) > 200 else str(args)
                        self.write_log(f"      Args: {args_preview}", "TOOL")
        
        elif isinstance(msg, ToolMessage):
            self.write_log(f"\n✅ Tool Result:", "RESULT")
            result_preview = str(msg.content)[:1000] + "..." if len(str(msg.content)) > 1000 else str(msg.content)
            self.write_log(f"   {result_preview}", "RESULT")
        
        return str(msg.content) if msg.content else None
    
    def run(self) -> str:
        tools = self.get_tools()
        app = self.create_graph(tools)
        
        inputs = {"messages": [
            SystemMessage(content=self.get_system_prompt()),
            HumanMessage(content=self.get_initial_human_message())
        ]}
        
        config = {"recursion_limit": self.get_recursion_limit()}
        final_output = ""
        
        self.write_log("="*80, "INFO")
        self.write_log(f"🔍 {self.name.upper()} ANALYSIS STARTED ({self.model_name})", "INFO")
        self.write_log("="*80 + "\n", "INFO")
        
        for event in app.stream(inputs, config=config, stream_mode="values"):
            msg = event['messages'][-1]
            output = self.process_stream_event(msg)
            if output:
                final_output = output
        
        self.write_log("\n" + "="*80, "INFO")
        self.write_log("✨ ANALYSIS COMPLETED", "INFO")
        self.write_log("="*80 + "\n", "INFO")
        self.write_log(f"📊 Total Steps: {self.step_count}", "INFO")
        self.write_log(f"📝 Report Length: {len(final_output)} characters\n", "INFO")
        
        final_output = self.post_process(final_output)
        
        return final_output
    
    def post_process(self, output: str) -> str:
        return output
