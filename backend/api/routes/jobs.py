import os
import json
import asyncio
from typing import List, Dict, Any
from fastapi import APIRouter
from fastapi.responses import PlainTextResponse, StreamingResponse
from celery.result import AsyncResult

from backend.core.config import settings
from backend.worker.celery import celery_app


router = APIRouter(tags=["jobs"])


@router.get("/result/{task_id}")
def get_result(task_id: str):
    task_result = AsyncResult(task_id, app=celery_app)
    
    label = None
    run_id = None
    agent_type = "forensic"
    
    if hasattr(task_result, 'kwargs') and task_result.kwargs:
        run_id = task_result.kwargs.get('run_id')
        label = task_result.kwargs.get('label')
        agent_type = task_result.kwargs.get('agent_type', 'forensic')
        base_dir = task_result.kwargs.get('base_dir')
        if not label and base_dir:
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
                "agent_type": result.get("agent_type") or agent_type,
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
                "agent_type": agent_type,
                "error": str(task_result.result)
            }
    elif task_result.failed():
        return {
            "status": "Failed",
            "task_id": task_id,
            "run_id": run_id,
            "label": label,
            "agent_type": agent_type,
            "error": str(task_result.result)
        }
    else:
        return {
            "status": "Pending",
            "task_id": task_id,
            "run_id": run_id,
            "label": label,
            "agent_type": agent_type,
            "state": task_result.state
        }


@router.get("/download/{task_id}")
def download_report(task_id: str):
    task_result = AsyncResult(task_id, app=celery_app)
    
    if not task_result.ready():
        return {"error": "Task not completed yet", "status": task_result.state}
    
    if not task_result.successful():
        return {"error": "Task failed", "result": str(task_result.result)}
    
    result = task_result.result
    report = result.get("report", "")
    run_id = result.get("run_id", task_id)
    label = result.get("label")
    agent_type = result.get("agent_type", "forensic")
    
    if label:
        filename = f"{label}.md"
    else:
        prefix = "mcp_report" if agent_type == "mcp_tool" else "report"
        filename = f"{prefix}_{run_id}.md"
    
    return PlainTextResponse(
        content=report,
        media_type="text/markdown",
        headers={
            "Content-Disposition": f"attachment; filename={filename}"
        }
    )


@router.get("/queue")
def get_queue_status():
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


def _find_base_dir(task_id: str) -> str | None:
    if os.path.exists(settings.TEMP_DATA_DIR):
        for run_dir in os.listdir(settings.TEMP_DATA_DIR):
            metadata_path = os.path.join(settings.TEMP_DATA_DIR, run_dir, "task_metadata.json")
            if os.path.exists(metadata_path):
                try:
                    with open(metadata_path, "r") as f:
                        metadata = json.load(f)
                        if metadata.get("task_id") == task_id:
                            return metadata.get("base_dir")
                except:
                    continue
    
    task_result = AsyncResult(task_id, app=celery_app)
    if hasattr(task_result, 'kwargs') and task_result.kwargs:
        return task_result.kwargs.get('base_dir')
    
    return None


@router.get("/logs/{task_id}")
def get_logs(task_id: str, lines: int = 500):
    base_dir = _find_base_dir(task_id)
    
    if not base_dir:
        return {"error": "Task metadata not found", "logs": "", "message": "Task not found or not started yet"}
    
    # Check for different log file names (different evaluation types use different names)
    possible_log_names = [
        "verifier_execution.log",
        "prompt_execution.log",
        "execution.log"
    ]
    
    log_path = None
    for log_name in possible_log_names:
        candidate = os.path.join(base_dir, log_name)
        if os.path.exists(candidate):
            log_path = candidate
            break
    
    if not log_path:
        return {"logs": "", "message": "No logs generated yet", "total_lines": 0, "showing_lines": 0}
    
    try:
        with open(log_path, "r") as f:
            all_lines = f.readlines()
            recent_lines = all_lines[-lines:] if len(all_lines) > lines else all_lines
            return {
                "logs": "".join(recent_lines),
                "total_lines": len(all_lines),
                "showing_lines": len(recent_lines)
            }
    except Exception as e:
        return {"error": f"Failed to read logs: {str(e)}", "logs": "", "total_lines": 0, "showing_lines": 0}


@router.get("/logs/{task_id}/stream")
async def stream_logs(task_id: str):
    async def event_generator():
        base_dir = _find_base_dir(task_id)
        
        if not base_dir:
            yield f"data: {json.dumps({'error': 'Task not found'})}\n\n"
            return
        
        # Check for different log file names
        possible_log_names = [
            "verifier_execution.log",
            "prompt_execution.log",
            "execution.log"
        ]
        
        log_path = None
        for log_name in possible_log_names:
            candidate = os.path.join(base_dir, log_name)
            if os.path.exists(candidate):
                log_path = candidate
                break
        
        if not log_path:
            # Wait for log file to be created
            log_path = os.path.join(base_dir, "execution.log")  # Default fallback
        last_size = 0
        task_completed = False
        
        while not task_completed:
            task_result = AsyncResult(task_id, app=celery_app)
            task_completed = task_result.ready()
            
            if os.path.exists(log_path):
                current_size = os.path.getsize(log_path)
                
                if current_size > last_size:
                    with open(log_path, "r") as f:
                        f.seek(last_size)
                        new_content = f.read()
                        last_size = current_size
                        
                        if new_content:
                            yield f"data: {json.dumps({'log': new_content, 'completed': task_completed})}\n\n"
            
            if not task_completed:
                await asyncio.sleep(0.5)
        
        yield f"data: {json.dumps({'completed': True})}\n\n"
    
    return StreamingResponse(event_generator(), media_type="text/event-stream")



