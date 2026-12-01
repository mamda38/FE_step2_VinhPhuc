from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import datetime

from fastapi import APIRouter, HTTPException, Query, WebSocket, WebSocketDisconnect, status

from app.health_alarm.config import (
    AlarmSettings,
    load_camera_area_mapping,
    load_alarm_outputs,
)
from app.health_alarm.alarm_output import HttpAlarmOutputManager
from app.health_alarm.repository import AlarmRepository
from app.health_alarm.realtime import health_alarm_realtime_hub
from app.health_alarm.schemas import (
    BatchProcessResponse,
    HealthEventBatch,
)
from app.health_alarm.service import HealthAlarmService
from shared.logging import get_logger


logger = get_logger("health_alarm")
repository: AlarmRepository | None = None
alarm_service: HealthAlarmService | None = None
startup_error: str | None = None


@asynccontextmanager
async def alarm_router_lifespan(_app):
    global repository, alarm_service, startup_error

    selected_service: HealthAlarmService | None = None
    try:
        settings = AlarmSettings.from_environment()
        camera_mapping = load_camera_area_mapping(settings.camera_mapping_path)
        repository = AlarmRepository(
            settings.history_retention_days, camera_mapping=camera_mapping,
        )
        alarm_outputs = load_alarm_outputs(settings.output_config_path)
        output_manager = HttpAlarmOutputManager(
            alarm_outputs,
            duration_seconds=settings.alarm_duration_seconds,
            on_retry_initial_seconds=settings.on_retry_initial_seconds,
            on_retry_max_seconds=settings.on_retry_max_seconds,
            off_retry_seconds=settings.off_retry_seconds,
        )
        selected_service = HealthAlarmService(
            repository,
            camera_mapping,
            output_manager,
            event_publisher=health_alarm_realtime_hub,
        )
        await selected_service.start()
        alarm_service = selected_service
        startup_error = None
    except Exception as exc:
        alarm_service = None
        startup_error = str(exc)
        logger.exception(f"Health alarm service failed to start: {exc}")

    try:
        yield
    finally:
        if selected_service is not None:
            try:
                await selected_service.stop()
            except Exception as exc:
                logger.exception(f"Health alarm service failed to stop: {exc}")
        await health_alarm_realtime_hub.disconnect_all()
        alarm_service = None


router = APIRouter(
    prefix="/health-events",
    tags=["Health Event Alarm"],
    lifespan=alarm_router_lifespan,
)


def _require_service() -> HealthAlarmService:
    if alarm_service is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "message": "Health alarm service is unavailable",
                "startup_error": startup_error,
            },
        )
    return alarm_service


def _require_repository() -> AlarmRepository:
    if repository is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Health alarm repository is unavailable",
        )
    return repository


@router.websocket("/ws")
async def health_alarm_websocket(websocket: WebSocket):
    await health_alarm_realtime_hub.connect(websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        health_alarm_realtime_hub.disconnect(websocket)
    except Exception as exc:
        health_alarm_realtime_hub.disconnect(websocket)
        logger.warning(f"Health alarm WebSocket connection failed: {exc}")


@router.post("/batch", response_model=BatchProcessResponse)
async def receive_health_event_batch(
    batch: HealthEventBatch,
) -> BatchProcessResponse:
    service = _require_service()
    try:
        return await service.process_batch(batch)
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception(f"Failed to process health event batch {batch.event_id}: {exc}")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Failed to persist health event batch",
        ) from exc


@router.get("/history")
async def get_health_alarm_history(
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=20, ge=1, le=200),
    start_time: datetime | None = Query(default=None),
    end_time: datetime | None = Query(default=None),
    area: str | None = Query(default=None),
    resource_type: str | None = Query(
        default=None, pattern="^(camera|client)$"
    ),
    resource_id: int | None = Query(default=None, ge=0),
    alarm_status: str | None = Query(
        default=None,
        alias="status",
        pattern="^(ACTIVE|RESOLVED)$",
    ),
):
    selected_repository = _require_repository()
    try:
        return await selected_repository.list_history(
            page=page,
            limit=limit,
            start_time=start_time,
            end_time=end_time,
            area=area,
            resource_type=resource_type,
            resource_id=resource_id,
            status=alarm_status,
        )
    except Exception as exc:
        logger.exception(f"Failed to query health alarm history: {exc}")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Failed to query health alarm history",
        ) from exc


@router.get("/history/{history_id}")
async def get_health_alarm_history_detail(history_id: str):
    selected_repository = _require_repository()
    try:
        document = await selected_repository.get_history(history_id)
    except Exception as exc:
        logger.exception(f"Failed to query health alarm {history_id}: {exc}")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Failed to query health alarm history",
        ) from exc
    if document is None:
        raise HTTPException(status_code=404, detail="Health alarm history not found")
    return document


@router.get("/active")
async def get_active_health_alarms():
    selected_repository = _require_repository()
    try:
        data = await selected_repository.list_active()
        return {"total_items": len(data), "data": data}
    except Exception as exc:
        logger.exception(f"Failed to query active health alarms: {exc}")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Failed to query active health alarms",
        ) from exc


@router.get("/status")
async def get_health_alarm_service_status():
    if alarm_service is None:
        return {
            "started": False,
            "startup_error": startup_error,
            "alarm_output": {"started": False, "areas": {}},
        }
    result = await alarm_service.status()
    result["startup_error"] = None
    return result
