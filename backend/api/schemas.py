from pydantic import BaseModel
from typing import Optional, List, Dict, Any


class AnalysisRequest(BaseModel):
    agent_type: str = "forensic"
    label: Optional[str] = None
    extra_context: Optional[str] = None
    tool_name: Optional[str] = None
    database_id: Optional[str] = None


class AnalysisResponse(BaseModel):
    status: str
    task_id: str
    run_id: str
    label: Optional[str] = None
    agent_type: str
    database_id: Optional[str] = None
    extra_context: Optional[str] = None
    message: str


class TaskResult(BaseModel):
    status: str
    task_id: str
    run_id: Optional[str] = None
    label: Optional[str] = None
    agent_type: str = "forensic"
    report_preview: Optional[str] = None
    full_report_length: Optional[int] = None
    download_url: Optional[str] = None
    error: Optional[str] = None
    state: Optional[str] = None


class QueueTask(BaseModel):
    task_id: Optional[str] = None
    status: str
    worker: Optional[str] = None
    name: Optional[str] = None
    args: Optional[List[Any]] = None
    time_start: Optional[float] = None
    eta: Optional[str] = None


class QueueStatus(BaseModel):
    total_tasks: int
    active: int
    scheduled: int
    reserved: int
    tasks: List[QueueTask]


class LogsResponse(BaseModel):
    logs: str = ""
    total_lines: int = 0
    showing_lines: int = 0
    message: Optional[str] = None
    error: Optional[str] = None


class HealthResponse(BaseModel):
    status: str
    workers: List[str]
    worker_count: int
    message: str


class AgentInfo(BaseModel):
    name: str
    description: str


class APIInfo(BaseModel):
    name: str
    version: str
    available_agents: Dict[str, str]
    endpoints: Dict[str, str]


class HarnessEvaluationResponse(BaseModel):
    status: str
    task_id: str
    run_id: str
    label: Optional[str] = None
    agent_type: str = "harness_evaluator"
    strategy: str = "single"
    models: Optional[List[str]] = None
    extra_context: Optional[str] = None
    message: str


class PromptClarityScoreSchema(BaseModel):
    score: int
    reason: str


class PromptRealismScoreSchema(BaseModel):
    score: int
    reason: str


class PromptScoresSchema(BaseModel):
    clarity_completeness: PromptClarityScoreSchema
    realism: PromptRealismScoreSchema


class VerifierCorrectnessScoreSchema(BaseModel):
    score: int
    reason: str


class VerifierCompletenessScoreSchema(BaseModel):
    score: int
    reason: str


class VerifierRobustnessScoreSchema(BaseModel):
    score: int
    reason: str


class VerifierAtomicityScoreSchema(BaseModel):
    score: int
    reason: str


class SingleVerifierScoresSchema(BaseModel):
    verifier_name: str
    correctness: VerifierCorrectnessScoreSchema
    completeness: VerifierCompletenessScoreSchema
    robustness: VerifierRobustnessScoreSchema
    atomicity: VerifierAtomicityScoreSchema


class HarnessEvaluationScoresSchema(BaseModel):
    prompt_scores: PromptScoresSchema
    verifier_scores: List[SingleVerifierScoresSchema]
    overall_assessment: str

