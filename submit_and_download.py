#!/usr/bin/env python3
import os
import requests
import time
import sys
import argparse

API_BASE_URL = "http://localhost:8000"

def infer_task_name(folder_path):
    """Infer task name from folder path"""
    folder_name = os.path.basename(folder_path.rstrip('/'))
    
    if 'task1' in folder_name.lower():
        return 'task1'
    elif 'task2' in folder_name.lower():
        return 'task2'
    elif 'task3' in folder_name.lower():
        return 'task3'
    elif 'task4' in folder_name.lower():
        return 'task4'
    elif 'task5' in folder_name.lower():
        return 'task5'
    
    return input("Enter task name (e.g., task1): ").strip()

def get_output_dir(input_dir):
    """Generate output directory based on input directory"""
    input_dir = input_dir.rstrip('/')
    return f"{input_dir}_reports"

def submit_run(run_dir, run_name, label):
    """Submit a single run for analysis"""
    trace_file_path = os.path.join(run_dir, "run.json")
    
    if not os.path.exists(trace_file_path):
        trace_file_path = os.path.join(run_dir, "result.json")
    
    if not os.path.exists(trace_file_path):
        print(f"❌ Trace file not found in {run_dir}")
        return None
    
    db_files = [f for f in os.listdir(run_dir) if f.endswith(".db")]
    if not db_files:
        print(f"⚠️  No database file found in {run_dir}, submitting without DB")
        db_file_path = None
    else:
        db_file_path = os.path.join(run_dir, db_files[0])
    
    print(f"📤 Submitting {label}...")
    print(f"   Trace: {trace_file_path}")
    if db_file_path:
        print(f"   DB: {db_file_path}")
    
    try:
        files = {
            "trace_file": ("result.json", open(trace_file_path, "rb"), "application/json")
        }
        
        if db_file_path:
            files["db_file"] = (os.path.basename(db_file_path), open(db_file_path, "rb"), "application/octet-stream")
        
        data = {
            "label": label,
            "agent_type": "forensic"
        }
        
        response = requests.post(
            f"{API_BASE_URL}/analyze",
            files=files,
            data=data,
            timeout=30
        )
        
        for f in files.values():
            if hasattr(f[1], 'close'):
                f[1].close()
        
        if response.status_code == 200:
            result = response.json()
            print(f"✅ Success! Task ID: {result.get('task_id')}")
            return result
        else:
            print(f"❌ Failed with status {response.status_code}: {response.text}")
            return None
            
    except Exception as e:
        print(f"❌ Error submitting {label}: {e}")
        return None

def check_task_status(task_id):
    """Check the status of a task"""
    try:
        response = requests.get(f"{API_BASE_URL}/result/{task_id}", timeout=10)
        if response.status_code == 200:
            return response.json()
        return None
    except Exception as e:
        return None

def download_report(task_id, label, output_dir):
    """Download a completed report"""
    try:
        response = requests.get(f"{API_BASE_URL}/download/{task_id}", timeout=30)
        if response.status_code == 200:
            os.makedirs(output_dir, exist_ok=True)
            output_path = os.path.join(output_dir, f"{label}.md")
            
            with open(output_path, "w") as f:
                f.write(response.text)
            
            return output_path
        else:
            print(f"   ❌ Download failed with status {response.status_code}")
            return None
    except Exception as e:
        print(f"   ❌ Error downloading: {e}")
        return None

def poll_and_download(submitted_tasks, output_dir, poll_interval=30):
    """Poll tasks until all are complete and download reports"""
    print(f"\n{'='*80}")
    print(f"⏳ POLLING FOR COMPLETION")
    print(f"{'='*80}\n")
    print(f"📁 Reports will be saved to: {output_dir}")
    print(f"⏱️  Poll interval: {poll_interval}s\n")
    
    pending_tasks = {task["task_id"]: task for task in submitted_tasks}
    completed_tasks = []
    failed_tasks = []
    
    while pending_tasks:
        print(f"\r📊 Status: {len(completed_tasks)} completed, {len(failed_tasks)} failed, {len(pending_tasks)} pending", end="")
        sys.stdout.flush()
        
        for task_id in list(pending_tasks.keys()):
            task_info = pending_tasks[task_id]
            status_data = check_task_status(task_id)
            
            if status_data:
                status = status_data.get("status")
                
                if status == "Success":
                    print(f"\n✅ Completed: {task_info['label']}")
                    
                    output_path = download_report(task_id, task_info['label'], output_dir)
                    if output_path:
                        print(f"   💾 Saved to: {output_path}")
                        completed_tasks.append({**task_info, "output_path": output_path})
                    else:
                        failed_tasks.append({**task_info, "reason": "Download failed"})
                    
                    del pending_tasks[task_id]
                
                elif status == "Failed":
                    error = status_data.get("error", "Unknown error")
                    print(f"\n❌ Failed: {task_info['label']}")
                    print(f"   Error: {error}")
                    failed_tasks.append({**task_info, "reason": error})
                    del pending_tasks[task_id]
        
        if pending_tasks:
            time.sleep(poll_interval)
    
    print(f"\n\n{'='*80}")
    print(f"🎉 ALL TASKS COMPLETED")
    print(f"{'='*80}\n")
    print(f"✅ Completed: {len(completed_tasks)}")
    print(f"❌ Failed: {len(failed_tasks)}")
    print(f"📁 Reports saved to: {output_dir}\n")
    
    if completed_tasks:
        print("📋 Successfully Downloaded Reports:")
        for task in completed_tasks:
            print(f"   • {task['label']}")
            print(f"     {task['output_path']}")
    
    if failed_tasks:
        print("\n❌ Failed Tasks:")
        for task in failed_tasks:
            print(f"   • {task['label']}")
            print(f"     Reason: {task['reason']}")
    
    return completed_tasks, failed_tasks

