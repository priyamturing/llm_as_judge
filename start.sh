#!/bin/bash

celery -A backend.worker.celery.celery_app worker --loglevel=info -c 4 &

uvicorn backend.api.app:app --host 0.0.0.0 --port 8000
