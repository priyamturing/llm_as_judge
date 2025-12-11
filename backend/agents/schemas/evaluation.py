from typing import List
from pydantic import BaseModel, Field


class PromptChecklistItem(BaseModel):
    passed: bool = Field(description="Whether this checklist item passed (True) or failed (False)")
    reason: str = Field(..., description="Specific justification for the pass/fail with evidence from the prompt. REQUIRED and must be substantive.")


class ClarityCompletenessScores(BaseModel):
    entities_uniquely_identified: PromptChecklistItem = Field(
        description="Does the prompt specify all necessary actors, objects, systems, or variables without ambiguity?"
    )
    action_verb_explicit: PromptChecklistItem = Field(
        description="Is the requested action stated clearly and unambiguously (e.g., 'create', 'delete', 'update')?"
    )
    expected_outcome_defined: PromptChecklistItem = Field(
        description="Does the prompt explain what the final result should accomplish or convey?"
    )
    no_conflicting_instructions: PromptChecklistItem = Field(
        description="Is the prompt free from contradiction?"
    )
    decision_criteria_specified: PromptChecklistItem = Field(
        description="When the prompt asks the model to choose, evaluate, or classify, does it clearly define the criteria?"
    )


class RealismScores(BaseModel):
    uses_authentic_jira_semantics: PromptChecklistItem = Field(
        description="Prompt uses real Jira constructs with correct hierarchy and realistic keys/names"
    )
    uses_valid_jira_operations: PromptChecklistItem = Field(
        description="Actions match real Jira operations (create, transition, move, assign, edit, link)"
    )
    feasible_and_consistent: PromptChecklistItem = Field(
        description="Avoids impossible operations and illogical states"
    )
    plausible_context: PromptChecklistItem = Field(
        description="The 'why' matches real team behavior: releases, blockers, dependencies, etc."
    )
    realistic_constraints: PromptChecklistItem = Field(
        description="Dates/durations match typical cadences and scale is reasonable"
    )


class PromptEvaluationScores(BaseModel):
    clarity_completeness: ClarityCompletenessScores = Field(description="Clarity & Completeness checklist scores")
    realism: RealismScores = Field(description="Realism checklist scores")
    overall_assessment: str = Field(description="Brief overall quality assessment of the prompt")


class VerifierCorrectnessScore(BaseModel):
    score: int = Field(ge=0, le=1, description="0=Incorrect (wrong logic/expected values), 1=Correct")
    reason: str = Field(..., description="Specific justification with reference to the query and expected values. REQUIRED.")


class VerifierCompletenessScore(BaseModel):
    score: int = Field(ge=0, le=1, description="0=Incomplete (missing checks), 1=Complete")
    reason: str = Field(..., description="Specific justification listing what is/isn't covered. REQUIRED.")


class VerifierRobustnessScore(BaseModel):
    score: int = Field(ge=0, le=1, description="0=Not Robust (brittle), 1=Robust (handles variations)")
    reason: str = Field(..., description="Specific justification about flexibility handling. REQUIRED.")


class VerifierAtomicityScore(BaseModel):
    score: int = Field(ge=0, le=1, description="0=Not Atomic (combines multiple checks), 1=Atomic")
    reason: str = Field(..., description="Specific justification about what the verifier checks. REQUIRED.")


class SingleVerifierScores(BaseModel):
    verifier_name: str = Field(description="Name or description of the verifier being evaluated")
    correctness: VerifierCorrectnessScore
    completeness: VerifierCompletenessScore
    robustness: VerifierRobustnessScore
    atomicity: VerifierAtomicityScore


class VerifierEvaluationScores(BaseModel):
    verifier_scores: List[SingleVerifierScores] = Field(description="Scores for each verifier")
    overall_assessment: str = Field(description="Brief overall quality assessment of the verifiers")


class ConsensusChecklistItem(BaseModel):
    passed: bool = Field(description="Final consensus decision: passed (True) or failed (False)")
    reason: str = Field(..., description="Final consensus reasoning for the score. REQUIRED.")
    consensus_reasoning: str = Field(
        ..., description="Explanation of why this score was chosen, including which models agreed/disagreed and why certain scores were accepted or rejected. REQUIRED."
    )


