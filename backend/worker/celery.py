from celery import Celery
from backend.core.config import settings


celery_app = Celery('judge_queue')

celery_app.conf.update(
    broker_url=settings.CELERY_BROKER_URL,
    result_backend=settings.CELERY_RESULT_BACKEND,
    
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="UTC",
    enable_utc=True,
    
    worker_prefetch_multiplier=settings.WORKER_PREFETCH_MULTIPLIER,
    task_acks_late=settings.TASK_ACKS_LATE,
    task_default_rate_limit=settings.TASK_DEFAULT_RATE_LIMIT,
)

celery_app.autodiscover_tasks(['backend.worker'])





