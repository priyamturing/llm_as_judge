import os
import uuid
import json
import shutil
from typing import Optional, List
from fastapi import APIRouter, File, UploadFile, Form

from backend.core.config import settings
from backend.agents.registry import AgentRegistry

import backend.agents.harness_evaluator
import backend.agents.prompt_evaluator
import backend.agents.verifier_evaluator

router = APIRouter(tags=["analysis"])


@router.post("/analyze")
async def submit_job(
    trace_file: Optional[UploadFile] = File(None),
    db_file: Optional[UploadFile] = File(None),
    label: Optional[str] = Form(None),
    extra_context: Optional[str] = Form(None),
    agent_type: str = Form("forensic"),
    tool_name: Optional[str] = Form(None),
    database_id: Optional[str] = Form(None),
    strategy: str = Form("single"),
    models: Optional[str] = Form(None)
):
    from backend.worker.tasks import process_analysis
    
    available_agents = list(AgentRegistry.list_agents().keys())
    if agent_type not in available_agents:
        return {"error": f"Unknown agent_type: {agent_type}. Available: {available_agents}"}
    
    valid_strategies = ["single", "parallel", "consensus"]
    if strategy not in valid_strategies:
        return {"error": f"Unknown strategy: {strategy}. Available: {valid_strategies}"}
    
    model_list = None
    if models:
        model_list = [m.strip() for m in models.split(",") if m.strip()]
    
    run_id = str(uuid.uuid4())
    base_dir = os.path.join(settings.TEMP_DATA_DIR, run_id)
    os.makedirs(base_dir, exist_ok=True)
    
    if trace_file:
        trace_path = os.path.join(base_dir, "result.json")
        with open(trace_path, "wb") as buffer:
            shutil.copyfileobj(trace_file.file, buffer)
    elif agent_type == "forensic":
        return {"error": "trace_file is required for forensic analysis"}
    
    has_db = False
    if db_file:
        filename = db_file.filename or "jira_final.db"
        db_path = os.path.join(base_dir, filename)
        with open(db_path, "wb") as buffer:
            shutil.copyfileobj(db_file.file, buffer)
        has_db = True
    
    if not database_id and agent_type == "mcp_tool" and not has_db:
        database_id = str(uuid.uuid4())

    if label:
        label_path = os.path.join(base_dir, "label.txt")
        with open(label_path, "w") as f:
            f.write(label)
    
    if extra_context:
        extra_context_path = os.path.join(base_dir, "extra_context.txt")
        with open(extra_context_path, "w") as f:
            f.write(extra_context)
    
    task = process_analysis.delay(
        run_id=run_id,
        base_dir=base_dir,
        has_db=has_db,
        label=label,
        extra_context=extra_context,
        agent_type=agent_type,
        tool_name=tool_name,
        database_id=database_id,
        strategy=strategy,
        models=model_list
    )
    
    metadata_path = os.path.join(base_dir, "task_metadata.json")
    with open(metadata_path, "w") as f:
        json.dump({
            "task_id": task.id,
            "run_id": run_id,
            "base_dir": base_dir,
            "label": label,
            "agent_type": agent_type,
            "strategy": strategy,
            "models": model_list
        }, f)
    
    return {
        "status": "Queued", 
        "task_id": task.id, 
        "run_id": run_id,
        "label": label,
        "agent_type": agent_type,
        "strategy": strategy,
        "models": model_list,
        "database_id": database_id,
        "extra_context": "Provided" if extra_context else None,
        "message": f"Use GET /result/{task.id} to check status or GET /download/{task.id} to download report"
    }


