#!/usr/bin/env python3
"""
Monitor and download harness evaluation results.

Usage:
    python monitor_eval.py <task_id> [options]

Examples:
    python monitor_eval.py abc123-def456
    python monitor_eval.py abc123-def456 --output results/my_eval.md
    python monitor_eval.py abc123-def456 --poll 10
"""

import argparse
import json
import os
import sys
import time
import requests

API_BASE = "http://localhost:8000"


def get_status(task_id: str) -> dict:
    try:
        response = requests.get(f"{API_BASE}/result/{task_id}")
        response.raise_for_status()
        return response.json()
    except requests.exceptions.RequestException as e:
        return {"error": str(e)}


def download_report(task_id: str, output_path: str) -> bool:
    try:
        response = requests.get(f"{API_BASE}/download/{task_id}")
        response.raise_for_status()
        
        with open(output_path, 'w') as f:
            f.write(response.text)
        
        return True
    except requests.exceptions.RequestException as e:
        print(f"❌ Download failed: {e}")
        return False


def get_logs(task_id: str, lines: int = 50) -> str:
    try:
        response = requests.get(f"{API_BASE}/logs/{task_id}?lines={lines}")
        response.raise_for_status()
        data = response.json()
        return data.get('logs', '')
    except requests.exceptions.RequestException:
        return ""


def monitor(task_id: str, output_path: str = None, poll_interval: int = 30, show_logs: bool = False):
    print(f"📊 Monitoring task: {task_id}")
    print(f"   Poll interval: {poll_interval}s")
    print()
    
    start_time = time.time()
    last_state = None
    
    while True:
        status = get_status(task_id)
        
        if "error" in status:
            print(f"❌ Error: {status['error']}")
            sys.exit(1)
        
        state = status.get('state', 'UNKNOWN')
        elapsed = int(time.time() - start_time)
        elapsed_str = f"{elapsed // 60}m {elapsed % 60}s"
        
        if state != last_state:
            print(f"⏱️  [{elapsed_str}] State: {state}")
            last_state = state
        
        if state == "SUCCESS":
            print()
            print(f"✅ Evaluation completed!")
            
            label = status.get('label', task_id)
            report_length = status.get('full_report_length', 0)
            preview = status.get('report_preview', '')[:200]
            
            print(f"   Label: {label}")
            print(f"   Report size: {report_length} chars")
            print()
            
            if preview:
                print("📄 Preview:")
                print("-" * 60)
                print(preview + "...")
                print("-" * 60)
                print()
            
            if output_path is None:
                output_path = f"{label}.md"
            
            print(f"📥 Downloading to: {output_path}")
            if download_report(task_id, output_path):
                print(f"✅ Report saved!")
                print()
                print(f"View with: cat {output_path} | head -100")
            
            break
        
        elif state == "FAILURE":
            print()
            print(f"❌ Evaluation failed!")
            
            if show_logs:
                logs = get_logs(task_id, 100)
                if logs:
                    print()
                    print("📋 Recent logs:")
                    print("-" * 60)
                    print(logs[-2000:])
                    print("-" * 60)
            
            sys.exit(1)
        
        elif state in ["PENDING", "STARTED"]:
            if show_logs:
                logs = get_logs(task_id, 20)
                if logs:
                    last_lines = logs.strip().split('\n')[-5:]
                    for line in last_lines:
                        if line.strip():
                            print(f"   📝 {line[:100]}")
            
            time.sleep(poll_interval)
        
        else:
            print(f"   Unknown state: {state}")
            time.sleep(poll_interval)


def main():
    parser = argparse.ArgumentParser(
        description="Monitor and download harness evaluation results",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python monitor_eval.py abc123-def456
  python monitor_eval.py abc123-def456 --output results/my_eval.md
  python monitor_eval.py abc123-def456 --poll 10 --logs
        """
    )
    
    parser.add_argument("task_id", help="Task ID to monitor")
    parser.add_argument("-o", "--output", help="Output file path (default: <label>.md)")
    parser.add_argument("--poll", type=int, default=30, help="Poll interval in seconds (default: 30)")
    parser.add_argument("--logs", action="store_true", help="Show recent logs while waiting")
    parser.add_argument("--status", action="store_true", help="Just check status once and exit")
    
    args = parser.parse_args()
    
    if args.status:
        status = get_status(args.task_id)
        print(json.dumps(status, indent=2))
        return
    
    try:
        monitor(
            task_id=args.task_id,
            output_path=args.output,
            poll_interval=args.poll,
            show_logs=args.logs
        )
    except KeyboardInterrupt:
        print("\n\n⚠️  Monitoring stopped. Task is still running.")
        print(f"   Resume with: python monitor_eval.py {args.task_id}")


if __name__ == "__main__":
    main()

