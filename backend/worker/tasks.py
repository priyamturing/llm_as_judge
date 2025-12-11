import os
import uuid
import datetime
from typing import Optional, List

from backend.worker.celery import celery_app
from backend.core.context import AgentContext
from backend.agents.registry import AgentRegistry
from backend.strategies.base import ExecutionStrategy

import backend.agents.forensic
import backend.agents.mcp_tool
import backend.agents.harness_evaluator
import backend.agents.prompt_evaluator
import backend.agents.verifier_evaluator


@celery_app.task(bind=True, max_retries=2)
def process_analysis(
    self,
    run_id: str,
    base_dir: str,
    has_db: bool = False,
    label: Optional[str] = None,
    extra_context: Optional[str] = None,
    agent_type: str = "forensic",
    tool_name: Optional[str] = None,
    database_id: Optional[str] = None,
    strategy: str = "single",
    models: Optional[List[str]] = None
):
    trace_path = os.path.join(base_dir, "result.json")
    
    db_path = None
    if has_db:
        for f in os.listdir(base_dir):
            if f.endswith(".db"):
                db_path = os.path.join(base_dir, f)
                break
        if not db_path:
            db_path = os.path.join(base_dir, "jira_final.db")
    
    output_path = os.path.join(base_dir, "report.md")
    log_path = os.path.join(base_dir, "execution.log")
    
    try:
        with open(log_path, "w") as f:
            timestamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            f.write(f"[{timestamp}] [INIT] Task started - Run ID: {run_id}\n")
            f.write(f"[{timestamp}] [INIT] Agent Type: {agent_type}\n")
            f.write(f"[{timestamp}] [INIT] Strategy: {strategy}\n")
            f.write(f"[{timestamp}] [INIT] Models: {models or ['default']}\n")
            if label:
                f.write(f"[{timestamp}] [INIT] Label: {label}\n")
    except Exception as e:
        print(f"Warning: Could not initialize log file: {e}")
    
    label_path = os.path.join(base_dir, "label.txt")
    if not label and os.path.exists(label_path):
        with open(label_path, "r") as f:
            label = f.read().strip()
    
    extra_context_path = os.path.join(base_dir, "extra_context.txt")
    if not extra_context and os.path.exists(extra_context_path):
        with open(extra_context_path, "r") as f:
            extra_context = f.read().strip()

    if agent_type == "forensic" and not os.path.exists(trace_path):
        return {"status": "Error", "error": f"{trace_path} not found."}

    try:
        label_str = f" [{label}]" if label else ""
        print(f"[{run_id}]{label_str} Starting Analysis ({agent_type}, {strategy})...")
        if os.path.exists(trace_path):
            print(f"[{run_id}] Trace: {trace_path}")
        if db_path:
            print(f"[{run_id}] Database: {db_path}")
        if extra_context:
            print(f"[{run_id}] Extra Context Provided: {len(extra_context)} characters")
        if models:
            print(f"[{run_id}] Models: {models}")
        
        context = AgentContext(
            trace_path=trace_path if os.path.exists(trace_path) else None,
            db_path=db_path,
            extra_context=extra_context,
            log_file_path=log_path
        )
        
        if strategy == "single":
            model_name = models[0] if models else None
            
            if agent_type == "mcp_tool":
                if not database_id:
                    database_id = str(uuid.uuid4())
                    print(f"[{run_id}] Generated database_id: {database_id}")
                
                from backend.agents.mcp_tool import MCPToolAgent
                agent = MCPToolAgent(
                    context=context,
                    model_name=model_name,
                    tool_name=tool_name,
                    database_id=database_id
                )
            else:
                agent_class = AgentRegistry.get(agent_type)
                if not agent_class:
                    return {"status": "Error", "error": f"Unknown agent type: {agent_type}"}
                agent = agent_class(context=context, model_name=model_name)
            
            report = agent.run()
        else:
            execution_strategy = ExecutionStrategy.get_strategy(strategy)
            agent_class = AgentRegistry.get(agent_type)
            
            if not agent_class:
                return {"status": "Error", "error": f"Unknown agent type: {agent_type}"}
            
            kwargs = {}
            if agent_type == "mcp_tool":
                if not database_id:
                    database_id = str(uuid.uuid4())
                kwargs["tool_name"] = tool_name
                kwargs["database_id"] = database_id
            
            result = execution_strategy.execute(
                agent_class=agent_class,
                context=context,
                models=models or [],
                **kwargs
            )
            
            report = result.final_output
        
        with open(output_path, "w") as f:
            f.write(report)
            
        return {
            "status": "Success", 
            "report": report, 
            "output_path": output_path, 
            "run_id": run_id,
            "label": label,
            "agent_type": agent_type,
            "strategy": strategy,
            "models": models
        }

    except Exception as e:
        print(f"[{run_id}] Failed: {e}")
        import traceback
        traceback.print_exc()
        raise self.retry(exc=e, countdown=5 * (self.request.retries + 1))


