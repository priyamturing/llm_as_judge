import json
from typing import Any, List, Optional
from langchain_core.messages import HumanMessage
from pydantic import ValidationError

from backend.agents.base import BaseAgent
from backend.agents.registry import AgentRegistry
from backend.agents.schemas.evaluation import (
    PromptEvaluationScores,
    format_prompt_scores_as_prose,
)
from backend.core.context import AgentContext
from backend.llm.factory import LLMFactory


PROMPT_CHECKLIST_RUBRIC = """
## Prompt Evaluation Checklist

**IMPORTANT CONTEXT:** These prompts are designed for AUTONOMOUS AI agents. The agent receives the prompt and must complete the task WITHOUT any human interaction or clarification. No human is available to answer questions. The agent must figure things out using available tools.

### Clarity & Completeness Checklist

Measures how unambiguous and explicit the prompt is in identifying entities, actions, and expected outcomes.

| Item | Description | Pass Criteria |
|------|-------------|---------------|
| **Entities Uniquely Identified** | Does the prompt specify all necessary actors, objects, systems, or variables without ambiguity? | All entities are referenced by specific keys (WEB-8, MOB-2), full names, or can be uniquely resolved via available tools |
| **Action Verb Explicit** | Is the requested action stated clearly and unambiguously (e.g., "create," "delete," "update")? | Uses explicit action verbs like "create", "update", "delete", "move", "assign" - OR context makes the action unambiguous |
| **Expected Outcome Defined** | Does the prompt explain what the final result should accomplish or convey? | Each action specifies the expected end state (status=Done, assignee=John, priority=High) |
| **No Conflicting Instructions** | Is the prompt free from contradiction? | No instructions that contradict each other (e.g., "set to Done AND keep in To Do") |
| **Decision Criteria Specified** | When the prompt asks the model to choose, evaluate, or classify, does it clearly define the criteria? | If judgment is required, criteria are explicit (e.g., "select issues with story points < 8") - Mark PASS if no judgment is required |

### Realism Checklist

Assesses whether the prompt reflects authentic Jira workflows and real-world scenarios.

| Item | Description | Pass Criteria |
|------|-------------|---------------|
| **Uses Authentic Jira Semantics** | Prompt uses real Jira constructs (Projects, Boards, Sprints, Epics, Stories, Sub-tasks, issue link types) with correct hierarchy and realistic keys/names | References real Jira entities and fields (summary, description, assignee, labels, priority, story points) |
| **Uses Valid Jira Operations** | Actions match real Jira operations: create issues, transition statuses, move issues to sprint/backlog, assign, edit fields, link issues | All requested operations are supported by Jira API |
| **Feasible and Consistent** | Avoids asking Jira to do impossible admin/system things and avoids illogical states | No impossible operations (rewrite history, delete system fields) or illogical states (self-blocking, negative priority) |
| **Plausible Context** | The "why" matches real team behavior: releases, blockers, dependencies, handoffs, refinement, incidents, QA cycles, deadlines | Business context makes sense for a real team/organization |
| **Realistic Constraints** | Dates/durations match typical cadences (1–4 week sprints, day-level scheduling) and the amount of work requested isn't absurd | Timeframes and scale are reasonable for typical teams |

**IMPORTANT NOTES:**
- A prompt is NOT considered incomplete if missing information CAN BE FETCHED via available tools (e.g., "assign to the project lead" is complete if there's a tool to look up project lead)
- Length is NOT a penalty. Long, detailed prompts that cover many actions are GOOD if each action is clear.
- Complex, multi-phase prompts with 10-20+ actions are REALISTIC for enterprise workflows (sprint closures, release management)
"""


