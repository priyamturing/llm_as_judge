from fastapi import APIRouter
from backend.worker.celery import celery_app
from backend.agents.registry import AgentRegistry
from backend.llm.registry import LLMRegistry


router = APIRouter(tags=["health"])


@router.get("/health")
def health_check():
    inspect = celery_app.control.inspect()
    
    try:
        stats = inspect.stats()
        active_workers = list(stats.keys()) if stats else []
        
        return {
            "status": "healthy" if active_workers else "no_workers",
            "workers": active_workers,
            "worker_count": len(active_workers),
            "message": "Celery workers are running" if active_workers else "⚠️ No Celery workers detected! Run: celery -A backend.worker.celery worker --loglevel=info"
        }
    except Exception as e:
        return {
            "status": "error",
            "workers": [],
            "worker_count": 0,
            "message": f"Cannot connect to Celery: {str(e)}"
        }


@router.get("/api/info")
def api_info():
    return {
        "name": "LLM Judge API",
        "version": "2.0.0",
        "available_agents": AgentRegistry.list_agents(),
        "available_models": LLMRegistry.list_models(),
        "available_strategies": ["single", "parallel", "consensus"],
        "endpoints": {
            "GET /": "Web UI Dashboard",
            "POST /analyze": "Submit analysis (params: trace_file, db_file, label, extra_context, agent_type, tool_name, strategy, models)",
            "GET /result/{task_id}": "Get task status and result",
            "GET /download/{task_id}": "Download report as markdown file",
            "GET /logs/{task_id}": "Get execution logs for a task",
            "GET /logs/{task_id}/stream": "Stream logs in real-time (SSE)",
            "GET /queue": "View all tasks in queue",
            "GET /health": "Check Celery worker status",
            "GET /agents": "List all available agents",
            "GET /models": "List all available models",
            "GET /strategies": "List execution strategies"
        }
    }


@router.get("/agents")
def list_agents():
    return {
        "agents": [
            {"name": name, "description": desc} 
            for name, desc in AgentRegistry.list_agents().items()
        ]
    }


@router.get("/models")
def list_models():
    return {
        "models": LLMRegistry.list_models()
    }


@router.get("/strategies")
def list_strategies():
    return {
        "strategies": [
            {
                "name": "single",
                "description": "Run analysis with a single model (default)"
            },
            {
                "name": "parallel",
                "description": "Run analysis with multiple models in parallel, combine all outputs"
            },
            {
                "name": "consensus",
                "description": "Run analysis with multiple models in parallel, then aggregate into a consensus report"
            }
        ]
    }
