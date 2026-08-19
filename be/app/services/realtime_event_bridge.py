import asyncio
import contextlib
import json
from typing import Any, Optional

from redis.asyncio import Redis

from app.core.config import settings
from app.services.websocket_service import manager
from shared.logging import get_logger

logger = get_logger("camera_ai_app")


class RealtimeEventBridge:
    def __init__(self) -> None:
        self._task: Optional[asyncio.Task] = None
        self._redis: Optional[Redis] = None
        self._running = False

    async def start(self) -> None:
        if self._running:
            return
        if not settings.redis_enabled:
            logger.info("Realtime event bridge disabled because Redis is disabled")
            return
        self._running = True
        self._redis = Redis.from_url(
            settings.redis_url,
            encoding="utf-8",
            decode_responses=True,
        )
        try:
            await self._redis.ping()
        except Exception as e:
            await self._redis.close()
            self._redis = None
            self._running = False
            logger.warning(f"Realtime event bridge disabled because Redis is unavailable: {e}")
            return
        self._task = asyncio.create_task(self._consume_events())
        logger.info("Realtime event bridge started")

    async def stop(self) -> None:
        self._running = False
        if self._task:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None
        if self._redis:
            await self._redis.close()
            self._redis = None
        logger.info("Realtime event bridge stopped")

    async def _consume_events(self) -> None:
        if self._redis is None:
            return

        pubsub = self._redis.pubsub()
        await pubsub.subscribe(settings.realtime_events_channel)

        try:
            async for message in pubsub.listen():
                if not self._running:
                    break
                if message.get("type") != "message":
                    continue
                await self._handle_event(message.get("data"))
        except asyncio.CancelledError:
            raise
        except Exception as e:
            logger.error(f"Realtime event bridge failed: {e}")
        finally:
            await pubsub.unsubscribe(settings.realtime_events_channel)
            await pubsub.close()

    async def _handle_event(self, raw_event: Any) -> None:
        try:
            event = json.loads(raw_event)
            scope = event.get("scope")
            target = event.get("target")
            payload = event.get("payload")
            message = payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False)

            if scope == "group" and target:
                await manager.broadcast_to_group(str(target), message)
            elif scope == "route" and target:
                await manager.broadcast_to_route(str(target), message)
            elif scope == "global":
                await manager.broadcast(message)
            else:
                logger.warning(f"Unknown realtime event scope/target: {event}")
        except Exception as e:
            logger.error(f"Failed to handle realtime event: {e}")


realtime_event_bridge = RealtimeEventBridge()
