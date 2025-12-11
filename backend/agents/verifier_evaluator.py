import json
from typing import Any, List, Optional
from langchain_core.messages import HumanMessage
from pydantic import ValidationError

from backend.agents.base import BaseAgent
from backend.agents.registry import AgentRegistry
from backend.agents.schemas.evaluation import (
    VerifierEvaluationScores,
    format_verifier_scores_as_prose,
)
from backend.core.context import AgentContext
from backend.llm.factory import LLMFactory


VERIFIER_RUBRIC_DEFINITIONS = """
## Verifier Evaluation Rubrics

### 1. Correctness (0-1)
Does the verifier correctly detect success or failure with no false positives/negatives?

**Score 1 - Correct:**
- Verifier returns the right result
- Query exactly matches project, status, priority or expected count
- No false positives or negatives

**Score 0 - Incorrect:**
- Verifier logic is wrong or incomplete
- Has wrong expected values
- Misses exact matches, counts wrong issues, or incorrect expected values

### 2. Completeness (0-1)
Does the verifier cover all aspects (actions) required by the prompt?

**Score 1 - Complete:**
- All requirements and actions from the prompt are verified
- Checks count, titles, parent links, comments as specified

**Score 0 - Incomplete:**
- One or more required checks are missing
- Example: Verifies count but not parent linkage

### 3. Robustness (0-1)
Does the verifier handle acceptable variations in data or text while still producing correct results?

**Score 1 - Robust:**
- Accommodates normalized or flexible text patterns
- Accepts both IDs and names where appropriate
- Includes relevant negative checks
- Example: Treats "workload rebalanced" and "Rebalanced workload" as equivalent
- **NOTE:** Hardcoded IDs (e.g., issue_id=1) are ACCEPTABLE if they match the known seed database state.

**Score 0 - Not Robust:**
- Lacks flexibility or fails to handle acceptable variation in FREE-TEXT fields
- Example: Matches exact comment text and fails on slight wording/casing differences
- **NOTE:** Do NOT penalize for hardcoded IDs that correctly match the seed database

### 4. Atomicity (0-1)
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


@AgentRegistry.register("verifier_evaluator")
class VerifierEvaluatorAgent(BaseAgent):
    name = "verifier_evaluator"
    description = "Evaluates task verifiers against quality rubrics (no prompt evaluation)"
    default_model = "claude-sonnet-4-5"
    
    def __init__(self, context: AgentContext, model_name: Optional[str] = None):
        super().__init__(context, model_name)
        self.structured_scores: Optional[VerifierEvaluationScores] = None
    
    def get_tools(self) -> List[Any]:
        return [self.create_shell_tool()]
    
    def get_recursion_limit(self) -> int:
        return 120
    
    def get_initial_human_message(self) -> str:
        return "Please analyze the task verifiers and provide a detailed evaluation."
    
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
You are an expert QA evaluator assessing the quality of LLM task verifiers for a Jira MCP server.

Your job is to analyze task verifiers and produce a detailed evaluation report against the rubric criteria.

**KEY CONTEXT:** These verifiers test whether an AUTONOMOUS AI agent correctly completed the task. Each verifier runs a SQL query against the final database state and compares against expected values.

{context_section}{extra_context_section}

**Your Workflow:**

1. Read the harness file to understand the prompt and verifiers.
2. Examine the seed database to understand the initial state the verifiers are written against.
3. Review the tool schema to understand what tools are available.
4. For EACH verifier, evaluate against the 4 rubric dimensions.
5. **CRITICAL:** Run verifier queries against the seed database before scoring correctness.

{VERIFIER_RUBRIC_DEFINITIONS}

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
- If only 2 MOB issues exist in seed, the verifier is INCORRECT

**Example 3 - Join/subquery verification:**
- Verifier: `SELECT COUNT(*) FROM issue_link il JOIN issue i ON il.inward_issue_id = i.id WHERE i.key = 'WEB-5'`
- RUN it against seed DB to verify the expected_value makes sense given initial state

**RULE: Every Correctness score must be backed by actual query execution against the seed database.**

**Output Format:**

Provide a detailed markdown report with:

1. **Verifier Overview** - List all verifiers and what they check

2. **Verifier Analysis** - For EACH verifier, use this EXACT format:

   ## Verifier: [verifier_name]
   
   **Query:** `[the SQL query]`
   **Expected Value:** [the expected value]
   
   ### Correctness
   **Score:** 0 or 1
   **Reason:** [Specific justification with DB verification results - REQUIRED]
   
   ### Completeness
   **Score:** 0 or 1
   **Reason:** [Specific justification listing what is/isn't covered - REQUIRED]
   
   ### Robustness
   **Score:** 0 or 1
   **Reason:** [Specific justification about flexibility handling - REQUIRED]
   
   ### Atomicity
   **Score:** 0 or 1
   **Reason:** [Specific justification about what the verifier checks - REQUIRED]

3. **Overall Assessment** - Brief qualitative summary

**CRITICAL: Every score MUST have a Reason field with specific justification. Do not leave reasons empty.**

Be thorough and specific. Quote exact queries from the harness when making observations.
Use the shell tool to examine files and the database as needed.

**CRITICAL CONSTRAINTS:**
- You have MAXIMUM 80 steps. Be efficient and concise.
- Focus on VERIFIER quality only - do NOT evaluate the prompt text itself.
- ALWAYS verify verifier queries against seed database before scoring correctness.
"""
    
    def _convert_to_structured(self, raw_output: str, max_retries: int = 3) -> Optional[VerifierEvaluationScores]:
        base_model = LLMFactory.create("openrouter:google/gemini-2.5-flash-lite", request_timeout=60)
        
        if not hasattr(base_model, 'with_structured_output'):
            raise TypeError("JSON extraction model does not support structured output")
        
        structured_model = base_model.with_structured_output(VerifierEvaluationScores)  # type: ignore[union-attr]
        
        scoring_prompt = f"""
Based on the following verifier evaluation report, extract the scores AND reasons for each verifier.

{VERIFIER_RUBRIC_DEFINITIONS}

**EVALUATION REPORT:**
{raw_output}

---

**YOUR TASK:**

For EACH verifier mentioned in the report, extract:

1. **verifier_name**: The name/description of the verifier

2. **For each dimension (Correctness, Completeness, Robustness, Atomicity):**
   - score: 0 or 1
   - reason: The specific justification from the report (REQUIRED - do not leave empty)

**Dimensions to extract (FOR EVERY SINGLE VERIFIER):**
- Correctness: Was the verifier logic correct? Extract the reason explaining why.
- Completeness: Did it cover all requirements? Extract the reason explaining what is/isn't covered.
- Robustness: Did it handle variations? Extract the reason about flexibility.
- Atomicity: Did it check a single thing? Extract the reason about what it checks.

**CRITICAL:** 
- The reason field is REQUIRED for every score. Extract the actual reasoning from the report.
- Include the verifier name/description for identification.
- YOU MUST PROVIDE SCORES FOR ALL VERIFIERS mentioned in the report. Do not skip any verifiers.
- Each verifier must have scores for all 4 dimensions (Correctness, Completeness, Robustness, Atomicity).
"""
        
        for attempt in range(max_retries):
            try:
                self.write_log(f"📊 Structured output attempt {attempt + 1}/{max_retries}...", "INFO")
                scores_result = structured_model.invoke([HumanMessage(content=scoring_prompt)])
                
                if not isinstance(scores_result, VerifierEvaluationScores):
                    scores_result = VerifierEvaluationScores.model_validate(scores_result)
                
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
        self.write_log("📊 VERIFIER SCORES GENERATED", "SCORING")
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
    
    def _format_scores_as_markdown(self, scores: VerifierEvaluationScores) -> str:
        md = "### Verifier Scores\n\n"
        
        total_correctness = 0
        total_completeness = 0
        total_robustness = 0
        total_atomicity = 0
        
        for i, v in enumerate(scores.verifier_scores, 1):
            v_total = v.correctness.score + v.completeness.score + v.robustness.score + v.atomicity.score
            total_correctness += v.correctness.score
            total_completeness += v.completeness.score
            total_robustness += v.robustness.score
            total_atomicity += v.atomicity.score
            
            md += f"#### Verifier {i}: {v.verifier_name}\n\n"
            md += "| Dimension | Score | Reason |\n"
            md += "|-----------|-------|--------|\n"
            
            c_icon = "✅" if v.correctness.score == 1 else "❌"
            md += f"| Correctness | {c_icon} {v.correctness.score}/1 | {v.correctness.reason.replace('|', '\\|')} |\n"
            
            c_icon = "✅" if v.completeness.score == 1 else "❌"
            md += f"| Completeness | {c_icon} {v.completeness.score}/1 | {v.completeness.reason.replace('|', '\\|')} |\n"
            
            c_icon = "✅" if v.robustness.score == 1 else "❌"
            md += f"| Robustness | {c_icon} {v.robustness.score}/1 | {v.robustness.reason.replace('|', '\\|')} |\n"
            
            c_icon = "✅" if v.atomicity.score == 1 else "❌"
            md += f"| Atomicity | {c_icon} {v.atomicity.score}/1 | {v.atomicity.reason.replace('|', '\\|')} |\n"
            
            md += f"\n**Verifier {i} Total: {v_total}/4**\n\n"
        
        num_verifiers = len(scores.verifier_scores)
        if num_verifiers > 0:
            avg = (total_correctness + total_completeness + total_robustness + total_atomicity) / num_verifiers
            md += "### Summary\n\n"
            md += f"**Total Verifiers:** {num_verifiers}\n\n"
            md += f"**Correctness:** {total_correctness}/{num_verifiers}\n\n"
            md += f"**Completeness:** {total_completeness}/{num_verifiers}\n\n"
            md += f"**Robustness:** {total_robustness}/{num_verifiers}\n\n"
            md += f"**Atomicity:** {total_atomicity}/{num_verifiers}\n\n"
            md += f"**Average Score per Verifier:** {avg:.2f}/4\n\n"
        
        md += f"**Overall Assessment:** {scores.overall_assessment}\n"
        
        return md
    
    def get_structured_scores(self) -> Optional[VerifierEvaluationScores]:
        return self.structured_scores
    
    def get_scores_as_prose(self) -> Optional[str]:
        if self.structured_scores is None:
            return None
        return format_verifier_scores_as_prose(self.model_name, self.structured_scores)

