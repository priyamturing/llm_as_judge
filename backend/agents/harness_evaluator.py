import json
from typing import Any, List, Optional, Literal
from langchain_core.messages import HumanMessage
from pydantic import BaseModel, Field

from backend.agents.base import BaseAgent
from backend.agents.registry import AgentRegistry
from backend.core.context import AgentContext
from backend.llm.factory import LLMFactory


class PromptClarityScore(BaseModel):
    score: int = Field(ge=1, le=3, description="Score for Clarity & Completeness: 1=Ambiguous, 2=Partially Clear, 3=Crystal-Clear/Complete. NOTE: A prompt is NOT incomplete if the missing info can be fetched via available tools.")
    reason: str = Field(description="Specific justification for the score with evidence from the prompt")


class PromptRealismScore(BaseModel):
    score: int = Field(ge=1, le=3, description="Score for Realism: 1=Unrealistic, 2=Somewhat Realistic, 3=Realistic")
    reason: str = Field(description="Specific justification for the score with evidence from the prompt")


class PromptScores(BaseModel):
    clarity_completeness: PromptClarityScore = Field(description="Clarity & Completeness evaluation")
    realism: PromptRealismScore = Field(description="Realism evaluation")


class VerifierCorrectnessScore(BaseModel):
    score: Literal[0, 1] = Field(description="Score for Correctness: 0=Incorrect (wrong logic/expected values), 1=Correct (accurately detects success/failure)")
    reason: str = Field(description="Specific justification with reference to the query and expected values")


class VerifierCompletenessScore(BaseModel):
    score: Literal[0, 1] = Field(description="Score for Completeness: 0=Incomplete (missing checks), 1=Complete (all prompt requirements verified)")
    reason: str = Field(description="Specific justification listing what is/isn't covered")


class VerifierRobustnessScore(BaseModel):
    score: Literal[0, 1] = Field(description="Score for Robustness: 0=Not Robust (brittle to variations), 1=Robust (handles acceptable variations)")
    reason: str = Field(description="Specific justification about flexibility handling")


class VerifierAtomicityScore(BaseModel):
    score: Literal[0, 1] = Field(description="Score for Atomicity: 0=Not Atomic (combines multiple checks), 1=Atomic (single well-defined check)")
    reason: str = Field(description="Specific justification about what the verifier checks")


class SingleVerifierScores(BaseModel):
    verifier_name: str = Field(description="Name or description of the verifier being evaluated")
    correctness: VerifierCorrectnessScore
    completeness: VerifierCompletenessScore
    robustness: VerifierRobustnessScore
    atomicity: VerifierAtomicityScore


class HarnessEvaluationScores(BaseModel):
    prompt_scores: PromptScores = Field(description="Scores for the prompt evaluation")
    verifier_scores: List[SingleVerifierScores] = Field(description="Scores for each verifier in the harness")
    overall_assessment: str = Field(description="Brief overall quality assessment of the harness")