@router.post("/evaluate-harness")
async def evaluate_harness(
    harness_file: UploadFile = File(...),
    seed_db_file: UploadFile = File(...),
    tool_schema_file: UploadFile = File(...),
    label: Optional[str] = Form(None),
    extra_context: Optional[str] = Form(None),
    strategy: str = Form("single"),
    models: Optional[str] = Form(None)
):
    from backend.worker.tasks import process_harness_evaluation
    
    valid_strategies = ["single", "parallel", "consensus"]
    if strategy not in valid_strategies:
        return {"error": f"Unknown strategy: {strategy}. Available: {valid_strategies}"}
    
    model_list = None
    if models:
        model_list = [m.strip() for m in models.split(",") if m.strip()]
    
    run_id = str(uuid.uuid4())
    base_dir = os.path.join(settings.TEMP_DATA_DIR, run_id)
    os.makedirs(base_dir, exist_ok=True)
    
    harness_path = os.path.join(base_dir, harness_file.filename or "harness.json")
    with open(harness_path, "wb") as buffer:
        shutil.copyfileobj(harness_file.file, buffer)
    
    seed_db_path = os.path.join(base_dir, seed_db_file.filename or "seed.db")
    with open(seed_db_path, "wb") as buffer:
        shutil.copyfileobj(seed_db_file.file, buffer)
    
    tool_schema_path = os.path.join(base_dir, tool_schema_file.filename or "tools.json")
    with open(tool_schema_path, "wb") as buffer:
        shutil.copyfileobj(tool_schema_file.file, buffer)
    
    if label:
        label_path = os.path.join(base_dir, "label.txt")
        with open(label_path, "w") as f:
            f.write(label)
    
    if extra_context:
        extra_context_path = os.path.join(base_dir, "extra_context.txt")
        with open(extra_context_path, "w") as f:
            f.write(extra_context)
    
    task = process_harness_evaluation.delay(
        run_id=run_id,
        base_dir=base_dir,
        harness_path=harness_path,
        seed_db_path=seed_db_path,
        tool_schema_path=tool_schema_path,
        label=label,
        extra_context=extra_context,
        strategy=strategy,
        models=model_list
    )
    
    metadata_path = os.path.join(base_dir, "task_metadata.json")
    with open(metadata_path, "w") as f:
        json.dump({
            "task_id": task.id,
            "run_id": run_id,
            "base_dir": base_dir,
            "label": label,
            "agent_type": "harness_evaluator",
            "strategy": strategy,
            "models": model_list
        }, f)
    
    return {
        "status": "Queued",
        "task_id": task.id,
        "run_id": run_id,
        "label": label,
        "agent_type": "harness_evaluator",
        "strategy": strategy,
        "models": model_list,
        "extra_context": "Provided" if extra_context else None,
        "message": f"Use GET /result/{task.id} to check status or GET /download/{task.id} to download report"
    }


@router.post("/evaluate-prompt")
async def evaluate_prompt(
    harness_file: UploadFile = File(...),
    seed_db_file: UploadFile = File(...),
    tool_schema_file: UploadFile = File(...),
    label: Optional[str] = Form(None),
    extra_context: Optional[str] = Form(None),
    strategy: str = Form("single"),
    models: Optional[str] = Form(None)
):
    from backend.worker.tasks import process_prompt_evaluation
    
    valid_strategies = ["single", "parallel", "consensus"]
    if strategy not in valid_strategies:
        return {"error": f"Unknown strategy: {strategy}. Available: {valid_strategies}"}
    
    model_list = None
    if models:
        model_list = [m.strip() for m in models.split(",") if m.strip()]
    
    run_id = str(uuid.uuid4())
    base_dir = os.path.join(settings.TEMP_DATA_DIR, run_id)
    os.makedirs(base_dir, exist_ok=True)
    
    harness_path = os.path.join(base_dir, harness_file.filename or "harness.json")
    with open(harness_path, "wb") as buffer:
        shutil.copyfileobj(harness_file.file, buffer)
    
    seed_db_path = os.path.join(base_dir, seed_db_file.filename or "seed.db")
    with open(seed_db_path, "wb") as buffer:
        shutil.copyfileobj(seed_db_file.file, buffer)
    
    tool_schema_path = os.path.join(base_dir, tool_schema_file.filename or "tools.json")
    with open(tool_schema_path, "wb") as buffer:
        shutil.copyfileobj(tool_schema_file.file, buffer)
    
    if label:
        label_path = os.path.join(base_dir, "label.txt")
        with open(label_path, "w") as f:
            f.write(label)
    
    if extra_context:
        extra_context_path = os.path.join(base_dir, "extra_context.txt")
        with open(extra_context_path, "w") as f:
            f.write(extra_context)
    
    task = process_prompt_evaluation.delay(
        run_id=run_id,
        base_dir=base_dir,
        harness_path=harness_path,
        seed_db_path=seed_db_path,
        tool_schema_path=tool_schema_path,
        label=label,
        extra_context=extra_context,
        strategy=strategy,
        models=model_list
    )
    
    metadata_path = os.path.join(base_dir, "task_metadata.json")
    with open(metadata_path, "w") as f:
        json.dump({
            "task_id": task.id,
            "run_id": run_id,
            "base_dir": base_dir,
            "label": label,
            "agent_type": "prompt_evaluator",
            "strategy": strategy,
            "models": model_list
        }, f)
    
    return {
        "status": "Queued",
        "task_id": task.id,
        "run_id": run_id,
        "label": label,
        "agent_type": "prompt_evaluator",
        "strategy": strategy,
        "models": model_list,
        "extra_context": "Provided" if extra_context else None,
        "message": f"Use GET /result/{task.id} to check status or GET /download/{task.id} to download report"
    }


