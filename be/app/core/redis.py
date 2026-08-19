from typing import Optional

from redis.asyncio import Redis

from app.core.config import settings
from shared.logging import get_logger

logger = get_logger("camera_ai_app")


class RedisConnection:
    client: Optional[Redis] = None


redis_connection = RedisConnection()


async def connect_to_redis():
    """Create Redis connection for cache usage."""
    if not settings.redis_enabled:
        logger.info("Redis cache is disabled")
        return

    try:
        redis_connection.client = Redis.from_url(
            settings.redis_url,
            encoding="utf-8",
            decode_responses=True,
        )
        await redis_connection.client.ping()
        logger.info("Connected to Redis")
    except Exception as e:
        redis_connection.client = None
        logger.warning(f"Redis connection failed, cache disabled: {e}")


async def close_redis_connection():
    """Close Redis connection."""
    if redis_connection.client:
        await redis_connection.client.close()
        redis_connection.client = None
        logger.info("Disconnected from Redis")


def get_redis() -> Optional[Redis]:
    """Get Redis client. Returns None when Redis is disabled/unavailable."""
    return redis_connection.client