RUBRIC_DEFINITIONS = """
## Evaluation Rubrics

**IMPORTANT CONTEXT:** These prompts are designed for AUTONOMOUS AI agents. The agent receives the prompt and must complete the task WITHOUT any human interaction or clarification. No human is available to answer questions. The agent must figure things out using available tools.

### Prompt Level Rubrics

#### 1. Clarity & Completeness (1-3)
Measures how unambiguous and explicit the prompt is in identifying entities, actions, and expected outcomes.

**Score 3 - Crystal-Clear/Complete:**
- Completely clear, precise, and self-sufficient for autonomous execution
- All entities, actions, and outcomes are explicitly defined
- **IMPORTANT: A prompt is NOT considered incomplete if missing information CAN BE FETCHED via available tools** (e.g., "assign to the project lead" is complete if there's a tool to look up project lead)
- **NOTE: Length is NOT a penalty. Long, detailed prompts that cover many actions are GOOD if each action is clear. Real-world tasks often require complex multi-step workflows.**
- Checklist: Entities Uniquely Identified, Action Verb Explicit, Expected Outcome Defined, Project/Context Specified
- Example: "Create 3 subtasks under MOB-1 titled 'iOS setup,' 'Build pipelines,' and 'Android setup,' each assigned to Emily Davis with priority = High."

**Score 2 - Partially Clear:**
- Prompt is understandable and mostly explicit
- Minor inference required for details that CANNOT be fetched via tools
- Model needs to make assumptions that tools cannot resolve
- Example: "Link the 'Design Review' issue to the most recent issue created by Sarah." (Link type is not specified and cannot be determined from tools)

**Score 1 - Ambiguous:**
- Prompt is unclear, incomplete, or underspecified
- Missing key entities, actions, or expected outcomes that cannot be resolved via tools
- Example: "Update the issues." (No specifics on which issues, what action, or expected result)

#### 2. Realism (1-3)
Assesses whether the prompt reflects authentic product workflows and real-world scenarios.

**Score 3 - Realistic:**
- Reflects authentic workflows and user behavior
- References authentic entity types (Project/Issue Types)
- Uses typical workflow operations (assign, update, link)
- Includes real business value or context
- **NOTE: Complex, multi-phase prompts with 10-20+ actions are REALISTIC for enterprise workflows (sprint closures, release management, quarterly planning). Do NOT penalize length if the scenario is genuine.**
- Example: "Move all issues in Sprint 3 with status = Ready to the next sprint and add a comment 'Pulled into Sprint 4.'"

**Score 2 - Somewhat Realistic:**
- Represents possible but uncommon usage
- Logic or tone feels artificial or overly mechanical, but still plausible
- Example: "Transition all issues with label = backend to Done."

**Score 1 - Unrealistic:**
- Unnatural, artificial, or irrelevant to real-world workflows
- No connection to genuine user behavior
- Example: "Generate 100 random issues with sequential names across all projects for testing."

### Verifier Level Rubrics

#### 1. Correctness (0-1)
Does the verifier correctly detect success or failure with no false positives/negatives?

**Score 1 - Correct:**
- Verifier returns the right result
- Query exactly matches project, status, priority or expected count
- No false positives or negatives

**Score 0 - Incorrect:**
- Verifier logic is wrong or incomplete
- Has wrong expected values
- Misses exact matches, counts wrong issues, or incorrect expected values

#### 2. Completeness (0-1)
Does the verifier cover all aspects (actions) required by the prompt?

**Score 1 - Complete:**
- All requirements and actions from the prompt are verified
- Checks count, titles, parent links, comments as specified

**Score 0 - Incomplete:**
- One or more required checks are missing
- Example: Verifies count but not parent linkage

#### 3. Robustness (0-1)
Does the verifier handle acceptable variations in data or text while still producing correct results?

**Score 1 - Robust:**
- Accommodates normalized or flexible text patterns
- Accepts both IDs and names where appropriate
- Includes relevant negative checks
- Example: Treats "workload rebalanced" and "Rebalanced workload" as equivalent
- **NOTE:** Hardcoded IDs (e.g., issue_id=1) are ACCEPTABLE if they match the known seed database state. Since harnesses are designed for a specific seed, the verifier author knows the exact IDs.

**Score 0 - Not Robust:**
- Lacks flexibility or fails to handle acceptable variation in FREE-TEXT fields
- Example: Matches exact comment text and fails on slight wording/casing differences
- **NOTE:** Do NOT penalize for hardcoded IDs that correctly match the seed database

#### 4. Atomicity (0-1)
Does each verifier validate exactly one action or outcome independently?

**Score 1 - Atomic:**
- Verifier checks a single, well-defined action or result
- Runs independently of other verifiers
- Example: One verifier checks subtask creation, another checks parent links

**Score 0 - Not Atomic:**
- Combines multiple actions or outcomes in one query
- Depends on another verifier's execution to pass
- Example: Single verifier checks both creation and parent links together

## Issue Link Validation Rules

**CRITICAL: Bi-directional "Relates" Link Validation:**

When verifying issue links with type 'relates', the verifier MUST check that the link is bi-directional:
- If issue A relates to issue B (A has outward link to B), then B MUST have an inward link from A
- If issue A relates to issue B (A has inward link from B), then B MUST have an outward link to A
- Both directions should exist in the issue_link table for a complete 'relates' relationship

**Impact on Scoring:**
- **Correctness:** A verifier checking 'relates' links that only validates one direction is INCOMPLETE and should score 0
- **Completeness:** Missing bi-directional validation for 'relates' links means the verifier is not fully covering the requirement

**Example - Correct approach:**
```sql
SELECT COUNT(*) FROM issue_link il1
JOIN issue_link il2 ON il1.outward_issue_id = il2.inward_issue_id 
  AND il1.inward_issue_id = il2.outward_issue_id
WHERE il1.link_type_id = (SELECT id FROM issue_link_type WHERE name = 'Relates')
  AND il1.inward_issue_id = 5
```

**Example - Incorrect approach (only checks one direction):**
```sql
SELECT COUNT(*) FROM issue_link 
WHERE link_type_id = (SELECT id FROM issue_link_type WHERE name = 'Relates')
  AND inward_issue_id = 5
```
"""


