import json
import re
from datetime import date, datetime
from typing import Any, Optional

from bson import ObjectId
from pydantic import BaseModel

from app.core.redis import get_redis
from shared.logging import get_logger

logger = get_logger("camera_ai_app")

CACHE_KEY_SEPARATOR = ":"
CACHE_KEY_INVALID_CHARS = re.compile(r"[^a-zA-Z0-9_.:-]")


def _normalize_cache_part(value: Any, allow_wildcard: bool = False) -> str:
    text = str(value).strip().replace(" ", "_")
    if allow_wildcard and text == "*":
        return text
    return CACHE_KEY_INVALID_CHARS.sub("_", text)


def make_cache_key(namespace: str, *parts: Any) -> str:
    """Create a normalized Redis key shared by all services."""
    key_parts = [namespace, *[part for part in parts if part is not None]]
    return CACHE_KEY_SEPARATOR.join(_normalize_cache_part(part) for part in key_parts)


def make_cache_pattern(namespace: str, *parts: Any) -> str:
    """Create a normalized Redis pattern for grouped cache invalidation."""
    key_parts = [namespace, *[part for part in parts if part is not None]]
    return CACHE_KEY_SEPARATOR.join(
        _normalize_cache_part(part, allow_wildcard=True)
        for part in key_parts
    )


def to_cacheable(value: Any) -> Any:
    """Convert common app objects into JSON-safe values before caching."""
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json")
    if isinstance(value, list):
        return [to_cacheable(item) for item in value]
    if isinstance(value, tuple):
        return [to_cacheable(item) for item in value]
    if isinstance(value, dict):
        return {str(key): to_cacheable(item) for key, item in value.items()}
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, ObjectId):
        return str(value)
    return value


async def cache_get(key: str) -> Optional[Any]:
    redis = get_redis()
    if redis is None:
        return None

    try:
        value = await redis.get(key)
        if value is None:
            return None
        return json.loads(value)
    except Exception as e:
        logger.warning(f"Redis cache get failed for key '{key}': {e}")
        return None


async def cache_set(key: str, value: Any, ttl_seconds: int):
    redis = get_redis()
    if redis is None:
        return

    try:
        payload = json.dumps(to_cacheable(value), ensure_ascii=False)
        await redis.set(key, payload, ex=ttl_seconds)
    except Exception as e:
        logger.warning(f"Redis cache set failed for key '{key}': {e}")


async def cache_delete(key: str):
    redis = get_redis()
    if redis is None:
        return

    try:
        await redis.delete(key)
    except Exception as e:
        logger.warning(f"Redis cache delete failed for key '{key}': {e}")


async def cache_delete_pattern(pattern: str):
    redis = get_redis()
    if redis is None:
        return

    try:
        keys = [key async for key in redis.scan_iter(match=pattern)]
        if keys:
            await redis.delete(*keys)
    except Exception as e:
        logger.warning(f"Redis cache delete pattern failed for pattern '{pattern}': {e}")
