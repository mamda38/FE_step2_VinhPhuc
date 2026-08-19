import asyncio
from typing import Awaitable, Optional, TypeVar

from celery.signals import worker_process_init, worker_process_shutdown

from app.core.config import settings
from app.core.database import close_mongo_connection, connect_to_mongo
from app.core.redis import close_redis_connection, connect_to_redis
from app.services.modbusTCP_service import modbus_device_manager
from shared.logging import setup_logger

logger = setup_logger("camera_ai_celery", settings.log_level, "celery")

T = TypeVar("T")
_worker_loop: Optional[asyncio.AbstractEventLoop] = None
_worker_started = False


def _get_worker_loop() -> asyncio.AbstractEventLoop:
    global _worker_loop
    if _worker_loop is None or _worker_loop.is_closed():
        _worker_loop = asyncio.new_event_loop()
    return _worker_loop


def run_async(awaitable: Awaitable[T]) -> T:
    """Run async service code on the worker process event loop."""
    loop = _get_worker_loop()
    return loop.run_until_complete(awaitable)


async def _startup() -> None:
    await connect_to_mongo(settings.mongo_url, settings.mongo_db)
    await connect_to_redis()
    await modbus_device_manager.start()


async def _shutdown() -> None:
    await modbus_device_manager.stop()
    await close_redis_connection()
    await close_mongo_connection()


def ensure_worker_started() -> None:
    global _worker_started
    if _worker_started:
        return
    run_async(_startup())
    _worker_started = True
    logger.info("Celery worker runtime initialized")


@worker_process_init.connect
def on_worker_process_init(**_kwargs):
    ensure_worker_started()


@worker_process_shutdown.connect
def on_worker_process_shutdown(**_kwargs):
    global _worker_loop, _worker_started
    if not _worker_started:
        return
    try:
        run_async(_shutdown())
    finally:
        if _worker_loop is not None and not _worker_loop.is_closed():
            _worker_loop.close()
        _worker_loop = None
        _worker_started = False
        logger.info("Celery worker runtime stopped")
