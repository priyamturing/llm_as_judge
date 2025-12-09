#!/usr/bin/env python3
"""
Run harness evaluation on a task file.

Usage:
    python run_eval.py <harness_file> [options]

Examples:
    python run_eval.py Harness/sample_task_1.json
    python run_eval.py task.json --models "claude-sonnet-4-5,google:gemini-3-pro-preview" --repeat 3
    python run_eval.py task.json --strategy single --models "claude-sonnet-4-5"
"""

import argparse
import os
import sys
import requests

API_URL = "http://localhost:8000/evaluate-harness"
DEFAULT_SEED_DB = "/Users/ipriyam26/Programming/claude/master/jira.db"
DEFAULT_TOOL_SCHEMA = "tool_schema.json"

DEFAULT_MODELS = [
    "claude-sonnet-4-5",
    "openrouter:moonshotai/kimi-k2-thinking",
    "google:gemini-3-pro-preview",
    "openrouter:x-ai/grok-4.1-fast",
    "openrouter:deepseek/deepseek-v3.2"
]


def run_evaluation(
    harness_file: str,
    seed_db: str = DEFAULT_SEED_DB,
    tool_schema: str = DEFAULT_TOOL_SCHEMA,
    strategy: str = "consensus",
    models: list = None,
    repeat: int = 1,
    label: str = None
):
    if not os.path.exists(harness_file):
        print(f"❌ Harness file not found: {harness_file}")
        sys.exit(1)
    
    if not os.path.exists(seed_db):
        print(f"❌ Seed database not found: {seed_db}")
        sys.exit(1)
    
    if not os.path.exists(tool_schema):
        print(f"❌ Tool schema not found: {tool_schema}")
        sys.exit(1)
    
    if models is None:
        models = DEFAULT_MODELS
    
    model_list = models * repeat
    models_str = ",".join(model_list)
    
    if label is None:
        base_name = os.path.splitext(os.path.basename(harness_file))[0]
        label = f"{base_name}_{strategy}_{len(model_list)}"
    
    print(f"🚀 Submitting harness evaluation...")
    print(f"   Harness: {harness_file}")
    print(f"   Seed DB: {seed_db}")
    print(f"   Tool Schema: {tool_schema}")
    print(f"   Strategy: {strategy}")
    print(f"   Models: {len(models)} unique × {repeat} = {len(model_list)} total runs")
    print(f"   Label: {label}")
    print()

    files = {}
    try:
        files = {
            'harness_file': ('harness.json', open(harness_file, 'rb'), 'application/json'),
            'seed_db_file': ('seed.db', open(seed_db, 'rb'), 'application/octet-stream'),
            'tool_schema_file': ('tools.json', open(tool_schema, 'rb'), 'application/json'),
        }
        
        data = {
            'label': label,
            'strategy': strategy,
            'models': models_str,
        }

        response = requests.post(API_URL, files=files, data=data)
        response.raise_for_status()
        
        result = response.json()
        task_id = result.get('task_id')
        
        print(f"✅ Job Submitted Successfully!")
        print(f"   Task ID: {task_id}")
        print()
        print(f"📊 Monitor progress:")
        print(f"   python monitor_eval.py {task_id}")
        print()
        print(f"🔗 URLs:")
        print(f"   Status:   http://localhost:8000/result/{task_id}")
        print(f"   Download: http://localhost:8000/download/{task_id}")
        print(f"   Logs:     http://localhost:8000/logs/{task_id}")
        
        return task_id
        
    except requests.exceptions.ConnectionError:
        print(f"❌ Cannot connect to API at {API_URL}")
        print(f"   Make sure the server is running: docker compose up -d")
        sys.exit(1)
    except requests.exceptions.RequestException as e:
        print(f"❌ API Request Failed: {e}")
        if hasattr(e, 'response') and e.response:
            print(f"   Response: {e.response.text}")
        sys.exit(1)
    finally:
        for f in files.values():
            if hasattr(f[1], 'close'):
                f[1].close()


def main():
    parser = argparse.ArgumentParser(
        description="Run harness evaluation on a task file",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python run_eval.py Harness/sample_task_1.json
  python run_eval.py task.json --models "claude-sonnet-4-5,google:gemini-3-pro-preview"
  python run_eval.py task.json --repeat 5
  python run_eval.py task.json --strategy single --models "claude-sonnet-4-5"
        """
    )
    
    parser.add_argument("harness_file", help="Path to harness JSON file")
    parser.add_argument("--seed-db", default=DEFAULT_SEED_DB, help="Path to seed database")
    parser.add_argument("--tool-schema", default=DEFAULT_TOOL_SCHEMA, help="Path to tool schema JSON")
    parser.add_argument("--strategy", choices=["single", "parallel", "consensus"], default="consensus",
                        help="Evaluation strategy (default: consensus)")
    parser.add_argument("--models", help="Comma-separated list of models (default: 5 standard models)")
    parser.add_argument("--repeat", type=int, default=1, help="Number of times to repeat each model (default: 1)")
    parser.add_argument("--label", help="Custom label for the evaluation")
    
    args = parser.parse_args()
    
    models = None
    if args.models:
        models = [m.strip() for m in args.models.split(",") if m.strip()]
    
    run_evaluation(
        harness_file=args.harness_file,
        seed_db=args.seed_db,
        tool_schema=args.tool_schema,
        strategy=args.strategy,
        models=models,
        repeat=args.repeat,
        label=args.label
    )


if __name__ == "__main__":
    main()