@celery_app.task(bind=True, max_retries=2, soft_time_limit=2700, time_limit=3000)
def process_harness_evaluation(
    self,
    run_id: str,
    base_dir: str,
    harness_path: str,
    seed_db_path: str,
    tool_schema_path: str,
    label: Optional[str] = None,
    extra_context: Optional[str] = None,
    strategy: str = "single",
    models: Optional[List[str]] = None
):
    output_path = os.path.join(base_dir, "report.md")
    log_path = os.path.join(base_dir, "execution.log")
    
    try:
        with open(log_path, "w") as f:
            timestamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            f.write(f"[{timestamp}] [INIT] Harness evaluation started - Run ID: {run_id}\n")
            f.write(f"[{timestamp}] [INIT] Strategy: {strategy}\n")
            f.write(f"[{timestamp}] [INIT] Models: {models or ['default']}\n")
            if label:
                f.write(f"[{timestamp}] [INIT] Label: {label}\n")
    except Exception as e:
        print(f"Warning: Could not initialize log file: {e}")
    
    label_path = os.path.join(base_dir, "label.txt")
    if not label and os.path.exists(label_path):
        with open(label_path, "r") as f:
            label = f.read().strip()
    
    extra_context_path = os.path.join(base_dir, "extra_context.txt")
    if not extra_context and os.path.exists(extra_context_path):
        with open(extra_context_path, "r") as f:
            extra_context = f.read().strip()
    
    try:
        label_str = f" [{label}]" if label else ""
        print(f"[{run_id}]{label_str} Starting Harness Evaluation ({strategy})...")
        print(f"[{run_id}] Harness: {harness_path}")
        print(f"[{run_id}] Seed DB: {seed_db_path}")
        print(f"[{run_id}] Tool Schema: {tool_schema_path}")
        if extra_context:
            print(f"[{run_id}] Extra Context Provided: {len(extra_context)} characters")
        if models:
            print(f"[{run_id}] Models: {models}")
        
        context = AgentContext(
            extra_context=extra_context,
            log_file_path=log_path,
            harness_path=harness_path,
            seed_db_path=seed_db_path,
            tool_schema_path=tool_schema_path
        )
        
        if strategy == "single":
            model_name = models[0] if models else None
            
            from backend.agents.harness_evaluator import HarnessEvaluatorAgent
            agent = HarnessEvaluatorAgent(
                context=context,
                model_name=model_name
            )
            
            report = agent.run()
        else:
            execution_strategy = ExecutionStrategy.get_strategy(strategy)
            from backend.agents.harness_evaluator import HarnessEvaluatorAgent
            
            result = execution_strategy.execute(
                agent_class=HarnessEvaluatorAgent,
                context=context,
                models=models or []
            )
            
            report = result.final_output
        
        with open(output_path, "w") as f:
            f.write(report)
        
        return {
            "status": "Success",
            "report": report,
            "output_path": output_path,
            "run_id": run_id,
            "label": label,
            "agent_type": "harness_evaluator",
            "strategy": strategy,
            "models": models
        }
    
    except Exception as e:
        print(f"[{run_id}] Failed: {e}")
        import traceback
        traceback.print_exc()
        raise self.retry(exc=e, countdown=5 * (self.request.retries + 1))


