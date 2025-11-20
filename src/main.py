from fastapi import FastAPI, File, UploadFile, Form
from fastapi.responses import FileResponse, PlainTextResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from celery import Celery
from celery.result import AsyncResult
from pydantic import BaseModel
from src.agent import run_analysis
import os
import shutil
import uuid
from typing import List, Dict, Any

# 1. Initialize Celery
celery_app = Celery('judge_queue')

# 2. Load Config
celery_app.config_from_object('src.config')

app = FastAPI(title="LLM Judge API", version="1.0.0")

static_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "static")
if os.path.exists(static_dir):
    app.mount("/static", StaticFiles(directory=static_dir), name="static")

@app.get("/", response_class=HTMLResponse)
def serve_ui():
    """Serve the web UI"""
    html_path = os.path.join(static_dir, "index.html")
    if os.path.exists(html_path):
        with open(html_path, "r") as f:
            return f.read()
    return HTMLResponse(content="<h1>LLM Judge API</h1><p>UI not found. Please check static/index.html</p>")

@celery_app.task(bind=True, max_retries=2) 
def process_analysis(self, run_id, base_dir, has_db=False, label=None, extra_context=None):
    
    trace_path = os.path.join(base_dir, "result.json")
    db_path = os.path.join(base_dir, "jira_final.db") if has_db else None
    output_path = os.path.join(base_dir, "report.md")
    
    label_path = os.path.join(base_dir, "label.txt")
    if not label and os.path.exists(label_path):
        with open(label_path, "r") as f:
            label = f.read().strip()
    
    extra_context_path = os.path.join(base_dir, "extra_context.txt")
    if not extra_context and os.path.exists(extra_context_path):
        with open(extra_context_path, "r") as f:
            extra_context = f.read().strip()

    if not os.path.exists(trace_path):
        return f"Error: {trace_path} not found."

    try:
        label_str = f" [{label}]" if label else ""
        print(f"[{run_id}]{label_str} Starting Analysis...")
        print(f"[{run_id}] Trace: {trace_path}")
        if db_path:
            print(f"[{run_id}] Database: {db_path}")
        if extra_context:
            print(f"[{run_id}] Extra Context Provided: {len(extra_context)} characters")
        report = run_analysis(trace_path, db_path, extra_context)
        
        with open(output_path, "w") as f:
            f.write(report)
            
        return {
            "status": "Success", 
            "report": report, 
            "output_path": output_path, 
            "run_id": run_id,
            "label": label
        }

    except Exception as e:
        print(f"[{run_id}] Failed: {e}")
        raise self.retry(exc=e, countdown=5 * (self.request.retries + 1))

@app.post("/analyze")
async def submit_job(
    trace_file: UploadFile = File(...),
    db_file: UploadFile = File(None),
    label: str = Form(None),
    extra_context: str = Form(None)
):
    """Submit a new analysis job. Database file, label, and extra context are optional."""
    run_id = str(uuid.uuid4())
    
    base_dir = f"/app/temp_data/{run_id}"
    os.makedirs(base_dir, exist_ok=True)
    
    trace_path = os.path.join(base_dir, "result.json")
    with open(trace_path, "wb") as buffer:
        shutil.copyfileobj(trace_file.file, buffer)
    
    has_db = False
    if db_file:
        db_path = os.path.join(base_dir, "jira_final.db")
        with open(db_path, "wb") as buffer:
            shutil.copyfileobj(db_file.file, buffer)
        has_db = True
    
    if label:
        label_path = os.path.join(base_dir, "label.txt")
        with open(label_path, "w") as f:
            f.write(label)
    
    if extra_context:
        extra_context_path = os.path.join(base_dir, "extra_context.txt")
        with open(extra_context_path, "w") as f:
            f.write(extra_context)
    
    task = process_analysis.delay(run_id, base_dir, has_db, label, extra_context)
    
    return {
        "status": "Queued", 
        "task_id": task.id, 
        "run_id": run_id,
        "label": label,
        "extra_context": "Provided" if extra_context else None,
        "message": f"Use GET /result/{task.id} to check status or GET /download/{task.id} to download report"
    }

