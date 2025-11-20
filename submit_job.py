import requests
import os
import sys
import json

API_URL = "http://localhost:8000/analyze"

TRACE_FILE_PATH = "extracted_runs/task_224/gemini-2.5-pro/2/result.json"
DB_FILE_PATH = None
LABEL = None
EXTRA_CONTEXT = None

def submit_analysis(trace_path, db_path=None, label=None, extra_context=None):
    if not os.path.exists(trace_path):
        print(f"❌ Error: Trace file not found: {trace_path}")
        return

    print(f"🚀 Submitting job...")
    if label:
        print(f"   Label: {label}")
    print(f"   Trace: {trace_path}")
    
    if db_path and not os.path.exists(db_path):
        print(f"❌ Error: DB file not found: {db_path}")
        return

    files = {}
    try:
        files = {'trace_file': open(trace_path, 'rb')}
        data = {}
        
        if db_path:
            files['db_file'] = open(db_path, 'rb')
            print(f"   DB:    {db_path}")
        else:
            print(f"   DB:    Not provided (optional)")
        
        if label:
            data['label'] = label
        
        if extra_context:
            data['extra_context'] = extra_context
            print(f"   Extra Context: {len(extra_context)} characters")

        response = requests.post(API_URL, files=files, data=data)
        response.raise_for_status()
        
        result = response.json()
        task_id = result.get('task_id')
        
        print(f"✅ Job Submitted Successfully!")
        if label:
            print(f"   Label: {label}")
        print(f"   Task ID: {task_id}")
        print(f"   Status URL: http://localhost:8000/result/{task_id}")
        print(f"   Download URL: http://localhost:8000/download/{task_id}")
        
    except requests.exceptions.RequestException as e:
        print(f"❌ API Request Failed: {e}")
        if e.response:
            print(f"   Response: {e.response.text}")
    finally:
        if 'trace_file' in files:
            files['trace_file'].close()
        if 'db_file' in files:
            files['db_file'].close()

if __name__ == "__main__":
    if len(sys.argv) >= 2:
        TRACE_FILE_PATH = sys.argv[1]
        if len(sys.argv) >= 3:
            DB_FILE_PATH = sys.argv[2]
        if len(sys.argv) >= 4:
            LABEL = sys.argv[3]
        if len(sys.argv) >= 5:
            EXTRA_CONTEXT = sys.argv[4]
        
    submit_analysis(TRACE_FILE_PATH, DB_FILE_PATH, LABEL, EXTRA_CONTEXT)

