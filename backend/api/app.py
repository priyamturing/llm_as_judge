import os
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse

from backend.core.config import settings
from backend.api.routes import analysis_router, jobs_router, health_router

import backend.agents.forensic
import backend.agents.mcp_tool


def create_app() -> FastAPI:
    app = FastAPI(
        title="LLM Judge API",
        version="2.0.0",
        description="Multi-agent analysis platform for LLM evaluation"
    )
    
    app.include_router(analysis_router)
    app.include_router(jobs_router)
    app.include_router(health_router)
    
    if os.path.exists(settings.STATIC_DIR):
        app.mount("/static", StaticFiles(directory=settings.STATIC_DIR), name="static")
    
    @app.get("/", response_class=HTMLResponse)
    def serve_ui():
        html_path = os.path.join(settings.STATIC_DIR, "index.html")
        if os.path.exists(html_path):
            with open(html_path, "r") as f:
                return f.read()
        return HTMLResponse(content="<h1>LLM Judge API</h1><p>UI not found. Please check frontend/index.html</p>")
    
    return app


app = create_app()





