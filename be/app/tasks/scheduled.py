from datetime import datetime, timedelta

from app.core.celery_app import celery_app
from app.core.celery_runtime import ensure_worker_started, run_async
from app.core.config import settings
from app.services.agv_dashboard_service import (
    delete_agv_data_older_than_days,
    reverse_dashboard_data,
    save_agv_work_duration_by_hour,
)
from app.services.task_service import delete_old_tasks_with_status_6
from shared.logging import get_logger

logger = get_logger("camera_ai_celery")


@celery_app.task(name="app.tasks.scheduled.reverse_dashboard_data_task", queue=settings.celery_analytics_queue)
def reverse_dashboard_data_task():
    ensure_worker_started()
    logger.info("Running Celery beat task: reverse_dashboard_data")
    return run_async(reverse_dashboard_data())


@celery_app.task(name="app.tasks.scheduled.delete_agv_data_older_than_days_task", queue=settings.celery_analytics_queue)
def delete_agv_data_older_than_days_task(days_old: int = 30):
    ensure_worker_started()
    logger.info(f"Running Celery beat task: delete_agv_data_older_than_days({days_old})")
    return run_async(delete_agv_data_older_than_days(days_old=days_old))


@celery_app.task(name="app.tasks.scheduled.save_agv_work_duration_by_hour_task", queue=settings.celery_analytics_queue)
def save_agv_work_duration_by_hour_task():
    ensure_worker_started()
    yesterday = datetime.now() - timedelta(days=1)
    logger.info("Running Celery beat task: save_agv_work_duration_by_hour")
    return run_async(save_agv_work_duration_by_hour(target_date=yesterday))


@celery_app.task(name="app.tasks.scheduled.delete_old_tasks_with_status_6_task", queue=settings.celery_analytics_queue)
def delete_old_tasks_with_status_6_task(days_old: int = 30):
    ensure_worker_started()
    logger.info(f"Running Celery beat task: delete_old_tasks_with_status_6({days_old})")
    return run_async(delete_old_tasks_with_status_6(days_old=days_old))
