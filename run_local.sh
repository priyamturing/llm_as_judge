#!/bin/bash

export ANTHROPIC_API_KEY=${ANTHROPIC_API_KEY:-"your-api-key-here"}

echo "🚀 Starting LLM Judge locally..."
echo "📊 Web UI will be available at: http://localhost:8000"
echo "🔧 API endpoints at: http://localhost:8000/api/info"
echo ""

cd "$(dirname "$0")"

if [ ! -d "venv" ]; then
    echo "❌ Virtual environment not found. Please run: python3 -m venv venv && source venv/bin/activate && pip install -r requirements.txt"
    exit 1
fi

source venv/bin/activate

redis-server --daemonize yes --port 6379 2>/dev/null || echo "⚠️  Redis already running or not installed"

echo "Starting Celery worker in background..."
celery -A src.main.celery_app worker --loglevel=info &
CELERY_PID=$!

echo "Starting FastAPI server..."
uvicorn src.main:app --host 0.0.0.0 --port 8000 --reload

kill $CELERY_PID 2>/dev/null