@celery_app.task(bind=True, max_retries=2, soft_time_limit=2700, time_limit=3000)
def process_prompt_evaluation(
    self,
    run_id: str,
    base_dir: str,
    harness_path: str,
    seed_db_path: str,
    tool_schema_path: str,
    label: Optional[str] = None,
    extra_context: Optional[str] = None,
    strategy: str = "single",
    models: Optional[List[str]] = None
):
    output_path = os.path.join(base_dir, "prompt_report.md")
    log_path = os.path.join(base_dir, "prompt_execution.log")
    
    try:
        with open(log_path, "w") as f:
            timestamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            f.write(f"[{timestamp}] [INIT] Prompt evaluation started - Run ID: {run_id}\n")
            f.write(f"[{timestamp}] [INIT] Strategy: {strategy}\n")
            f.write(f"[{timestamp}] [INIT] Models: {models or ['default']}\n")
            if label:
                f.write(f"[{timestamp}] [INIT] Label: {label}\n")
    except Exception as e:
        print(f"Warning: Could not initialize log file: {e}")
    
    label_path = os.path.join(base_dir, "label.txt")
    if not label and os.path.exists(label_path):
        with open(label_path, "r") as f:
            label = f.read().strip()
    
    extra_context_path = os.path.join(base_dir, "extra_context.txt")
    if not extra_context and os.path.exists(extra_context_path):
        with open(extra_context_path, "r") as f:
            extra_context = f.read().strip()
    
    try:
        label_str = f" [{label}]" if label else ""
        print(f"[{run_id}]{label_str} Starting Prompt Evaluation ({strategy})...")
        print(f"[{run_id}] Harness: {harness_path}")
        print(f"[{run_id}] Seed DB: {seed_db_path}")
        print(f"[{run_id}] Tool Schema: {tool_schema_path}")
        if extra_context:
            print(f"[{run_id}] Extra Context Provided: {len(extra_context)} characters")
        if models:
            print(f"[{run_id}] Models: {models}")
        
        context = AgentContext(
            extra_context=extra_context,
            log_file_path=log_path,
            harness_path=harness_path,
            seed_db_path=seed_db_path,
            tool_schema_path=tool_schema_path
        )
        
        if strategy == "single":
            model_name = models[0] if models else None
            
            from backend.agents.prompt_evaluator import PromptEvaluatorAgent
            agent = PromptEvaluatorAgent(
                context=context,
                model_name=model_name
            )
            
            report = agent.run()
            structured_scores = agent.get_structured_scores()
        else:
            effective_strategy = "prompt_consensus" if strategy == "consensus" else strategy
            execution_strategy = ExecutionStrategy.get_strategy(effective_strategy)
            from backend.agents.prompt_evaluator import PromptEvaluatorAgent
            
            result = execution_strategy.execute(
                agent_class=PromptEvaluatorAgent,
                context=context,
                models=models or []
            )
            
            report = result.final_output
            structured_scores = result.metadata.get("consensus_scores") or result.metadata.get("structured_scores")
        
        with open(output_path, "w") as f:
            f.write(report)
        
        return {
            "status": "Success",
            "report": report,
            "output_path": output_path,
            "run_id": run_id,
            "label": label,
            "agent_type": "prompt_evaluator",
            "strategy": strategy,
            "models": models,
            "structured_scores": structured_scores.model_dump() if hasattr(structured_scores, 'model_dump') else structured_scores
        }
    
    except Exception as e:
        print(f"[{run_id}] Prompt Evaluation Failed: {e}")
        import traceback
        traceback.print_exc()
        raise self.retry(exc=e, countdown=5 * (self.request.retries + 1))


