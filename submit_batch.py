#!/usr/bin/env python3
import os
import sys
import glob
from submit_job import submit_analysis

def find_runs_in_directory(base_dir):
    """Find all result.json or run_*.json files and their corresponding db files"""
    runs = []
    
    json_patterns = [
        f"{base_dir}/**/result.json",
        f"{base_dir}/**/run_*.json",
        f"{base_dir}/run_*.json"
    ]
    
    for pattern in json_patterns:
        for result_file in glob.glob(pattern, recursive=True):
            result_path = os.path.abspath(result_file)
            result_dir = os.path.dirname(result_path)
            
            db_files = glob.glob(f"{result_dir}/*.db")
            db_path = db_files[0] if db_files else None
            
            relative_path = os.path.relpath(result_path, base_dir)
            parts = relative_path.split(os.sep)
            filename = os.path.basename(result_path).replace('.json', '')
            
            base_dir_abs = os.path.abspath(base_dir)
            parent_folder = os.path.basename(base_dir_abs)
            grandparent = os.path.dirname(base_dir_abs)
            grandparent_folder = os.path.basename(grandparent) if grandparent else None
            
            if filename.startswith('run_'):
                if parent_folder == 'runs' and grandparent_folder:
                    label = f"{grandparent_folder}_{filename}"
                else:
                    label = f"{parent_folder}_{filename}" if parent_folder else filename
            elif len(parts) >= 2:
                label = f"{parts[0]}_{parts[1]}"
            else:
                label = filename
            
            if result_path not in [r['trace'] for r in runs]:
                runs.append({
                    'trace': result_path,
                    'db': db_path,
                    'label': label
                })
    
    return runs

def main():
    if len(sys.argv) < 2:
        print("Usage: python submit_batch.py <directory>")
        print("\nExample:")
        print("  python submit_batch.py extracted_runs/task_196/")
        print("  python submit_batch.py /path/to/Eval-V2\\ SDK/task3/runs/")
        print("\nThis will find all result.json files in the directory and submit them.")
        sys.exit(1)
    
    directory = sys.argv[1]
    
    if not os.path.exists(directory):
        print(f"❌ Error: Directory not found: {directory}")
        sys.exit(1)
    
    runs = find_runs_in_directory(directory)
    
    if not runs:
        print(f"❌ No result.json files found in {directory}")
        sys.exit(1)
    
    print(f"Found {len(runs)} run(s) to submit:\n")
    
    for i, run in enumerate(runs, 1):
        print(f"  {i}. {run['label']}")
        print(f"     Trace: {run['trace']}")
        if run['db']:
            print(f"     DB:    {run['db']}")
        print()
    
    proceed = input(f"Submit all {len(runs)} runs? (y/n): ").strip().lower()
    
    if proceed != 'y':
        print("Cancelled.")
        return
    
    print(f"\n{'='*80}")
    print(f"Starting batch submission...")
    print(f"{'='*80}\n")
    
    for i, run in enumerate(runs, 1):
        print(f"\n[{i}/{len(runs)}] Submitting: {run['label']}")
        print("-" * 80)
        submit_analysis(run['trace'], run['db'], run['label'])
        print()
    
    print(f"\n{'='*80}")
    print(f"✅ Batch submission complete! Submitted {len(runs)} runs.")
    print(f"{'='*80}")
    print(f"\n🌐 View progress at: http://localhost:8000")

if __name__ == "__main__":
    main()

