from celery import Celery
from celery.schedules import crontab
from kombu import Exchange, Queue

from app.core.config import settings
from app.core import celery_runtime  # noqa: F401  # register worker lifecycle signals


def _redis_url_or_default(value: str | None) -> str:
    return value or settings.redis_url


celery_app = Celery(
    "camera_ai_backend",
    broker=_redis_url_or_default(settings.celery_broker_url),
    backend=_redis_url_or_default(settings.celery_result_backend),
    include=[
        "app.tasks.ingestion",
        "app.tasks.scheduled",
        "app.tasks.dashboard",
    ],
)

default_exchange = Exchange("camera_ai", type="direct")

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="Asia/Ho_Chi_Minh",
    enable_utc=False,
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    result_expires=settings.celery_result_expires,
    task_default_queue=settings.celery_ingestion_queue,
    task_default_exchange="camera_ai",
    task_default_routing_key=settings.celery_ingestion_queue,
    task_queues=(
        Queue(settings.celery_ingestion_queue, default_exchange, routing_key=settings.celery_ingestion_queue),
        Queue(settings.celery_analytics_queue, default_exchange, routing_key=settings.celery_analytics_queue),
        Queue(settings.celery_io_queue, default_exchange, routing_key=settings.celery_io_queue),
        Queue(settings.celery_dashboard_queue, default_exchange, routing_key=settings.celery_dashboard_queue),
    ),
    task_routes={
        "app.tasks.ingestion.*": {"queue": settings.celery_ingestion_queue},
        "app.tasks.scheduled.reverse_dashboard_data_task": {"queue": settings.celery_analytics_queue},
        "app.tasks.scheduled.delete_agv_data_older_than_days_task": {"queue": settings.celery_analytics_queue},
        "app.tasks.scheduled.save_agv_work_duration_by_hour_task": {"queue": settings.celery_analytics_queue},
        "app.tasks.scheduled.delete_old_tasks_with_status_6_task": {"queue": settings.celery_analytics_queue},
        "app.tasks.dashboard.*": {"queue": settings.celery_dashboard_queue},
    },
    beat_schedule={
        "reverse-dashboard-daily": {
            "task": "app.tasks.scheduled.reverse_dashboard_data_task",
            "schedule": crontab(hour=23, minute=0),
            "options": {"queue": settings.celery_analytics_queue},
        },
        "delete-old-agv-data-daily": {
            "task": "app.tasks.scheduled.delete_agv_data_older_than_days_task",
            "schedule": crontab(hour=23, minute=0),
            "kwargs": {"days_old": 30},
            "options": {"queue": settings.celery_analytics_queue},
        },
        "save-agv-work-duration-hourly-daily": {
            "task": "app.tasks.scheduled.save_agv_work_duration_by_hour_task",
            "schedule": crontab(hour=1, minute=0),
            "options": {"queue": settings.celery_analytics_queue},
        },
        "delete-old-status-6-tasks-daily": {
            "task": "app.tasks.scheduled.delete_old_tasks_with_status_6_task",
            "schedule": crontab(hour=11, minute=0),
            "kwargs": {"days_old": 30},
            "options": {"queue": settings.celery_analytics_queue},
        },
    },
)
