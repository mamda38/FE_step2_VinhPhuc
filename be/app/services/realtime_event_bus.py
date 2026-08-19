import json
from typing import Any, Literal, Optional

from app.core.config import settings
from app.core.redis import get_redis
from shared.logging import get_logger

logger = get_logger("camera_ai_app")
ingestion_logger = get_logger("camera_ai_celery")
RealtimeScope = Literal["group", "route", "global"]


async def publish_realtime_event(
    scope: RealtimeScope,
    payload: Any,
    target: Optional[str] = None,
) -> bool:
    """Publish a realtime event for the API process to broadcast over WebSocket."""
    redis = get_redis()
    if redis is None:
        msg = "Realtime event skipped because Redis is unavailable (worker chưa connect Redis?)"
        logger.warning(msg)
        ingestion_logger.warning("[celery][redis_publish] %s scope=%s target=%s", msg, scope, target)
        return False

    payload_type = None
    if isinstance(payload, dict):
        payload_type = payload.get("type")

    event = {
        "scope": scope,
        "target": str(target) if target is not None else None,
        "payload": payload,
    }

    try:
        subscribers = await redis.publish(
            settings.realtime_events_channel,
            json.dumps(event, ensure_ascii=False),
        )
        ingestion_logger.info(
            "[celery][redis_publish] OK channel=%s scope=%s ws_target=%s payload_type=%s "
            "redis_subscribers=%s (số process API đang subscribe; 0 = không có bridge)",
            settings.realtime_events_channel,
            scope,
            target,
            payload_type,
            subscribers,
        )
        if subscribers == 0:
            ingestion_logger.warning(
                "[celery][redis_publish] Không có subscriber trên channel %s — "
                "FastAPI/RealtimeEventBridge có đang chạy và cùng REDIS_URL không?",
                settings.realtime_events_channel,
            )
        return True
    except Exception as e:
        logger.warning(f"Failed to publish realtime event: {e}")
        ingestion_logger.warning(
            "[celery][redis_publish] FAILED scope=%s target=%s error=%s",
            scope,
            target,
            e,
        )
        return False
