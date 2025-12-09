from dataclasses import dataclass
from typing import Optional
from backend.core.config import settings


@dataclass
class AgentContext:
    trace_path: Optional[str] = None
    db_path: Optional[str] = None
    extra_context: Optional[str] = None
    log_file_path: Optional[str] = None
    codebase_root: str = ""
    harness_path: Optional[str] = None
    seed_db_path: Optional[str] = None
    tool_schema_path: Optional[str] = None
    
    def __post_init__(self):
        if not self.codebase_root:
            self.codebase_root = settings.get_codebase_root()