def main():
    parser = argparse.ArgumentParser(
        description='Submit harness results for evaluation and download reports',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  %(prog)s /Users/ipriyam26/Downloads/harness_results_gemini
  %(prog)s /Users/ipriyam26/Downloads/task2_results --task task2
  %(prog)s /path/to/results --task task1 --model gpt-4 --poll-interval 60
        """
    )
    
    parser.add_argument('folder', help='Path to the harness results folder')
    parser.add_argument('--task', help='Task name (e.g., task1). If not provided, will be inferred from folder name')
    parser.add_argument('--model', default='gemini_2_5_pro', help='Model name for labeling (default: gemini_2_5_pro)')
    parser.add_argument('--poll-interval', type=int, default=30, help='Polling interval in seconds (default: 30)')
    parser.add_argument('--no-download', action='store_true', help='Submit only, skip polling and downloading')
    
    args = parser.parse_args()
    
    harness_dir = os.path.abspath(args.folder)
    
    if not os.path.exists(harness_dir):
        print(f"❌ Directory not found: {harness_dir}")
        return 1
    
    task_name = args.task or infer_task_name(harness_dir)
    output_dir = get_output_dir(harness_dir)
    
    print(f"\n{'='*80}")
    print(f"🚀 SUBMITTING HARNESS RESULTS FOR EVALUATION")
    print(f"{'='*80}\n")
    print(f"📁 Source: {harness_dir}")
    print(f"📁 Output: {output_dir}")
    print(f"🎯 API: {API_BASE_URL}")
    print(f"📝 Task: {task_name}")
    print(f"🤖 Model: {args.model}")
    print()
    
    try:
        response = requests.get(f"{API_BASE_URL}/api/info", timeout=5)
        if response.status_code != 200:
            print(f"⚠️  Warning: API might not be running at {API_BASE_URL}")
    except:
        print(f"❌ Error: Cannot reach API at {API_BASE_URL}")
        print("   Make sure the agent is running with: docker-compose up")
        return 1
    
    run_dirs = sorted([d for d in os.listdir(harness_dir) 
                      if os.path.isdir(os.path.join(harness_dir, d)) and d.startswith("run_")])
    
    if not run_dirs:
        print(f"❌ No run directories found in {harness_dir}")
        return 1
    
    print(f"Found {len(run_dirs)} runs to submit\n")
    
    submitted_tasks = []
    
    for run_dir_name in run_dirs:
        run_dir = os.path.join(harness_dir, run_dir_name)
        label = f"{task_name}_{args.model}_{run_dir_name}"
        
        result = submit_run(run_dir, run_dir_name, label)
        
        if result:
            submitted_tasks.append({
                "task_id": result.get("task_id"),
                "run_id": result.get("run_id"),
                "label": result.get("label")
            })
        
        time.sleep(0.5)
        print()
    
    print(f"\n{'='*80}")
    print(f"📊 SUBMISSION COMPLETE")
    print(f"{'='*80}\n")
    print(f"✅ Successfully submitted: {len(submitted_tasks)}/{len(run_dirs)} runs\n")
    
    if not submitted_tasks:
        return 1
    
    print("📋 Submitted Tasks:")
    for task in submitted_tasks:
        print(f"   • {task['label']}")
        print(f"     Task ID: {task['task_id']}")
    
    if args.no_download:
        print(f"\n💡 Skipping auto-download. Run the script again with the same folder to download later.")
        return 0
    
    completed, failed = poll_and_download(submitted_tasks, output_dir, poll_interval=args.poll_interval)
    
    print(f"\n💡 All reports saved to: {output_dir}")
    return 0 if not failed else 1

if __name__ == "__main__":
    sys.exit(main())