@AgentRegistry.register("prompt_evaluator")
class PromptEvaluatorAgent(BaseAgent):
    name = "prompt_evaluator"
    description = "Evaluates task prompts against quality checklist (no verifier evaluation)"
    default_model = "claude-sonnet-4-5"
    
    def __init__(self, context: AgentContext, model_name: Optional[str] = None):
        super().__init__(context, model_name)
        self.structured_scores: Optional[PromptEvaluationScores] = None
    
    def get_tools(self) -> List[Any]:
        return [self.create_shell_tool()]
    
    def get_recursion_limit(self) -> int:
        return 50
    
    def get_initial_human_message(self) -> str:
        return "Please analyze the task prompt and provide a detailed evaluation against the checklist."
    
    def get_system_prompt(self) -> str:
        ctx = self.context
        
        context_section = f"""
**Context:**
- **Harness File:** `{ctx.harness_path}` (JSON file containing prompt and golden trajectory - IGNORE verifiers section)
- **Seed Database:** `{ctx.seed_db_path}` (SQLite DB - Initial state before prompt execution)
- **Tool Schema:** `{ctx.tool_schema_path}` (JSON file containing available tool definitions)
"""
        
        extra_context_section = ""
        if ctx.extra_context:
            extra_context_section = f"""

**Additional Context:**
{ctx.extra_context}
"""
        
        return f"""
You are an expert QA evaluator assessing the quality of LLM task prompts for a Jira MCP server.

Your job is to analyze a task prompt and produce a detailed evaluation report against the checklist criteria.

**KEY CONTEXT:** These prompts test AUTONOMOUS AI agents. The agent receives the prompt and must complete all tasks WITHOUT any human available to answer questions or provide clarification. The agent must use available tools to fetch any missing information. Evaluate prompts with this autonomous execution context in mind.

{context_section}{extra_context_section}

**Your Workflow:**

1. Read the harness file to understand the prompt and golden trajectory (IGNORE the verifiers section).
2. Examine the seed database to understand the initial state.
3. Review the tool schema to understand what tools are available to the model.
4. For EACH checklist item, determine if the prompt passes or fails with specific evidence.

{PROMPT_CHECKLIST_RUBRIC}

**Output Format:**

Provide a detailed markdown report with:

1. **Prompt Overview** - Summarize what the prompt is asking the agent to do

2. **Clarity & Completeness Analysis** - For EACH of the 5 checklist items, use this EXACT format:

   ### Entities Uniquely Identified
   **Score:** PASS or FAIL
   **Reason:** [Specific justification with evidence from the prompt - REQUIRED]

   ### Action Verb Explicit
   **Score:** PASS or FAIL
   **Reason:** [Specific justification with evidence from the prompt - REQUIRED]

   ### Expected Outcome Defined
   **Score:** PASS or FAIL
   **Reason:** [Specific justification with evidence from the prompt - REQUIRED]

   ### No Conflicting Instructions
   **Score:** PASS or FAIL
   **Reason:** [Specific justification with evidence from the prompt - REQUIRED]

   ### Decision Criteria Specified
   **Score:** PASS or FAIL
   **Reason:** [Specific justification with evidence from the prompt - REQUIRED]

3. **Realism Analysis** - For EACH of the 5 checklist items, use this EXACT format:

   ### Uses Authentic Jira Semantics
   **Score:** PASS or FAIL
   **Reason:** [Specific justification with evidence from the prompt - REQUIRED]

   ### Uses Valid Jira Operations
   **Score:** PASS or FAIL
   **Reason:** [Specific justification with evidence from the prompt - REQUIRED]

   ### Feasible and Consistent
   **Score:** PASS or FAIL
   **Reason:** [Specific justification with evidence from the prompt - REQUIRED]

   ### Plausible Context
   **Score:** PASS or FAIL
   **Reason:** [Specific justification with evidence from the prompt - REQUIRED]

   ### Realistic Constraints
   **Score:** PASS or FAIL
   **Reason:** [Specific justification with evidence from the prompt - REQUIRED]

4. **Golden Trajectory Review** - Brief review of expected tool calls

5. **Overall Assessment** - Brief qualitative summary

**CRITICAL: Every score MUST have a Reason field with specific justification. Do not leave reasons empty.**

Be thorough and specific. Quote exact text from the prompt when making observations.
Use the shell tool to examine files and the database as needed.

**CRITICAL CONSTRAINTS:**
- You have MAXIMUM 200 iterations. Be efficient.
- Focus on PROMPT quality only - do NOT evaluate verifiers.
- Base all observations on actual file/database content, not theoretical assumptions.
"""
    
    def _convert_to_structured(self, raw_output: str, max_retries: int = 3) -> Optional[PromptEvaluationScores]:
        base_model = LLMFactory.create("openrouter:google/gemini-2.5-flash-lite", request_timeout=120)
        
        if not hasattr(base_model, 'with_structured_output'):
            raise TypeError("JSON extraction model does not support structured output")
        
        structured_model = base_model.with_structured_output(PromptEvaluationScores)  # type: ignore[union-attr]
        
        scoring_prompt = f"""
Based on the following prompt evaluation report, extract the scores AND reasons for each checklist item.

{PROMPT_CHECKLIST_RUBRIC}

**EVALUATION REPORT:**
{raw_output}

---

**YOUR TASK:**

Extract PASS/FAIL AND the specific reason for each checklist item based on the evaluation report above.

For **Clarity & Completeness**, extract for each item:
- passed: true/false
- reason: The specific justification from the report (REQUIRED - do not leave empty)

Items to extract (YOU MUST EXTRACT ALL 5 ITEMS):
1. Entities Uniquely Identified
2. Action Verb Explicit
3. Expected Outcome Defined
4. No Conflicting Instructions
5. Decision Criteria Specified

For **Realism**, extract for each item:
- passed: true/false
- reason: The specific justification from the report (REQUIRED - do not leave empty)

Items to extract (YOU MUST EXTRACT ALL 5 ITEMS):
1. Uses Authentic Jira Semantics
2. Uses Valid Jira Operations
3. Feasible and Consistent
4. Plausible Context
5. Realistic Constraints

**CRITICAL:** 
- The reason field is REQUIRED for every checklist item. Extract the actual reasoning from the report.
- YOU MUST PROVIDE SCORES FOR ALL 10 ITEMS (5 for Clarity & Completeness + 5 for Realism). Do not skip any items.
"""
        
        for attempt in range(max_retries):
            try:
                self.write_log(f"📊 Structured output attempt {attempt + 1}/{max_retries}...", "INFO")
                scores_result = structured_model.invoke([HumanMessage(content=scoring_prompt)])
                
                if not isinstance(scores_result, PromptEvaluationScores):
                    scores_result = PromptEvaluationScores.model_validate(scores_result)
                
                self.write_log("✅ Structured output extraction successful", "INFO")
                return scores_result
                
            except (ValidationError, Exception) as e:
                self.write_log(f"⚠️ Attempt {attempt + 1} failed: {e}", "WARNING")
                if attempt == max_retries - 1:
                    self.write_log("❌ All structured output attempts failed", "ERROR")
                    return None
        
        return None
    
    def post_process(self, output: str) -> str:
        if not output:
            return output
        
        self.write_log("📊 Converting to Structured Scores (with 3 retries)...", "INFO")
        
        scores = self._convert_to_structured(output, max_retries=3)
        
        if scores is None:
            output += "\n\n---\n\n## Structured Scores\n\n**FAILED:** Could not extract structured scores after 3 attempts."
            return output
        
        self.structured_scores = scores
        scores_dict = scores.model_dump()
        scores_json = json.dumps(scores_dict, indent=2)
        
        self.write_log("\n" + "="*80, "SCORING")
        self.write_log("📊 PROMPT SCORES GENERATED", "SCORING")
        self.write_log("="*80, "SCORING")
        self.write_log(scores_json, "SCORING")
        self.write_log("="*80 + "\n", "SCORING")
        
        markdown_output = self._format_scores_as_markdown(scores)
        
        output += "\n\n---\n\n## Structured Scores\n\n"
        output += markdown_output
        output += "\n\n### Raw JSON Scores\n\n```json\n"
        output += scores_json
        output += "\n```"
        
        return output
    
    def _format_scores_as_markdown(self, scores: PromptEvaluationScores) -> str:
        md = "### Clarity & Completeness\n\n"
        md += "| Item | Result | Reason |\n"
        md += "|------|--------|--------|\n"
        
        cc = scores.clarity_completeness
        items = [
            ("Entities Uniquely Identified", cc.entities_uniquely_identified),
            ("Action Verb Explicit", cc.action_verb_explicit),
            ("Expected Outcome Defined", cc.expected_outcome_defined),
            ("No Conflicting Instructions", cc.no_conflicting_instructions),
            ("Decision Criteria Specified", cc.decision_criteria_specified),
        ]
        
        cc_pass = 0
        for name, item in items:
            result = "✅ PASS" if item.passed else "❌ FAIL"
            if item.passed:
                cc_pass += 1
            reason = item.reason.replace("|", "\\|").replace("\n", " ")
            md += f"| {name} | {result} | {reason} |\n"
        
        md += f"\n**Clarity & Completeness Score: {cc_pass}/5**\n\n"
        
        md += "### Realism\n\n"
        md += "| Item | Result | Reason |\n"
        md += "|------|--------|--------|\n"
        
        r = scores.realism
        items = [
            ("Uses Authentic Jira Semantics", r.uses_authentic_jira_semantics),
            ("Uses Valid Jira Operations", r.uses_valid_jira_operations),
            ("Feasible and Consistent", r.feasible_and_consistent),
            ("Plausible Context", r.plausible_context),
            ("Realistic Constraints", r.realistic_constraints),
        ]
        
        r_pass = 0
        for name, item in items:
            result = "✅ PASS" if item.passed else "❌ FAIL"
            if item.passed:
                r_pass += 1
            reason = item.reason.replace("|", "\\|").replace("\n", " ")
            md += f"| {name} | {result} | {reason} |\n"
        
        md += f"\n**Realism Score: {r_pass}/5**\n\n"
        md += f"**Total Score: {cc_pass + r_pass}/10**\n\n"
        md += f"**Overall Assessment:** {scores.overall_assessment}\n"
        
        return md
    
    def get_structured_scores(self) -> Optional[PromptEvaluationScores]:
        return self.structured_scores
    
    def get_scores_as_prose(self) -> Optional[str]:
        if self.structured_scores is None:
            return None
        return format_prompt_scores_as_prose(self.model_name, self.structured_scores)

