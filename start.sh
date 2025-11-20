#!/bin/bash

# Start Celery Worker
# We explicitly point to 'src.main.celery_app'
# -c 4 means 4 concurrent tasks (Threads/Processes)
celery -A src.main.celery_app worker --loglevel=info -c 4 &

# Start FastAPI
uvicorn src.main:app --host 0.0.0.0 --port 8000