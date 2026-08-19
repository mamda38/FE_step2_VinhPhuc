import hashlib
import json
from typing import Any, Dict

from celery import Task
from httpx import HTTPError
from pymongo.errors import PyMongoError
from redis.exceptions import RedisError
from requests import RequestException

from app.core.celery_app import celery_app
from app.core.celery_runtime import ensure_worker_started, run_async
from app.core.config import settings
from app.core.redis import get_redis
from app.services.agv_dashboard_service import get_agv_position, get_total_robot_info, save_agv_data
from app.services.notification_service import filter_notification
from app.services.realtime_event_bus import publish_realtime_event
from app.services.task_service import filter_raw_task
from shared.logging import get_logger

logger = get_logger("camera_ai_celery")
IDEMPOTENCY_TTL_SECONDS = 60 * 60


def _fingerprint(kind: str, payload: Any) -> str:
    body = json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str)
    digest = hashlib.sha256(body.encode("utf-8")).hexdigest()
    return f"{kind}:{digest}"


async def _claim_once(fingerprint: str, retries: int = 0) -> bool:
    if retries > 0:
        return True

    redis = get_redis()
    if redis is None:
        return True

    key = f"celery:idempotency:{fingerprint}"
    return bool(await redis.set(key, "processing", ex=IDEMPOTENCY_TTL_SECONDS, nx=True))


async def _mark_done(fingerprint: str) -> None:
    redis = get_redis()
    if redis is None:
        return
    await redis.set(f"celery:idempotency:{fingerprint}", "done", ex=IDEMPOTENCY_TTL_SECONDS)


class IngestionTask(Task):
    autoretry_for = (ConnectionError, TimeoutError, PyMongoError, RedisError, RequestException, HTTPError)
    retry_backoff = True
    retry_jitter = True
    max_retries = settings.celery_task_max_retries
    default_retry_delay = settings.celery_task_default_retry_delay


def enqueue_robot_data(payload: Any):
    return process_robot_data.apply_async(
        args=[payload],
        task_id=_fingerprint("robot-data", payload),
        queue=settings.celery_ingestion_queue,
    )


def enqueue_task_status(payload: Dict[str, Any]):
    return process_task_status.apply_async(
        args=[payload],
        task_id=_fingerprint("task-status", payload),
        queue=settings.celery_ingestion_queue,
    )


def enqueue_notification(payload: Dict[str, Any]):
    return process_notification.apply_async(
        args=[payload],
        task_id=_fingerprint("notification", payload),
        queue=settings.celery_ingestion_queue,
    )


@celery_app.task(bind=True, base=IngestionTask, name="app.tasks.ingestion.process_robot_data")
def process_robot_data(self, payload: Any):
    ensure_worker_started()
    return run_async(_process_robot_data(payload, retries=self.request.retries))


async def _process_robot_data(payload: Any, retries: int = 0):
    fingerprint = _fingerprint("robot-data", payload)
    records = payload if isinstance(payload, list) else []
    logger.info(
        "[robot-data] Bắt đầu task: records=%s fingerprint=%s retry=%s queue=%s",
        len(records),
        fingerprint[:24] + "..." if len(fingerprint) > 24 else fingerprint,
        retries,
        settings.celery_ingestion_queue,
    )

    if not await _claim_once(fingerprint, retries=retries):
        logger.info(
            "[robot-data] Skip duplicate (idempotency): %s — không save/publish lại",
            fingerprint[:48],
        )
        return {"status": "skipped", "reason": "duplicate", "fingerprint": fingerprint}

    save_result = await save_agv_data(payload)
    logger.info("[robot-data] save_agv_data result: %s", save_result)

    grouped_agv_data = await get_agv_position(payload)
    if not grouped_agv_data:
        logger.warning(
            "[robot-data] grouped_data rỗng — không gọi Redis publish agv_info "
            "(xem log [robot-data][group] phía trên)",
        )

    # ws_target_area_id = area_id (FE/test.html: /ws/group/{area_id})
    publish_results = []
    for ws_target_area_id, robots_list in grouped_agv_data.items():
        try:
            robot_info = await get_total_robot_info({"areaId": ws_target_area_id})
        except Exception as e:
            logger.warning(
                "[robot-data] get_total_robot_info lỗi areaId=%s: %s — vẫn publish robots_list",
                ws_target_area_id,
                e,
            )
            robot_info = {"status": "error", "message": str(e)}

        message_data = {
            "type": "agv_info",
            "info": robot_info,
            "data": robots_list,
        }
        published = await publish_realtime_event("group", message_data, ws_target_area_id)
        publish_results.append(
            {
                "ws_target_area_id": ws_target_area_id,
                "robots": len(robots_list),
                "redis_ok": published,
            }
        )
        if published:
            logger.info(
                "[robot-data] agv_info đã đẩy Redis: ws_target_area_id=%s robots=%s "
                "(FE/test.html: ws://<host>/ws/group/%s)",
                ws_target_area_id,
                len(robots_list),
                ws_target_area_id,
            )
        else:
            logger.warning(
                "[robot-data] agv_info KHÔNG lên Redis: ws_target_area_id=%s robots=%s",
                ws_target_area_id,
                len(robots_list),
            )

    await _mark_done(fingerprint)
    result = {
        "status": "success",
        "groups": list(grouped_agv_data.keys()),
        "publish_results": publish_results,
    }
    logger.info("[robot-data] Hoàn tất task: %s", result)
    return result


@celery_app.task(bind=True, base=IngestionTask, name="app.tasks.ingestion.process_task_status")
def process_task_status(self, payload: Dict[str, Any]):
    ensure_worker_started()
    return run_async(_process_task_status(payload, retries=self.request.retries))


async def _process_task_status(payload: Dict[str, Any], retries: int = 0):
    fingerprint = _fingerprint("task-status", payload)
    if not await _claim_once(fingerprint, retries=retries):
        logger.info(f"Skip duplicate task-status task: {fingerprint}")
        return {"status": "skipped", "reason": "duplicate", "fingerprint": fingerprint}

    data = await filter_raw_task(payload)
    task_data = data.get("tasks", {}) if isinstance(data, dict) else {}
    if data.get("status") == "success" and task_data:
        await publish_realtime_event("group", task_data, task_data.get("group_id"))
        await publish_realtime_event("route", task_data, task_data.get("route_id"))
        logger.info(
            "Published task-status realtime event to group %s and route %s",
            task_data.get("group_id"),
            task_data.get("route_id"),
        )

    await _mark_done(fingerprint)
    return data


@celery_app.task(bind=True, base=IngestionTask, name="app.tasks.ingestion.process_notification")
def process_notification(self, payload: Dict[str, Any]):
    ensure_worker_started()
    return run_async(_process_notification(payload, retries=self.request.retries))


async def _process_notification(payload: Dict[str, Any], retries: int = 0):
    fingerprint = _fingerprint("notification", payload)
    if not await _claim_once(fingerprint, retries=retries):
        logger.info(f"Skip duplicate notification task: {fingerprint}")
        return {"status": "skipped", "reason": "duplicate", "fingerprint": fingerprint}

    result = await filter_notification(payload, emit_mode="redis")
    await _mark_done(fingerprint)
    return result