class ConsensusClarityCompletenessScores(BaseModel):
    entities_uniquely_identified: ConsensusChecklistItem
    action_verb_explicit: ConsensusChecklistItem
    expected_outcome_defined: ConsensusChecklistItem
    no_conflicting_instructions: ConsensusChecklistItem
    decision_criteria_specified: ConsensusChecklistItem


class ConsensusRealismScores(BaseModel):
    uses_authentic_jira_semantics: ConsensusChecklistItem
    uses_valid_jira_operations: ConsensusChecklistItem
    feasible_and_consistent: ConsensusChecklistItem
    plausible_context: ConsensusChecklistItem
    realistic_constraints: ConsensusChecklistItem


class ConsensusPromptScores(BaseModel):
    clarity_completeness: ConsensusClarityCompletenessScores
    realism: ConsensusRealismScores
    overall_assessment: str


class ConsensusVerifierScore(BaseModel):
    score: int = Field(ge=0, le=1, description="Final consensus score")
    reason: str = Field(..., description="Final consensus reasoning. REQUIRED.")
    consensus_reasoning: str = Field(..., description="Explanation of model agreement/disagreement. REQUIRED.")


class ConsensusSingleVerifierScores(BaseModel):
    verifier_name: str
    correctness: ConsensusVerifierScore
    completeness: ConsensusVerifierScore
    robustness: ConsensusVerifierScore
    atomicity: ConsensusVerifierScore


class ConsensusVerifierScores(BaseModel):
    verifier_scores: List[ConsensusSingleVerifierScores]
    overall_assessment: str


def format_prompt_scores_as_prose(model_name: str, scores: PromptEvaluationScores) -> str:
    lines = [f"### {model_name} Evaluation\n"]
    
    lines.append("**Clarity & Completeness:**")
    cc = scores.clarity_completeness
    items = [
        ("Entities Uniquely Identified", cc.entities_uniquely_identified),
        ("Action Verb Explicit", cc.action_verb_explicit),
        ("Expected Outcome Defined", cc.expected_outcome_defined),
        ("No Conflicting Instructions", cc.no_conflicting_instructions),
        ("Decision Criteria Specified", cc.decision_criteria_specified),
    ]
    for name, item in items:
        status = "PASS" if item.passed else "FAIL"
        lines.append(f"- {name}: {status} - {item.reason}")
    
    lines.append("\n**Realism:**")
    r = scores.realism
    items = [
        ("Uses Authentic Jira Semantics", r.uses_authentic_jira_semantics),
        ("Uses Valid Jira Operations", r.uses_valid_jira_operations),
        ("Feasible and Consistent", r.feasible_and_consistent),
        ("Plausible Context", r.plausible_context),
        ("Realistic Constraints", r.realistic_constraints),
    ]
    for name, item in items:
        status = "PASS" if item.passed else "FAIL"
        lines.append(f"- {name}: {status} - {item.reason}")
    
    lines.append(f"\n**Overall Assessment:** {scores.overall_assessment}")
    
    return "\n".join(lines)


def format_verifier_scores_as_prose(model_name: str, scores: VerifierEvaluationScores) -> str:
    lines = [f"### {model_name} Evaluation\n"]
    
    for i, v in enumerate(scores.verifier_scores, 1):
        lines.append(f"**Verifier {i}: {v.verifier_name}**")
        lines.append(f"- Correctness: {v.correctness.score}/1 - {v.correctness.reason}")
        lines.append(f"- Completeness: {v.completeness.score}/1 - {v.completeness.reason}")
        lines.append(f"- Robustness: {v.robustness.score}/1 - {v.robustness.reason}")
        lines.append(f"- Atomicity: {v.atomicity.score}/1 - {v.atomicity.reason}")
        lines.append("")
    
    lines.append(f"**Overall Assessment:** {scores.overall_assessment}")
    
    return "\n".join(lines)