@app.get("/result/{task_id}")
def get_result(task_id: str):
    """Get the status and result of a task"""
    task_result = AsyncResult(task_id, app=celery_app)
    
    label = None
    run_id = None
    
    if hasattr(task_result, 'args') and task_result.args and len(task_result.args) >= 2:
        run_id = task_result.args[0]
        base_dir = task_result.args[1]
        label_path = os.path.join(base_dir, "label.txt")
        if os.path.exists(label_path):
            try:
                with open(label_path, "r") as f:
                    label = f.read().strip()
            except:
                pass
    
    if task_result.ready():
        if task_result.successful():
            result = task_result.result
            return {
                "status": "Success",
                "task_id": task_id,
                "run_id": result.get("run_id") or run_id,
                "label": result.get("label") or label,
                "report_preview": result.get("report", "")[:500] + "..." if len(result.get("report", "")) > 500 else result.get("report", ""),
                "full_report_length": len(result.get("report", "")),
                "download_url": f"/download/{task_id}"
            }
        else:
            return {
                "status": "Failed",
                "task_id": task_id,
                "run_id": run_id,
                "label": label,
                "error": str(task_result.result)
            }
    elif task_result.failed():
        return {
            "status": "Failed",
            "task_id": task_id,
            "run_id": run_id,
            "label": label,
            "error": str(task_result.result)
        }
    else:
        return {
            "status": "Pending",
            "task_id": task_id,
            "run_id": run_id,
            "label": label,
            "state": task_result.state
        }

@app.get("/download/{task_id}")
def download_report(task_id: str):
    """Download the analysis report as a markdown file"""
    task_result = AsyncResult(task_id, app=celery_app)
    
    if not task_result.ready():
        return {"error": "Task not completed yet", "status": task_result.state}
    
    if not task_result.successful():
        return {"error": "Task failed", "result": str(task_result.result)}
    
    result = task_result.result
    report = result.get("report", "")
    run_id = result.get("run_id", task_id)
    label = result.get("label")
    
    if label:
        filename = f"report_{label}.md"
    else:
        filename = f"report_{run_id}.md"
    
    return PlainTextResponse(
        content=report,
        media_type="text/markdown",
        headers={
            "Content-Disposition": f"attachment; filename={filename}"
        }
    )

@app.get("/queue")
def get_queue_status():
    """Get the status of all tasks in the queue"""
    inspect = celery_app.control.inspect()
    
    active_tasks = inspect.active() or {}
    scheduled_tasks = inspect.scheduled() or {}
    reserved_tasks = inspect.reserved() or {}
    
    all_tasks: List[Dict[str, Any]] = []
    
    for worker, tasks in active_tasks.items():
        for task in tasks:
            all_tasks.append({
                "task_id": task.get("id"),
                "status": "Active",
                "worker": worker,
                "name": task.get("name"),
                "args": task.get("args", []),
                "time_start": task.get("time_start")
            })
    
    for worker, tasks in scheduled_tasks.items():
        for task in tasks:
            all_tasks.append({
                "task_id": task.get("request", {}).get("id"),
                "status": "Scheduled",
                "worker": worker,
                "name": task.get("request", {}).get("name"),
                "eta": task.get("eta")
            })
    
    for worker, tasks in reserved_tasks.items():
        for task in tasks:
            all_tasks.append({
                "task_id": task.get("id"),
                "status": "Reserved",
                "worker": worker,
                "name": task.get("name")
            })
    
    return {
        "total_tasks": len(all_tasks),
        "active": len(active_tasks.get(list(active_tasks.keys())[0], []) if active_tasks else []),
        "scheduled": sum(len(tasks) for tasks in scheduled_tasks.values()),
        "reserved": sum(len(tasks) for tasks in reserved_tasks.values()),
        "tasks": all_tasks
    }

@app.get("/api/info")
def api_info():
    """API information"""
    return {
        "name": "LLM Judge API",
        "version": "1.0.0",
        "endpoints": {
            "GET /": "Web UI Dashboard",
            "POST /analyze": "Submit a new analysis job",
            "GET /result/{task_id}": "Get task status and result",
            "GET /download/{task_id}": "Download report as markdown file",
            "GET /queue": "View all tasks in queue"
        }
    }
