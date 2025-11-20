# 🎨 Web UI Guide

A simple, modern web interface to monitor and manage LLM Judge analysis jobs.

## 🚀 Quick Start

### Running with Docker (Recommended)

```bash
docker-compose up --build
```

Then open your browser to: **http://localhost:8000**

### Running Locally (Development)

```bash
./run_local.sh
```

Or manually:
```bash
source venv/bin/activate
redis-server --daemonize yes
celery -A src.main.celery_app worker --loglevel=info &
uvicorn src.main:app --host 0.0.0.0 --port 8000 --reload
```

## 📊 Features

### 1. Submit New Analysis
- **Run Label (Recommended)**: Give your run a meaningful name (e.g., "task3_run1", "gpt-5-exp-1")
  - This label appears in the UI and in the downloaded report filename
  - Makes it easy to identify which analysis is which when submitting multiple runs
- **Trace File (Required)**: Upload the result.json file from your agent run
- **Database File (Optional)**: Upload the final state database (.db file) if available
- Click "Submit Analysis" to queue the job

### 2. Monitor Active Jobs
- **Auto-refresh**: Jobs update every 5 seconds automatically
- **Manual refresh**: Click the refresh button anytime
- **Job Status**:
  - 🔄 **Active**: Currently being analyzed
  - ⏳ **Pending**: Waiting in queue
  - ✅ **Completed**: Analysis finished successfully
  - ❌ **Failed**: Analysis encountered an error

### 3. Download Reports
- When a job completes, a "📥 Download Report" button appears
- Click to download the full forensic analysis as a markdown file
- Use "👁️ View Details" to preview the report in the browser

## 🌟 Key Benefits

✅ **No command line needed** - Everything in the browser  
✅ **Real-time monitoring** - See job progress as it happens  
✅ **Works for everyone** - Anyone can see all jobs, not just their own  
✅ **Simple & clean** - Minimal, modern design that's easy to use  
✅ **Mobile friendly** - Works on phones and tablets too  

## 📱 API Endpoints

The UI uses these existing API endpoints:

- `POST /analyze` - Submit new analysis job
- `GET /queue` - Get all active/queued jobs
- `GET /result/{task_id}` - Get job status and result
- `GET /download/{task_id}` - Download completed report
- `GET /api/info` - API information

## 🎯 Example Workflows

### Single Run Submission (Web UI)

1. **Prepare your files**: Have your `result.json` (and optionally `.db` file) ready
2. **Open the UI**: Navigate to http://localhost:8000
3. **Add a label**: Enter a descriptive name (e.g., "task3_run1")
4. **Upload**: Select your trace file, optionally add database file
5. **Submit**: Click "Submit Analysis"
6. **Monitor**: Watch the job progress in real-time
7. **Download**: When complete, download your forensic report

### Single Run Submission (Command Line)

```bash
# With label
python submit_job.py path/to/result.json path/to/db.db "task3_run1"

# Without database
python submit_job.py path/to/result.json "" "my-experiment"

# Minimal (no label, no db)
python submit_job.py path/to/result.json
```

### Batch Submission (Multiple Runs)

Perfect for submitting many runs at once (like the 8 runs from task3):

```bash
# Submit all runs in a directory
python submit_batch.py /path/to/task3/runs/

# Submit runs from extracted_runs
python submit_batch.py extracted_runs/task_196/grok-4/
```

The script will:
1. Find all `result.json` files recursively
2. Find matching `.db` files automatically
3. Auto-generate labels based on folder structure
4. Show you what it found and ask for confirmation
5. Submit all runs with appropriate labels

Then monitor all jobs in the web UI at http://localhost:8000

## 🔧 Troubleshooting

**UI not loading?**
- Check that port 8000 is not in use
- Verify Docker/services are running: `docker-compose ps`

**Jobs not appearing?**
- Click the manual refresh button
- Check Redis is running: `redis-cli ping` should return `PONG`

**Upload fails?**
- Ensure trace file is valid JSON
- Check file sizes (very large files may timeout)
- Verify FastAPI is running: Check logs with `docker-compose logs -f`

## 🎨 UI Design

The UI features:
- **Gradient purple theme** - Modern and professional
- **Card-based layout** - Easy to scan and understand
- **Color-coded status** - Instantly see job states
- **Smooth animations** - Polished user experience
- **Responsive design** - Works on all screen sizes

Enjoy analyzing! 🔍

