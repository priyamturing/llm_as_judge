#!/usr/bin/env python3
import requests
import os
import time

task_ids = {
    "task4_run_1": "249dfb8a-5869-4d0c-ae74-2f9c3d769f8e",
    "task4_run_2": "0946f9c7-1a04-437a-a133-6811788d6ec2",
    "task4_run_3": "41eb912a-a063-4426-9c95-8b758fca437b",
    "task4_run_4": "55de14dc-b22e-40e3-842d-f49dc13f8c90",
    "task4_run_5": "cddf84ad-dc2c-484e-8c6e-84e2319f8431",
    "task4_run_6": "0ed0b9ec-7a43-4922-aa6b-23c5628c0ca2",
    "task4_run_7": "46349860-3896-4889-b61e-2b9a156833cc",
    "task4_run_8": "0c921157-fe5b-4332-9a6b-40b653d4857b",
}

API_BASE = "http://localhost:8000"
OUTPUT_DIR = "task4_reports"

os.makedirs(OUTPUT_DIR, exist_ok=True)

print("🔍 Checking status of all task4 jobs...\n")

completed = []
pending = []
failed = []

for label, task_id in task_ids.items():
    try:
        response = requests.get(f"{API_BASE}/result/{task_id}")
        result = response.json()
        status = result.get("status", "Unknown")
        
        if status == "Success":
            completed.append((label, task_id))
            print(f"✅ {label}: Completed")
        elif status == "Failed":
            failed.append((label, task_id))
            print(f"❌ {label}: Failed - {result.get('error', 'Unknown error')}")
        else:
            pending.append((label, task_id))
            state = result.get("state", status)
            print(f"⏳ {label}: {state}")
    except Exception as e:
        print(f"❌ {label}: Error checking status - {e}")

print(f"\n{'='*80}")
print(f"Summary: {len(completed)} completed, {len(pending)} pending, {len(failed)} failed")
print(f"{'='*80}\n")

if not completed:
    print("No completed jobs to download yet. Check back later!")
    exit(0)

print(f"📥 Downloading {len(completed)} completed reports...\n")

for label, task_id in completed:
    try:
        response = requests.get(f"{API_BASE}/download/{task_id}")
        if response.status_code == 200:
            filename = f"{label}_report.md"
            filepath = os.path.join(OUTPUT_DIR, filename)
            with open(filepath, "wb") as f:
                f.write(response.content)
            print(f"✅ Downloaded: {filename}")
        else:
            print(f"❌ Failed to download {label}: {response.status_code}")
    except Exception as e:
        print(f"❌ Error downloading {label}: {e}")

print(f"\n{'='*80}")
print(f"✅ Done! Reports saved to: {OUTPUT_DIR}/")
print(f"{'='*80}")



