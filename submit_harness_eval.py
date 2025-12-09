import requests
import os
import sys

API_URL = "http://localhost:8000/evaluate-harness"

HARNESS_FILE = "Harness/sample_task_2.json"
SEED_DB_FILE = "/Users/ipriyam26/Programming/claude/master/jira.db"
TOOL_SCHEMA_FILE = "tool_schema.json"

LABEL = "sample_task_2_consensus_10"
STRATEGY = "consensus"

BASE_MODELS = [
    "openrouter:openai/gpt-5.1-chat",
    "openrouter:moonshotai/kimi-k2-thinking",
    "claude-sonnet-4-5",
    "google:gemini-3-pro-preview",
    "openrouter:x-ai/grok-4.1-fast"
]
REPEAT_COUNT = 2
MODELS = ",".join(BASE_MODELS * REPEAT_COUNT)


def submit_harness_evaluation():
    for f, name in [(HARNESS_FILE, "Harness"), (SEED_DB_FILE, "Seed DB"), (TOOL_SCHEMA_FILE, "Tool Schema")]:
        if not os.path.exists(f):
            print(f"❌ Error: {name} file not found: {f}")
            return

    print(f"🚀 Submitting harness evaluation...")
    print(f"   Harness: {HARNESS_FILE}")
    print(f"   Seed DB: {SEED_DB_FILE}")
    print(f"   Tool Schema: {TOOL_SCHEMA_FILE}")
    print(f"   Strategy: {STRATEGY}")
    print(f"   Models: {MODELS}")
    print(f"   Label: {LABEL}")

    files = {}
    try:
        files = {
            'harness_file': ('harness.json', open(HARNESS_FILE, 'rb'), 'application/json'),
            'seed_db_file': ('seed.db', open(SEED_DB_FILE, 'rb'), 'application/octet-stream'),
            'tool_schema_file': ('tools.json', open(TOOL_SCHEMA_FILE, 'rb'), 'application/json'),
        }
        
        data = {
            'label': LABEL,
            'strategy': STRATEGY,
            'models': MODELS,
        }

        response = requests.post(API_URL, files=files, data=data)
        response.raise_for_status()
        
        result = response.json()
        task_id = result.get('task_id')
        
        print(f"\n✅ Job Submitted Successfully!")
        print(f"   Task ID: {task_id}")
        print(f"   Status URL: http://localhost:8000/result/{task_id}")
        print(f"   Download URL: http://localhost:8000/download/{task_id}")
        print(f"   Logs URL: http://localhost:8000/logs/{task_id}")
        
    except requests.exceptions.RequestException as e:
        print(f"❌ API Request Failed: {e}")
        if hasattr(e, 'response') and e.response:
            print(f"   Response: {e.response.text}")
    finally:
        for f in files.values():
            if hasattr(f[1], 'close'):
                f[1].close()


if __name__ == "__main__":
    if len(sys.argv) >= 2:
        SEED_DB_FILE = sys.argv[1]
    
    submit_harness_evaluation()