@router.post("/evaluate-verifier")
async def evaluate_verifier(
    harness_file: UploadFile = File(...),
    seed_db_file: UploadFile = File(...),
    tool_schema_file: UploadFile = File(...),
    label: Optional[str] = Form(None),
    extra_context: Optional[str] = Form(None),
    strategy: str = Form("single"),
    models: Optional[str] = Form(None)
):
    from backend.worker.tasks import process_verifier_evaluation
    
    valid_strategies = ["single", "parallel", "consensus"]
    if strategy not in valid_strategies:
        return {"error": f"Unknown strategy: {strategy}. Available: {valid_strategies}"}
    
    model_list = None
    if models:
        model_list = [m.strip() for m in models.split(",") if m.strip()]
    
    run_id = str(uuid.uuid4())
    base_dir = os.path.join(settings.TEMP_DATA_DIR, run_id)
    os.makedirs(base_dir, exist_ok=True)
    
    harness_path = os.path.join(base_dir, harness_file.filename or "harness.json")
    with open(harness_path, "wb") as buffer:
        shutil.copyfileobj(harness_file.file, buffer)
    
    seed_db_path = os.path.join(base_dir, seed_db_file.filename or "seed.db")
    with open(seed_db_path, "wb") as buffer:
        shutil.copyfileobj(seed_db_file.file, buffer)
    
    tool_schema_path = os.path.join(base_dir, tool_schema_file.filename or "tools.json")
    with open(tool_schema_path, "wb") as buffer:
        shutil.copyfileobj(tool_schema_file.file, buffer)
    
    if label:
        label_path = os.path.join(base_dir, "label.txt")
        with open(label_path, "w") as f:
            f.write(label)
    
    if extra_context:
        extra_context_path = os.path.join(base_dir, "extra_context.txt")
        with open(extra_context_path, "w") as f:
            f.write(extra_context)
    
    task = process_verifier_evaluation.delay(
        run_id=run_id,
        base_dir=base_dir,
        harness_path=harness_path,
        seed_db_path=seed_db_path,
        tool_schema_path=tool_schema_path,
        label=label,
        extra_context=extra_context,
        strategy=strategy,
        models=model_list
    )
    
    metadata_path = os.path.join(base_dir, "task_metadata.json")
    with open(metadata_path, "w") as f:
        json.dump({
            "task_id": task.id,
            "run_id": run_id,
            "base_dir": base_dir,
            "label": label,
            "agent_type": "verifier_evaluator",
            "strategy": strategy,
            "models": model_list
        }, f)
    
    return {
        "status": "Queued",
        "task_id": task.id,
        "run_id": run_id,
        "label": label,
        "agent_type": "verifier_evaluator",
        "strategy": strategy,
        "models": model_list,
        "extra_context": "Provided" if extra_context else None,
        "message": f"Use GET /result/{task.id} to check status or GET /download/{task.id} to download report"
    }