@celery_app.task(bind=True, max_retries=2, soft_time_limit=2700, time_limit=3000)
def process_verifier_evaluation(
    self,
    run_id: str,
    base_dir: str,
    harness_path: str,
    seed_db_path: str,
    tool_schema_path: str,
    label: Optional[str] = None,
    extra_context: Optional[str] = None,
    strategy: str = "single",
    models: Optional[List[str]] = None
):
    output_path = os.path.join(base_dir, "verifier_report.md")
    log_path = os.path.join(base_dir, "verifier_execution.log")
    
    try:
        with open(log_path, "w") as f:
            timestamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            f.write(f"[{timestamp}] [INIT] Verifier evaluation started - Run ID: {run_id}\n")
            f.write(f"[{timestamp}] [INIT] Strategy: {strategy}\n")
            f.write(f"[{timestamp}] [INIT] Models: {models or ['default']}\n")
            if label:
                f.write(f"[{timestamp}] [INIT] Label: {label}\n")
    except Exception as e:
        print(f"Warning: Could not initialize log file: {e}")
    
    label_path = os.path.join(base_dir, "label.txt")
    if not label and os.path.exists(label_path):
        with open(label_path, "r") as f:
            label = f.read().strip()
    
    extra_context_path = os.path.join(base_dir, "extra_context.txt")
    if not extra_context and os.path.exists(extra_context_path):
        with open(extra_context_path, "r") as f:
            extra_context = f.read().strip()
    
    try:
        label_str = f" [{label}]" if label else ""
        print(f"[{run_id}]{label_str} Starting Verifier Evaluation ({strategy})...")
        print(f"[{run_id}] Harness: {harness_path}")
        print(f"[{run_id}] Seed DB: {seed_db_path}")
        print(f"[{run_id}] Tool Schema: {tool_schema_path}")
        if extra_context:
            print(f"[{run_id}] Extra Context Provided: {len(extra_context)} characters")
        if models:
            print(f"[{run_id}] Models: {models}")
        
        context = AgentContext(
            extra_context=extra_context,
            log_file_path=log_path,
            harness_path=harness_path,
            seed_db_path=seed_db_path,
            tool_schema_path=tool_schema_path
        )
        
        if strategy == "single":
            model_name = models[0] if models else None
            
            from backend.agents.verifier_evaluator import VerifierEvaluatorAgent
            agent = VerifierEvaluatorAgent(
                context=context,
                model_name=model_name
            )
            
            report = agent.run()
            structured_scores = agent.get_structured_scores()
        else:
            effective_strategy = "verifier_consensus" if strategy == "consensus" else strategy
            execution_strategy = ExecutionStrategy.get_strategy(effective_strategy)
            from backend.agents.verifier_evaluator import VerifierEvaluatorAgent
            
            result = execution_strategy.execute(
                agent_class=VerifierEvaluatorAgent,
                context=context,
                models=models or []
            )
            
            report = result.final_output
            structured_scores = result.metadata.get("consensus_scores") or result.metadata.get("structured_scores")
        
        with open(output_path, "w") as f:
            f.write(report)
        
        return {
            "status": "Success",
            "report": report,
            "output_path": output_path,
            "run_id": run_id,
            "label": label,
            "agent_type": "verifier_evaluator",
            "strategy": strategy,
            "models": models,
            "structured_scores": structured_scores.model_dump() if hasattr(structured_scores, 'model_dump') else structured_scores
        }
    
    except Exception as e:
        print(f"[{run_id}] Verifier Evaluation Failed: {e}")
        import traceback
        traceback.print_exc()
        raise self.retry(exc=e, countdown=5 * (self.request.retries + 1))
