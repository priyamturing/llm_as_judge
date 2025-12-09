import os


class Settings:
    CELERY_BROKER_URL: str = os.getenv("CELERY_BROKER_URL", "redis://redis:6379/0")
    CELERY_RESULT_BACKEND: str = os.getenv("CELERY_RESULT_BACKEND", "redis://redis:6379/0")
    
    TEMP_DATA_DIR: str = os.getenv("TEMP_DATA_DIR", "/app/temp_data")
    STATIC_DIR: str = os.getenv("STATIC_DIR", "/app/frontend")
    
    CODEBASE_PATHS: list = [
        "/app/jira_mcp_codebase",
        os.path.join(os.getcwd(), "jira_mcp_codebase"),
    ]
    
    MODEL_NAME: str = os.getenv("MODEL_NAME", "claude-sonnet-4-5")
    MODEL_TEMPERATURE: float = float(os.getenv("MODEL_TEMPERATURE", "1"))
    THINKING_BUDGET: int = int(os.getenv("THINKING_BUDGET", "40000"))
    
    DEFAULT_RECURSION_LIMIT: int = int(os.getenv("DEFAULT_RECURSION_LIMIT", "200"))
    MCP_RECURSION_LIMIT: int = int(os.getenv("MCP_RECURSION_LIMIT", "500"))
    
    MCP_SERVER_URL: str = os.getenv("MCP_SERVER_URL", "http://host.docker.internal:8015/mcp")
    
    WORKER_PREFETCH_MULTIPLIER: int = 1
    TASK_ACKS_LATE: bool = True
    TASK_DEFAULT_RATE_LIMIT: str = "20/m"
    
    def get_codebase_root(self) -> str:
        for path in self.CODEBASE_PATHS:
            if os.path.exists(path):
                return path
        return self.CODEBASE_PATHS[0]


settings = Settings()

