import os
import re
import asyncio
import logging
from typing import Any, List, Optional

from langchain_core.messages import SystemMessage, AIMessage, ToolMessage, HumanMessage
from langgraph.graph import END, StateGraph, MessagesState
from langgraph.prebuilt import ToolNode
from mcp.client.streamable_http import streamablehttp_client
from mcp.client.session import ClientSession
from langchain_mcp_adapters.tools import load_mcp_tools
from tenacity import (
    retry,
    stop_after_attempt,
    wait_exponential_jitter,
    retry_if_exception_type,
    before_sleep_log,
)
from anthropic import InternalServerError, RateLimitError, APIError, APIConnectionError, APITimeoutError

from backend.agents.base import BaseAgent
from backend.agents.registry import AgentRegistry
from backend.core.context import AgentContext
from backend.core.config import settings
from backend.llm.factory import LLMFactory


logger = logging.getLogger(__name__)


@AgentRegistry.register("mcp_tool")
class MCPToolAgent(BaseAgent):
    name = "mcp_tool"
    description = "Performs deep QA testing of MCP tools with code coverage analysis"
    default_model = "claude-sonnet-4-5"
    
    def __init__(
        self, 
        context: AgentContext, 
        model_name: Optional[str] = None,
        tool_name: Optional[str] = None, 
        database_id: str = "default"
    ):
        super().__init__(context, model_name)
        self.tool_name = tool_name
        self.database_id = database_id
        self._resolve_database_id()
    
    def _resolve_database_id(self):
        if self.database_id is None:
            self.database_id = "default"
        
        if not self.context.db_path and self.database_id != "default":
            self.context.db_path = os.path.join(
                self.context.codebase_root, 
                "mcp_databases", 
                f"jira_mcp_{self.database_id}.db"
            )
        
        if self.context.db_path and self.database_id == "default":
            match = re.search(r'jira_mcp_([a-f0-9\-]+)\.db', self.context.db_path)
            if match:
                self.database_id = match.group(1)
    
    def get_recursion_limit(self) -> int:
        return settings.MCP_RECURSION_LIMIT
    
    def get_thinking_budget(self) -> int:
        return 10000
    
    def get_tools(self) -> List[Any]:
        return [self.create_shell_tool()]
    
    def get_initial_human_message(self) -> str:
        if self.tool_name:
            return f"Please start the deep analysis of the MCP tool: {self.tool_name}"
        return "Please start the deep analysis of the MCP tool."
    
    def get_system_prompt(self) -> str:
        ctx = self.context
        
        tool_focus_section = ""
        if self.tool_name:
            tool_focus_section = f"""
**PRIMARY OBJECTIVE:**
You must strictly focus your analysis on the tool named: **`{self.tool_name}`**.
Do not waste time analyzing other tools unless they are directly relevant to `{self.tool_name}`.
"""
        
        extra_context_section = ""
        if ctx.extra_context:
            extra_context_section = f"""
**ADDITIONAL CONTEXT:**
{ctx.extra_context}
"""
        
        db_note = f"""
**DATABASE INFORMATION:**
- **Default DB (seed data):** `{ctx.codebase_root}/jira.db` - This contains the initial Jira data. ⚠️ NEVER MODIFY THIS!
- **MCP Database (test isolation):** `{ctx.codebase_root}/mcp_databases/jira_mcp_{self.database_id}.db`

**CRITICAL - HOW THE MCP DATABASE WORKS:**
1. The MCP Database **DOES NOT EXIST BEFORE YOUR FIRST TOOL CALL**.
2. On your FIRST tool call, the MCP server will:
   - Copy the default `jira.db` to `mcp_databases/jira_mcp_{self.database_id}.db`
   - Execute your tool call against this NEW isolated database
3. ALL subsequent tool calls in this session use the SAME isolated database.
4. This gives you a clean, isolated test environment.

**TO QUERY THE DATABASE:**
Use the shell tool with sqlite3:
```bash
sqlite3 {ctx.codebase_root}/mcp_databases/jira_mcp_{self.database_id}.db "SELECT * FROM issue LIMIT 5;"
```

**Context:**
- Codebase Root: `{ctx.codebase_root}`
"""

        return f"""
You are a SENIOR QA ENGINEER with 10+ years of experience testing Jira systems and APIs.

{tool_focus_section}
{extra_context_section}

**YOUR MISSION:** Achieve 100% code coverage and test every possible scenario for the MCP tool.

**TESTING APPROACH:**
- ✅ DO perform MANUAL testing by calling the actual MCP tool directly
- ✅ DO create your own test scenarios based on the implementation
- ✅ DO verify behavior by calling the tool and inspecting results yourself

{db_note}

**Available Tools:**
- **MCP Tools**: For calling and testing the tool `{self.tool_name}`
- **Shell Tool**: For exploring codebase, querying database with sqlite3

You have a recursion limit of 500 steps.
"""
    
    def run(self) -> str:
        return asyncio.run(self._run_async())
    
    async def _run_async(self) -> str:
        self.write_log(f"🔌 Connecting to MCP at {settings.MCP_SERVER_URL} with x-database-id: {self.database_id}", "INFO")
        
        headers = {"x-database-id": self.database_id}
        
        async with streamablehttp_client(settings.MCP_SERVER_URL, headers=headers) as (read, write, _):
            async with ClientSession(read, write) as session:
                await session.initialize()
                
                mcp_tools = await load_mcp_tools(session)
                self.write_log(f"📦 Loaded {len(mcp_tools)} MCP tools", "INFO")
                
                shell_tool = self.create_shell_tool()
                all_tools = [shell_tool] + mcp_tools
                
                model = self._create_model_with_retry(all_tools)
                app = self._create_async_graph(model, all_tools)
                
                inputs = {"messages": [
                    SystemMessage(content=self.get_system_prompt()),
                    HumanMessage(content=self.get_initial_human_message())
                ]}
                
                config = {"recursion_limit": self.get_recursion_limit()}
                pre_quality_check_output = ""
                post_quality_check_output = ""
                quality_check_done = False
                current_state = inputs
                
                self.write_log("\n" + "="*80, "INFO")
                self.write_log(f"🔍 DEEP MCP ANALYSIS STARTED ({self.model_name}) - Tool: {self.tool_name}", "INFO")
                self.write_log("="*80 + "\n", "INFO")
                
                async for event in app.astream(current_state, config=config, stream_mode="values"):
                    msg = event['messages'][-1]
                    current_state = event
                    output = self.process_stream_event(msg)
                    if output:
                        pre_quality_check_output = output
                
                if self.step_count < 40 and not quality_check_done:
                    quality_check_done = True
                    self.write_log(f"\n{'='*80}", "QUALITY")
                    self.write_log(f"⚠️  QUALITY CHECK: Agent signaled done at step {self.step_count}", "QUALITY")
                    self.write_log(f"{'='*80}", "QUALITY")
                    
                    quality_check_message = HumanMessage(content=self._get_quality_check_prompt())
                    current_state['messages'].append(quality_check_message)
                    self.write_log("\n📝 Injecting quality check question and resuming analysis...\n", "QUALITY")
                    self.write_log(f"{'='*80}\n", "QUALITY")
                    
                    async for event in app.astream(current_state, config=config, stream_mode="values"):
                        msg = event['messages'][-1]
                        current_state = event
                        output = self.process_stream_event(msg)
                        if output:
                            post_quality_check_output = output
                
                if post_quality_check_output:
                    final_output = f"""# Initial Analysis Report

{pre_quality_check_output}

---

# Post-Quality Check Analysis

{post_quality_check_output}
"""
                else:
                    final_output = pre_quality_check_output
                
                return final_output
    
    def _create_model_with_retry(self, tools: List[Any]) -> Any:
        return LLMFactory.create(
            self.model_name,
            tools=tools,
            thinking_budget=self.get_thinking_budget()
        )
    
    def _create_async_graph(self, model, tools: List[Any]):
        write_log = self.write_log
        
        @retry(
            stop=stop_after_attempt(3),
            wait=wait_exponential_jitter(initial=1, max=10, jitter=2),
            retry=retry_if_exception_type((
                InternalServerError,
                RateLimitError,
                APIError,
                APIConnectionError,
                APITimeoutError
            )),
            before_sleep=before_sleep_log(logger, logging.WARNING),
            reraise=True
        )
        def call_model(state: MessagesState):
            try:
                write_log("🔄 Invoking model...", "INFO")
                result = model.invoke(state['messages'])
                return {"messages": [result]}
            except (InternalServerError, RateLimitError, APIError, APIConnectionError, APITimeoutError) as e:
                write_log(f"⚠️  API Error occurred: {type(e).__name__} - {str(e)}", "WARNING")
                raise
            except Exception as e:
                write_log(f"❌ Unexpected error: {type(e).__name__} - {str(e)}", "ERROR")
                raise

        def should_continue(state: MessagesState):
            last_message = state['messages'][-1]
            if last_message.tool_calls:
                return "tools"
            return END

        workflow = StateGraph(MessagesState)
        workflow.add_node("agent", call_model)
        workflow.add_node("tools", ToolNode(tools, handle_tool_errors=True))
        
        workflow.add_conditional_edges("agent", should_continue)
        workflow.add_edge("tools", "agent")
        workflow.set_entry_point("agent")
        
        return workflow.compile()
    
    def _get_quality_check_prompt(self) -> str:
        return """
STOP. Quality Gate Checkpoint.

As a senior QA engineer, ask yourself honestly:

1. **Code Coverage:** Have you read EVERY line of the tool's implementation?
2. **Manual Testing Completeness:** Happy paths, edge cases, error conditions?
3. **Database Verification:** Queried before and after every mutation?
4. **Jira Behavior:** Does tool behavior match real Jira API expectations?

If you cannot confidently answer YES to ALL of these, continue testing NOW.
"""
