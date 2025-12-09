#!/bin/bash

export ANTHROPIC_API_KEY=${ANTHROPIC_API_KEY:-"your-api-key-here"}
export STATIC_DIR="$(dirname "$0")/frontend"
export TEMP_DATA_DIR="$(dirname "$0")/temp_data"
export CELERY_BROKER_URL="redis://localhost:6379/0"
export CELERY_RESULT_BACKEND="redis://localhost:6379/0"

echo "🚀 Starting LLM Judge locally..."
echo "📊 Web UI will be available at: http://localhost:8000"
echo "🔧 API endpoints at: http://localhost:8000/api/info"
echo "📋 Available agents: http://localhost:8000/agents"
echo ""

cd "$(dirname "$0")"

if [ ! -d "venv" ]; then
    echo "❌ Virtual environment not found. Please run: python3 -m venv venv && source venv/bin/activate && pip install -r requirements.txt"
    exit 1
fi

source venv/bin/activate

redis-server --daemonize yes --port 6379 2>/dev/null || echo "⚠️  Redis already running or not installed"

echo "Starting Celery worker in background..."
celery -A backend.worker.celery.celery_app worker --loglevel=info &
CELERY_PID=$!

echo "Starting FastAPI server..."
uvicorn backend.api.app:app --host 0.0.0.0 --port 8000 --reload

kill $CELERY_PID 2>/dev/null
