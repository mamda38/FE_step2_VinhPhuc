from typing import Optional

from celery import Task
from httpx import HTTPError
from pymongo.errors import PyMongoError
from redis.exceptions import RedisError
from requests import RequestException

from app.core.celery_app import celery_app
from app.core.celery_runtime import ensure_worker_started, run_async
from app.core.config import settings
from app.services.agv_dashboard_service import (
    get_all_robots_payload_data,
    get_area_efficiency_by_1d,
    get_area_efficiency_by_6d_from_hourly,
    get_area_efficiency_by_8d,
    get_data_by_time,
    get_robot_data_by_task,
    get_success_task_by_hour,
    get_system_efficiency_hourly_8h,
    get_system_payload_efficiency_hourly_8h,
    get_system_speed_and_payload_daily_7d,
    get_task_dashboard,
    get_task_details_stats,
    get_task_duration_distribution,
)
from shared.logging import get_logger

logger = get_logger("camera_ai_celery")


class DashboardTask(Task):
    autoretry_for = (ConnectionError, TimeoutError, PyMongoError, RedisError, RequestException, HTTPError)
    retry_backoff = True
    retry_jitter = True
    max_retries = settings.celery_task_max_retries
    default_retry_delay = settings.celery_task_default_retry_delay


@celery_app.task(bind=True, base=DashboardTask, name="app.tasks.dashboard.get_task_dashboard_task")
def get_task_dashboard_task(self, area_id: str):
    ensure_worker_started()
    return run_async(get_task_dashboard(area_id))


@celery_app.task(bind=True, base=DashboardTask, name="app.tasks.dashboard.get_robot_data_by_task_task")
def get_robot_data_by_task_task(self, order_id: str):
    ensure_worker_started()
    return run_async(get_robot_data_by_task(order_id))


@celery_app.task(bind=True, base=DashboardTask, name="app.tasks.dashboard.get_success_task_by_hour_task")
def get_success_task_by_hour_task(self, area_id: Optional[str], group_id: Optional[str]):
    ensure_worker_started()
    return run_async(get_success_task_by_hour(area_id=area_id, group_id=group_id))


@celery_app.task(bind=True, base=DashboardTask, name="app.tasks.dashboard.get_system_efficiency_hourly_8h_task")
def get_system_efficiency_hourly_8h_task(self, area_id: Optional[str], group_id: Optional[str]):
    ensure_worker_started()
    return run_async(get_system_efficiency_hourly_8h(area_id=area_id, group_id=group_id))


@celery_app.task(bind=True, base=DashboardTask, name="app.tasks.dashboard.get_system_payload_efficiency_hourly_8h_task")
def get_system_payload_efficiency_hourly_8h_task(self, area_id: Optional[str], group_id: Optional[str]):
    ensure_worker_started()
    return run_async(get_system_payload_efficiency_hourly_8h(area_id=area_id, group_id=group_id))


@celery_app.task(bind=True, base=DashboardTask, name="app.tasks.dashboard.get_system_speed_and_payload_daily_7d_task")
def get_system_speed_and_payload_daily_7d_task(self, area_id: Optional[str], group_id: Optional[str]):
    ensure_worker_started()
    return run_async(get_system_speed_and_payload_daily_7d(area_id=area_id, group_id=group_id))


@celery_app.task(bind=True, base=DashboardTask, name="app.tasks.dashboard.get_data_by_time_task")
def get_data_by_time_task(self, time_filter: str, device_code: Optional[str]):
    ensure_worker_started()
    return run_async(get_data_by_time(time_filter=time_filter, device_code=device_code))


@celery_app.task(bind=True, base=DashboardTask, name="app.tasks.dashboard.get_all_robots_payload_data_task")
def get_all_robots_payload_data_task(
    self,
    area_id: Optional[str],
    start_date: Optional[str],
    end_date: Optional[str],
    device_code: Optional[str],
):
    ensure_worker_started()
    return run_async(
        get_all_robots_payload_data(
            area_id=area_id,
            start_date=start_date,
            end_date=end_date,
            device_code=device_code,
        )
    )


@celery_app.task(bind=True, base=DashboardTask, name="app.tasks.dashboard.get_task_details_stats_task")
def get_task_details_stats_task(
    self,
    area_id: Optional[str],
    start_date: Optional[str],
    end_date: Optional[str],
    device_code: Optional[str],
):
    ensure_worker_started()
    return run_async(
        get_task_details_stats(
            area_id=area_id,
            start_date=start_date,
            end_date=end_date,
            device_code=device_code,
        )
    )


@celery_app.task(bind=True, base=DashboardTask, name="app.tasks.dashboard.get_task_duration_distribution_task")
def get_task_duration_distribution_task(
    self,
    area_id: Optional[str],
    start_date: Optional[str],
    end_date: Optional[str],
    device_code: Optional[str],
):
    ensure_worker_started()
    return run_async(
        get_task_duration_distribution(
            area_id=area_id,
            start_date=start_date,
            end_date=end_date,
            device_code=device_code,
        )
    )


@celery_app.task(bind=True, base=DashboardTask, name="app.tasks.dashboard.get_area_efficiency_by_8d_task")
def get_area_efficiency_by_8d_task(self, area_id: str, group_id: Optional[str]):
    ensure_worker_started()
    return run_async(get_area_efficiency_by_8d(area_id, group_id=group_id))


@celery_app.task(bind=True, base=DashboardTask, name="app.tasks.dashboard.get_area_efficiency_by_1d_task")
def get_area_efficiency_by_1d_task(self, area_id: str):
    ensure_worker_started()
    return run_async(get_area_efficiency_by_1d(area_id))


@celery_app.task(bind=True, base=DashboardTask, name="app.tasks.dashboard.get_area_efficiency_by_6d_from_hourly_task")
def get_area_efficiency_by_6d_from_hourly_task(self, area_id: str):
    ensure_worker_started()
    return run_async(get_area_efficiency_by_6d_from_hourly(area_id))
