from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from bson import ObjectId
from pymongo import ASCENDING, DESCENDING, IndexModel

from app.core.database import get_collection
from app.health_alarm.config import CameraAreaMapping
from app.health_alarm.schemas import HealthEvent


HISTORY_COLLECTION = "health_alarm_history"
RECEIPTS_COLLECTION = "health_event_receipts"


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def timestamp_to_utc(value: float) -> datetime:
    return datetime.fromtimestamp(value, tz=timezone.utc)


def serialize_mongo(value: Any) -> Any:
    if isinstance(value, ObjectId):
        return str(value)
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    if isinstance(value, dict):
        return {key: serialize_mongo(item) for key, item in value.items()}
    if isinstance(value, list):
        return [serialize_mongo(item) for item in value]
    return value


class AlarmRepository:
    def __init__(
        self, retention_days: int = 90,
        camera_mapping: CameraAreaMapping | None = None,
    ) -> None:
        self.retention = timedelta(days=retention_days)
        self.camera_mapping = camera_mapping

    @property
    def history(self):
        return get_collection(HISTORY_COLLECTION)

    @property
    def receipts(self):
        return get_collection(RECEIPTS_COLLECTION)

    def _serialize_history(self, document: dict[str, Any]) -> dict[str, Any]:
        result = serialize_mongo(document)
        # Receipt time is distinct from the source's disconnect timestamp.
        result["last_disconnect_received_at"] = serialize_mongo(
            document.get("last_disconnect_received_at")
            or (document.get("updated_at") if document.get("status") == "ACTIVE" else None)
            or document.get("created_at")
        )
        if (
            self.camera_mapping is not None
            and document.get("status") == "ACTIVE"
            and document.get("resource_type") == "camera"
            and any(area not in self.camera_mapping.area_to_camera_ids for area in document.get("areas", []))
        ):
            current_area = self.camera_mapping.area_for_camera(document["resource_id"])
            if current_area is not None:
                result["recorded_areas"] = list(document.get("areas", []))
                result["areas"] = [current_area]
        return result

    async def ensure_indexes(self) -> None:
        await self.history.create_indexes(
            [
                IndexModel(
                    [("disconnect_event_id", ASCENDING)],
                    unique=True,
                    name="uq_disconnect_event_id",
                ),
                IndexModel(
                    [("resource_key", ASCENDING), ("status", ASCENDING)],
                    name="resource_status",
                ),
                IndexModel([("started_at", DESCENDING)], name="started_at_desc"),
                IndexModel([("updated_at", DESCENDING)], name="updated_at_desc"),
                IndexModel(
                    [("areas", ASCENDING), ("started_at", DESCENDING)],
                    name="area_started_at",
                ),
                IndexModel(
                    [
                        ("resource_type", ASCENDING),
                        ("resource_id", ASCENDING),
                        ("started_at", DESCENDING),
                    ],
                    name="resource_started_at",
                ),
                IndexModel(
                    [("expire_at", ASCENDING)],
                    expireAfterSeconds=0,
                    name="history_expire_at_ttl",
                ),
            ]
        )
        await self.receipts.create_indexes(
            [
                IndexModel(
                    [("event_id", ASCENDING)],
                    unique=True,
                    name="uq_health_event_id",
                ),
                IndexModel(
                    [("expire_at", ASCENDING)],
                    expireAfterSeconds=0,
                    name="receipt_expire_at_ttl",
                ),
            ]
        )

    async def receipt_exists(self, event_id: str) -> bool:
        document = await self.receipts.find_one({"event_id": event_id}, {"_id": 1})
        return document is not None

    async def save_receipt(
        self,
        event: HealthEvent,
        outcome: str,
        *,
        areas: list[str] | None = None,
        reason: str | None = None,
        missing_camera_ids: list[int] | None = None,
    ) -> None:
        processed_at = utc_now()
        await self.receipts.insert_one(
            {
                "event_id": event.event_id,
                "event_type": event.type.value,
                "resource_key": event.resource_key,
                "resource_type": event.resource_type,
                "resource_id": event.resource_id,
                "outcome": outcome,
                "areas": areas or [],
                "reason": reason,
                "missing_camera_ids": missing_camera_ids or [],
                "raw_event": event.model_dump(mode="json"),
                "processed_at": processed_at,
                "expire_at": processed_at + self.retention,
            }
        )

    async def create_or_update_active_episode(
        self,
        event: HealthEvent,
        areas: list[str],
        missing_camera_ids: list[int] | None = None,
    ) -> dict[str, Any]:
        now = utc_now()
        active = await self.history.find_one(
            {"resource_key": event.resource_key, "status": "ACTIVE"},
            sort=[("started_at", DESCENDING)],
        )
        if active is not None:
            known_event_ids = {
                active.get("disconnect_event_id"),
                *active.get("additional_disconnect_event_ids", []),
            }
            if event.event_id in known_event_ids:
                return active
            await self.history.update_one(
                {"_id": active["_id"]},
                {
                    "$set": {
                        "updated_at": now,
                        "last_disconnect_event_id": event.event_id,
                        "last_disconnect_details": event.details,
                        "last_disconnect_at": timestamp_to_utc(event.timestamp),
                        "last_disconnect_received_at": now,
                        "last_disconnect_message": event.message,
                        **({"areas": areas} if event.resource_type == "camera" else {}),
                    },
                    "$addToSet": {
                        "additional_disconnect_event_ids": event.event_id,
                        "missing_camera_ids": {"$each": missing_camera_ids or []},
                    },
                },
            )
            return await self.history.find_one({"_id": active["_id"]})

        started_at = timestamp_to_utc(event.timestamp)
        document = {
            "resource_key": event.resource_key,
            "resource_type": event.resource_type,
            "resource_id": event.resource_id,
            "areas": areas,
            "status": "ACTIVE",
            "disconnect_event_id": event.event_id,
            "additional_disconnect_event_ids": [],
            "connect_event_id": None,
            "source_timestamp": event.timestamp,
            "last_disconnect_at": started_at,
            "last_disconnect_received_at": now,
            "last_disconnect_message": event.message,
            "last_disconnect_details": event.details,
            "source_time": event.time,
            "started_at": started_at,
            "resolved_at": None,
            "duration_seconds": None,
            "message": event.message,
            "disconnect_details": event.details,
            "connect_details": None,
            "missing_camera_ids": missing_camera_ids or [],
            "created_at": now,
            "updated_at": now,
            "expire_at": None,
        }
        result = await self.history.insert_one(document)
        document["_id"] = result.inserted_id
        return document

    async def resolve_active_episode(self, event: HealthEvent) -> dict[str, Any] | None:
        active = await self.history.find_one(
            {"resource_key": event.resource_key, "status": "ACTIVE"},
            sort=[("started_at", DESCENDING)],
        )
        if active is None:
            return None

        resolved_at = timestamp_to_utc(event.timestamp)
        duration_seconds = max(
            0.0,
            event.timestamp - float(active.get("source_timestamp", event.timestamp)),
        )
        now = utc_now()
        await self.history.update_one(
            {"_id": active["_id"]},
            {
                "$set": {
                    "status": "RESOLVED",
                    "connect_event_id": event.event_id,
                    "resolved_at": resolved_at,
                    "duration_seconds": duration_seconds,
                    "connect_details": event.details,
                    "updated_at": now,
                    "expire_at": resolved_at + self.retention,
                }
            },
        )
        return await self.history.find_one({"_id": active["_id"]})

    @staticmethod
    def build_history_query(
        *,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
        area: str | None = None,
        resource_type: str | None = None,
        resource_id: int | None = None,
        status: str | None = None,
    ) -> dict[str, Any]:
        query: dict[str, Any] = {}
        if start_time is not None or end_time is not None:
            query["started_at"] = {}
            if start_time is not None:
                query["started_at"]["$gte"] = start_time
            if end_time is not None:
                query["started_at"]["$lte"] = end_time
        if area:
            query["areas"] = area
        if resource_type:
            query["resource_type"] = resource_type
        if resource_id is not None:
            query["resource_id"] = resource_id
        if status:
            query["status"] = status
        return query

    async def list_history(
        self,
        *,
        page: int,
        limit: int,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
        area: str | None = None,
        resource_type: str | None = None,
        resource_id: int | None = None,
        status: str | None = None,
    ) -> dict[str, Any]:
        query = self.build_history_query(
            start_time=start_time,
            end_time=end_time,
            area=area,
            resource_type=resource_type,
            resource_id=resource_id,
            status=status,
        )
        if area and self.camera_mapping is not None:
            # Legacy active cameras use the current mapping in both UI and filters.
            query.pop("areas", None)
            query["$or"] = [
                {"areas": area},
                {
                    "resource_type": "camera",
                    "status": "ACTIVE",
                    "resource_id": {"$in": self.camera_mapping.area_to_camera_ids.get(area, [])},
                    "areas": {"$nin": list(self.camera_mapping.area_to_camera_ids)},
                },
            ]
        total_items = await self.history.count_documents(query)
        cursor = (
            self.history.find(query)
            .sort([("updated_at", DESCENDING), ("started_at", DESCENDING)])
            .skip((page - 1) * limit)
            .limit(limit)
        )
        documents = await cursor.to_list(length=limit)
        return {
            "page": page,
            "limit": limit,
            "total_items": total_items,
            "total_pages": (total_items + limit - 1) // limit,
            "data": [self._serialize_history(document) for document in documents],
        }

    async def get_history(self, history_id: str) -> dict[str, Any] | None:
        if not ObjectId.is_valid(history_id):
            return None
        document = await self.history.find_one({"_id": ObjectId(history_id)})
        return self._serialize_history(document) if document else None

    async def list_active(self) -> list[dict[str, Any]]:
        cursor = self.history.find({"status": "ACTIVE"}).sort(
            "started_at", DESCENDING
        )
        documents = await cursor.to_list(length=None)
        return [self._serialize_history(document) for document in documents]

    async def count_active(self) -> int:
        return await self.history.count_documents({"status": "ACTIVE"})
