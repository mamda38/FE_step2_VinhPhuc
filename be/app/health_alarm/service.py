from __future__ import annotations

import asyncio
from typing import Any, Protocol

from pymongo.errors import DuplicateKeyError

from app.health_alarm.config import CameraAreaMapping
from app.health_alarm.repository import AlarmRepository, serialize_mongo
from app.health_alarm.schemas import (
    BatchProcessResponse,
    EventProcessResult,
    HealthEvent,
    HealthEventBatch,
)
from shared.logging import get_logger


logger = get_logger("health_alarm")


class AlarmOutputController(Protocol):
    async def start(self) -> None: ...

    async def stop(self) -> None: ...

    async def trigger_areas(self, areas: list[str]) -> None: ...

    async def status(self) -> dict[str, Any]: ...


class AlarmEventPublisher(Protocol):
    async def publish(
        self,
        action: str,
        source_event_id: str,
        episode: dict[str, Any],
    ) -> None: ...


class HealthAlarmService:
    def __init__(
        self,
        repository: AlarmRepository,
        camera_mapping: CameraAreaMapping,
        output_manager: AlarmOutputController,
        event_publisher: AlarmEventPublisher | None = None,
    ) -> None:
        self.repository = repository
        self.camera_mapping = camera_mapping
        self.output_manager = output_manager
        self.event_publisher = event_publisher
        self._ingest_lock = asyncio.Lock()
        self._started = False
        self._restored_active_count = 0

    async def start(self) -> None:
        if self._started:
            return
        await self.repository.ensure_indexes()
        self._restored_active_count = await self.repository.count_active()
        await self.output_manager.start()
        self._started = True
        logger.info(
            "Health alarm service started; "
            f"restored {self._restored_active_count} active alarm(s)"
        )

    async def stop(self) -> None:
        if not self._started:
            return
        await self.output_manager.stop()
        self._started = False
        logger.info("Health alarm service stopped")

    async def process_batch(self, batch: HealthEventBatch) -> BatchProcessResponse:
        results: list[EventProcessResult] = []
        async with self._ingest_lock:
            for event in batch.events:
                results.append(await self._process_event(event))

        return BatchProcessResponse(
            batch_event_id=batch.event_id,
            processed=sum(result.outcome == "processed" for result in results),
            duplicate=sum(result.outcome == "duplicate" for result in results),
            ignored=sum(result.outcome == "ignored" for result in results),
            results=results,
        )

    async def _process_event(self, event: HealthEvent) -> EventProcessResult:
        if await self.repository.receipt_exists(event.event_id):
            return EventProcessResult(
                event_id=event.event_id,
                outcome="duplicate",
                resource_key=event.resource_key,
                reason="event_id_already_processed",
            )

        if event.type.is_disconnect:
            return await self._process_disconnect(event)
        return await self._process_connect(event)

    async def _process_disconnect(self, event: HealthEvent) -> EventProcessResult:
        areas: list[str]
        missing_camera_ids: list[int]
        reason: str | None = None

        if event.resource_type == "camera":
            area = self.camera_mapping.area_for_camera(event.resource_id)
            if area is None:
                areas = []
                missing_camera_ids = [event.resource_id]
                reason = "camera_not_found_in_mapping"
            else:
                areas = [area]
                missing_camera_ids = []
        else:
            camera_ids = self._client_camera_ids(event)
            if not camera_ids:
                areas = []
                missing_camera_ids = []
                reason = "client_camera_ids_empty"
            else:
                areas, missing_camera_ids = self.camera_mapping.areas_for_cameras(
                    camera_ids
                )
                if not areas:
                    reason = "no_client_camera_has_area_mapping"

        for camera_id in missing_camera_ids:
            logger.error(
                f"Camera {camera_id} is missing from camera-area mapping "
                f"for event {event.event_id}"
            )

        if not areas:
            logger.error(
                f"Ignoring health event {event.event_id}: {reason or 'area_not_found'}"
            )
            await self.repository.save_receipt(
                event,
                "ignored",
                reason=reason,
                missing_camera_ids=missing_camera_ids,
            )
            return EventProcessResult(
                event_id=event.event_id,
                outcome="ignored",
                resource_key=event.resource_key,
                reason=reason,
                missing_camera_ids=missing_camera_ids,
            )

        episode = await self.repository.create_or_update_active_episode(
            event,
            areas,
            missing_camera_ids=missing_camera_ids,
        )
        try:
            await self.repository.save_receipt(
                event,
                "processed",
                areas=areas,
                missing_camera_ids=missing_camera_ids,
            )
        except DuplicateKeyError:
            return EventProcessResult(
                event_id=event.event_id,
                outcome="duplicate",
                resource_key=event.resource_key,
                reason="event_id_already_processed",
            )

        await self.output_manager.trigger_areas(areas)
        await self._publish_event("ACTIVE", event.event_id, episode)
        return EventProcessResult(
            event_id=event.event_id,
            outcome="processed",
            resource_key=event.resource_key,
            areas=areas,
            missing_camera_ids=missing_camera_ids,
        )

    async def _process_connect(self, event: HealthEvent) -> EventProcessResult:
        episode = await self.repository.resolve_active_episode(event)
        if episode is None:
            reason = "active_alarm_not_found"
            logger.warning(
                f"No active alarm found for connected event {event.event_id}"
            )
            await self.repository.save_receipt(event, "ignored", reason=reason)
            return EventProcessResult(
                event_id=event.event_id,
                outcome="ignored",
                resource_key=event.resource_key,
                reason=reason,
            )

        areas = list(episode.get("areas", []))
        try:
            await self.repository.save_receipt(event, "processed", areas=areas)
        except DuplicateKeyError:
            return EventProcessResult(
                event_id=event.event_id,
                outcome="duplicate",
                resource_key=event.resource_key,
                reason="event_id_already_processed",
            )
        await self._publish_event("RESOLVED", event.event_id, episode)
        return EventProcessResult(
            event_id=event.event_id,
            outcome="processed",
            resource_key=event.resource_key,
            areas=areas,
        )

    async def _publish_event(
        self,
        action: str,
        source_event_id: str,
        episode: dict[str, Any],
    ) -> None:
        if self.event_publisher is None:
            return
        try:
            await self.event_publisher.publish(action, source_event_id, episode)
        except Exception as exc:
            logger.warning(
                f"Failed to publish health alarm event {source_event_id}: {exc}"
            )

    @staticmethod
    def _client_camera_ids(event: HealthEvent) -> list[int]:
        last_camera_ids = event.details.get("last_camera_ids")
        camera_ids = event.details.get("camera_ids")
        selected = last_camera_ids if isinstance(last_camera_ids, list) and last_camera_ids else camera_ids
        if not isinstance(selected, list):
            return []

        normalized: list[int] = []
        seen: set[int] = set()
        for value in selected:
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                logger.error(
                    f"Invalid client camera ID {value!r} in event {event.event_id}"
                )
                continue
            if value not in seen:
                seen.add(value)
                normalized.append(value)
        return normalized

    async def status(self) -> dict[str, Any]:
        output_status = await self.output_manager.status()
        return {
            "started": self._started,
            "restored_active_count": self._restored_active_count,
            "mapped_camera_count": len(self.camera_mapping.camera_to_area),
            "alarm_output": serialize_mongo(output_status),
        }
