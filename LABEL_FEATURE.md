# 🏷️ Run Labels Feature

## Problem Solved

When submitting multiple analysis jobs, you had no way to identify which report belonged to which run. Now you can label each run with a meaningful name!

## What Changed

### 1. **Web UI** - Label Input Field
- Added a "Run Label" text field at the top of the upload form
- **Recommended** to use, but optional
- Example labels: `task3_run1`, `gpt-5-experiment-1`, `baseline-test`

### 2. **Job Display** - Labels Shown Prominently
- Labels appear as the **main heading** in job cards
- Unlabeled jobs show "Unlabeled" in italics
- Makes it instantly clear which job is which

### 3. **Report Downloads** - Named Files
- **With label**: Downloads as `report_task3_run1.md`
- **Without label**: Downloads as `report_{uuid}.md`

### 4. **API Enhancement** - Label Parameter
```bash
POST /analyze
  - trace_file (required)
  - db_file (optional)
  - label (optional) ← NEW!
```

### 5. **Command Line Support**
```bash
# Submit with label
python submit_job.py trace.json db.db "my-run-label"

# Submit without db but with label
python submit_job.py trace.json "" "my-run-label"
```

### 6. **Batch Submission Script**
Auto-labels runs based on folder structure!

```bash
python submit_batch.py /path/to/task3/runs/
```

This will:
- Find all `result.json` or `run_*.json` files
- Auto-generate labels like `task3_run_1`, `task3_run_2`, etc.
- Show you what it found before submitting
- Submit all at once

## Usage Examples

### Example 1: Web UI Submission
1. Open http://localhost:8000
2. Enter label: `task3_gpt5_run1`
3. Select your files
4. Submit
5. See "task3_gpt5_run1" in the job list
6. Download as `report_task3_gpt5_run1.md`

### Example 2: Single Command Line
```bash
python submit_job.py \
  extracted_runs/task_196/grok-4/1/result.json \
  extracted_runs/task_196/grok-4/1/jira_mcp_*.db \
  "task196_grok4_run1"
```

### Example 3: Batch Submission
```bash
# For the task3 runs we created earlier
python submit_batch.py "/Users/ipriyam26/Downloads/Eval-V2 SDK/task3/runs/"

# Output:
# Found 8 run(s) to submit:
#   1. task3_run_1
#   2. task3_run_2
#   ...
#   8. task3_run_8
# Submit all 8 runs? (y/n):
```

## Benefits

✅ **Instant identification** - Know which job is which at a glance  
✅ **Organized reports** - Downloads have meaningful filenames  
✅ **Team collaboration** - Everyone can see what each run is for  
✅ **Batch processing** - Auto-label dozens of runs at once  
✅ **Backwards compatible** - Labels are optional, system works without them  

## Tips

### Good Label Examples
- `task3_run1` - Task and run number
- `gpt-5-baseline` - Model and experiment type
- `sprint4-auth-test` - Feature being tested
- `2024-11-20_experiment1` - Date-based

### Label Naming Tips
- Keep it short but descriptive
- Use underscores or dashes instead of spaces
- Include task/experiment identifier
- Add run number if doing multiple runs
- Avoid special characters (stick to: a-z, 0-9, -, _)

## Backward Compatibility

All existing functionality still works:
- ✅ Can submit without labels (optional)
- ✅ Old jobs without labels still work
- ✅ API accepts jobs without labels
- ✅ Downloads work with or without labels

The system gracefully handles both labeled and unlabeled jobs!