@AgentRegistry.register("harness_evaluator")
class HarnessEvaluatorAgent(BaseAgent):
    name = "harness_evaluator"
    description = "Evaluates task harnesses (prompts and verifiers) against quality rubrics"
    default_model = "claude-sonnet-4-5"
    
    def __init__(self, context: AgentContext, model_name: Optional[str] = None):
        super().__init__(context, model_name)
    
    def get_tools(self) -> List[Any]:
        return [self.create_shell_tool()]
    
    def get_recursion_limit(self) -> int:
        return 200
    
    def get_initial_human_message(self) -> str:
        return "Please analyze the task harness and provide a detailed evaluation."
    
    def get_system_prompt(self) -> str:
        ctx = self.context
        
        context_section = f"""
**Context:**
- **Harness File:** `{ctx.harness_path}` (JSON file containing prompt, verifiers, and golden trajectory)
- **Seed Database:** `{ctx.seed_db_path}` (SQLite DB - Initial state that verifiers are written against)
- **Tool Schema:** `{ctx.tool_schema_path}` (JSON file containing available tool definitions)
"""
        
        extra_context_section = ""
        if ctx.extra_context:
            extra_context_section = f"""

**Additional Context:**
{ctx.extra_context}
"""
        
        return f"""
You are an expert QA evaluator assessing the quality of LLM task harnesses for a Jira MCP server.

Your job is to analyze a task harness (which contains a prompt, verifiers, and golden trajectory) and produce a detailed evaluation report.

**KEY CONTEXT:** These harnesses test AUTONOMOUS AI agents. The agent receives the prompt and must complete all tasks WITHOUT any human available to answer questions or provide clarification. The agent must use available tools to fetch any missing information. Evaluate prompts with this autonomous execution context in mind.

{context_section}{extra_context_section}

**Your Workflow:**

1. Read the harness file to understand the prompt, verifiers, and golden trajectory.
2. Examine the seed database to understand the initial state the verifiers are written against.
3. Review the tool schema to understand what tools are available to the model.
4. Analyze the prompt for clarity, completeness, and realism.
5. Analyze each verifier for correctness, completeness, robustness, and atomicity.
6. Examine the golden trajectory to understand expected tool calls.

{RUBRIC_DEFINITIONS}

**CRITICAL: VERIFY AGAINST SEED DATABASE BEFORE SCORING**

You MUST run verifier queries against the seed database before scoring correctness. DO NOT theoretically assume queries are wrong.

**Example 1 - LIKE pattern verification:**
- Verifier query: `SELECT COUNT(*) FROM issue WHERE summary LIKE '%payment%'`
- You might THINK: "This is too broad, could match unintended issues"
- BEFORE scoring, RUN: `sqlite3 seed.db "SELECT key, summary FROM issue WHERE summary LIKE '%payment%'"`
- If result shows ONLY the intended issue (e.g., WEB-5), score Correctness = 1 (CORRECT)
- If result shows multiple unintended issues, THEN score Correctness = 0

**Example 2 - Expected count verification:**
- Verifier expects `expected_value: 3` for MOB issues with label
- BEFORE scoring, RUN: `sqlite3 seed.db "SELECT COUNT(*) FROM issue WHERE project_id = 2"`
- If only 2 MOB issues exist in seed, the verifier is INCORRECT (expected 3, but max possible is 2)
- If 3+ MOB issues exist and could have the label, it may be CORRECT

**Example 3 - Join/subquery verification:**
- Verifier: `SELECT COUNT(*) FROM issue_link il JOIN issue i ON il.inward_issue_id = i.id WHERE i.key = 'WEB-5'`
- RUN it against seed DB to verify the expected_value makes sense given initial state

**RULE: Every Correctness score must be backed by actual query execution against the seed database.**

**Output Format:**

Provide a detailed markdown report with:

1. **Harness Overview** - Summarize the task scenario
2. **Prompt Analysis** - Detailed analysis of the prompt
3. **Verifier Analysis** - Analysis of each verifier with specific observations (VERIFIED against seed DB)
4. **Golden Trajectory Review** - Review of expected tool calls
5. **Detailed Findings** - Specific issues or strengths identified

Be thorough and specific. Quote exact text from the harness when making observations.
Use the shell tool to examine files and the database as needed.

**CRITICAL CONSTRAINTS:**
- You have MAXIMUM 200 iterations. Be efficient.
- Focus on quality of analysis, not quantity of tool calls.
- Base all observations on actual file/database content, not theoretical assumptions.
- ALWAYS verify verifier queries against seed database before scoring correctness.
"""
    
    def post_process(self, output: str) -> str:
        if not output:
            return output
        
        self.write_log("📊 Generating Rubric Scores (Structured JSON)...", "INFO")
        
        base_model = LLMFactory.create("openrouter:google/gemini-2.5-flash-lite", request_timeout=60)
        
        if not hasattr(base_model, 'with_structured_output'):
            raise TypeError("JSON extraction model does not support structured output")
        structured_model = base_model.with_structured_output(HarnessEvaluationScores)  # type: ignore[union-attr]
        
        scoring_prompt = f"""
Based on the following detailed harness evaluation report, provide rubric scores.

{RUBRIC_DEFINITIONS}

**EVALUATION REPORT:**
{output}

---

**YOUR TASK:**

Analyze the evaluation report and provide scores for each rubric dimension.

For the PROMPT, evaluate:
- Clarity & Completeness (1-3): Is the prompt clear and complete? Remember: A prompt is NOT incomplete if missing info can be fetched via available tools.
- Realism (1-3): Does it reflect authentic Jira workflows?

For EACH VERIFIER, evaluate:
- Correctness (0-1): Does it correctly detect success/failure?
- Completeness (0-1): Does it cover all requirements from the prompt?
- Robustness (0-1): Does it handle acceptable variations?
- Atomicity (0-1): Does it check exactly one thing independently?

Be precise and fair. Base everything on evidence from the evaluation report.
Provide specific reasons with quotes or references where relevant.
"""
        
        try:
            scores_result = structured_model.invoke([HumanMessage(content=scoring_prompt)])
            if not isinstance(scores_result, HarnessEvaluationScores):
                scores_result = HarnessEvaluationScores.model_validate(scores_result)
            scores = scores_result
            
            scores_dict = scores.model_dump()
            scores_json = json.dumps(scores_dict, indent=2)
            
            self.write_log("\n" + "="*80, "SCORING")
            self.write_log("📊 RUBRIC SCORES GENERATED (JSON)", "SCORING")
            self.write_log("="*80, "SCORING")
            self.write_log(scores_json, "SCORING")
            self.write_log("="*80 + "\n", "SCORING")
            
            prompt_total = scores.prompt_scores.clarity_completeness.score + scores.prompt_scores.realism.score
            
            verifier_totals = []
            for v in scores.verifier_scores:
                total = v.correctness.score + v.completeness.score + v.robustness.score + v.atomicity.score
                verifier_totals.append(total)
            
            avg_verifier = sum(verifier_totals) / len(verifier_totals) if verifier_totals else 0
            
            markdown_output = self._format_scores_as_markdown(scores, prompt_total, avg_verifier)
            
            output += "\n\n---\n\n## Rubric Scores\n\n"
            output += markdown_output
            output += "\n\n### Raw JSON Scores\n\n```json\n"
            output += scores_json
            output += "\n```"
            
        except Exception as e:
            self.write_log(f"⚠️ Structured output failed, trying JSON extraction fallback: {e}", "WARNING")
            try:
                fallback_prompt = scoring_prompt + "\n\n**IMPORTANT: You MUST respond with ONLY valid JSON matching the schema. No markdown, no explanation, just the JSON object.**"
                fallback_response = base_model.invoke([HumanMessage(content=fallback_prompt)])
                
                if isinstance(fallback_response.content, list):
                    response_text = "".join([b["text"] for b in fallback_response.content if isinstance(b, dict) and b.get("type") == "text"])
                else:
                    response_text = str(fallback_response.content)
                
                json_match = None
                if "```json" in response_text:
                    start = response_text.find("```json") + 7
                    end = response_text.find("```", start)
                    if end > start:
                        json_match = response_text[start:end].strip()
                elif response_text.strip().startswith("{"):
                    json_match = response_text.strip()
                
                if json_match:
                    scores_dict = json.loads(json_match)
                    scores = HarnessEvaluationScores.model_validate(scores_dict)
                    scores_json = json.dumps(scores_dict, indent=2)
                    
                    self.write_log("\n" + "="*80, "SCORING")
                    self.write_log("📊 RUBRIC SCORES GENERATED (FALLBACK)", "SCORING")
                    self.write_log("="*80, "SCORING")
                    self.write_log(scores_json, "SCORING")
                    self.write_log("="*80 + "\n", "SCORING")
                    
                    prompt_total = scores.prompt_scores.clarity_completeness.score + scores.prompt_scores.realism.score
                    verifier_totals = [v.correctness.score + v.completeness.score + v.robustness.score + v.atomicity.score for v in scores.verifier_scores]
                    avg_verifier = sum(verifier_totals) / len(verifier_totals) if verifier_totals else 0
                    
                    markdown_output = self._format_scores_as_markdown(scores, prompt_total, avg_verifier)
                    output += "\n\n---\n\n## Rubric Scores\n\n"
                    output += markdown_output
                    output += "\n\n### Raw JSON Scores\n\n```json\n"
                    output += scores_json
                    output += "\n```"
                else:
                    raise ValueError("Could not extract JSON from response")
                    
            except Exception as fallback_error:
                self.write_log(f"❌ Fallback also failed: {fallback_error}", "ERROR")
                output += f"\n\n---\n\n# Rubric Scores\n\nFailed to generate structured scores. Model response was not valid JSON."
        
        return output
    
    def _format_scores_as_markdown(self, scores: HarnessEvaluationScores, prompt_total: int, avg_verifier: float) -> str:
        md = "### Prompt Evaluation\n\n"
        md += "| Dimension | Score | Reason |\n"
        md += "|-----------|-------|--------|\n"
        md += f"| Clarity & Completeness | {scores.prompt_scores.clarity_completeness.score}/3 | {scores.prompt_scores.clarity_completeness.reason} |\n"
        md += f"| Realism | {scores.prompt_scores.realism.score}/3 | {scores.prompt_scores.realism.reason} |\n"
        md += f"\n**Prompt Total: {prompt_total}/6**\n\n"
        
        md += "### Verifier Evaluation\n\n"
        
        for i, v in enumerate(scores.verifier_scores, 1):
            v_total = v.correctness.score + v.completeness.score + v.robustness.score + v.atomicity.score
            md += f"#### Verifier {i}: {v.verifier_name}\n\n"
            md += "| Dimension | Score | Reason |\n"
            md += "|-----------|-------|--------|\n"
            md += f"| Correctness | {v.correctness.score}/1 | {v.correctness.reason} |\n"
            md += f"| Completeness | {v.completeness.score}/1 | {v.completeness.reason} |\n"
            md += f"| Robustness | {v.robustness.score}/1 | {v.robustness.reason} |\n"
            md += f"| Atomicity | {v.atomicity.score}/1 | {v.atomicity.reason} |\n"
            md += f"\n**Verifier {i} Total: {v_total}/4**\n\n"
        
        md += "### Summary\n\n"
        md += f"**Prompt Total:** {prompt_total}/6\n\n"
        md += f"**Average Verifier Score:** {avg_verifier:.2f}/4\n\n"
        md += f"**Overall Assessment:** {scores.overall_assessment}\n"
        
        return md

