import os

# --- BROKER SETTINGS ---
# Connect to the Redis container
broker_url = os.getenv("CELERY_BROKER_URL", "redis://redis:6379/0")
result_backend = os.getenv("CELERY_RESULT_BACKEND", "redis://redis:6379/0")

# --- SERIALIZATION ---
task_serializer = "json"
result_serializer = "json"
accept_content = ["json"]
timezone = "UTC"
enable_utc = True

# --- WORKER OPTIMIZATIONS FOR LLM TASKS ---

# 1. Prefetch = 1
# CRITICAL for LLM Agents. 
# Default is 4. If one task takes 2 minutes, we don't want a worker 
# to hoard 3 other tasks in memory while other workers are idle.
worker_prefetch_multiplier = 1

# 2. Acks Late = True
# Only confirm the task is done AFTER the function returns.
# If the container crashes mid-analysis, the task stays in Redis 
# and is retried by another worker.
task_acks_late = True

# 3. Concurrency
# How many threads/processes to run. 
# controlled via command line in start.sh, but can be set here:
# worker_concurrency = 4 

# --- RATE LIMITING ---
# Global default rate limit for all tasks (protects OpenAI quota)
# This ensures no worker processes more than 20 tasks per minute combined.
task_default_rate_limit = "20/m"