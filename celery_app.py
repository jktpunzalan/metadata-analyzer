# celery_app.py
from celery import Celery
import os

# Configure Celery
def make_celery():
    broker_url = os.environ.get('CELERY_BROKER_URL', 'redis://localhost:6379/0')
    result_backend = os.environ.get('CELERY_RESULT_BACKEND', 'redis://localhost:6379/0')
    
    celery = Celery(
        'metadata_repository',
        broker=broker_url,
        backend=result_backend,
        include=['celery_tasks']
    )
    
    # Configuration
    celery.conf.update(
        task_serializer='json',
        accept_content=['json'],
        result_serializer='json',
        timezone='UTC',
        enable_utc=True,
        task_track_started=True,
        task_time_limit=120 * 60,  # 2 hours 
        task_soft_time_limit=110 * 60,  # 1 hour 50 minutes
        worker_prefetch_multiplier=1,
        worker_max_tasks_per_child=1000,
    )
    
    return celery

celery = make_celery()