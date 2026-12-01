from copy import deepcopy
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from fastapi import FastAPI

import app.health_alarm.router as router_module
from app.health_alarm.config import CameraAreaMapping
from app.health_alarm.repository import AlarmRepository
from app.health_alarm.schemas import BatchProcessResponse, EventProcessResult, HealthEvent


class FakeCollection:
    def __init__(self):
        self.indexes = []
        self.inserted = []

    async def create_indexes(self, indexes):
        self.indexes.extend(indexes)

    async def insert_one(self, document):
        self.inserted.append(document)


class RepositoryWithFakeCollections(AlarmRepository):
    def __init__(self):
        super().__init__(retention_days=90)
        self.fake_history = FakeCollection()
        self.fake_receipts = FakeCollection()

    @property
    def history(self):
        return self.fake_history

    @property
    def receipts(self):
        return self.fake_receipts


class ReceiptEvent:
    event_id = "event-1"
    type = type("EventType", (), {"value": "CAMERA_DISCONNECTED"})()
    resource_key = "camera:10"
    resource_type = "camera"
    resource_id = 10

    @staticmethod
    def model_dump(mode=None):
        return {"event_id": "event-1"}


@pytest.mark.asyncio
async def test_repository_creates_ttl_indexes_and_90_day_receipt():
    repository = RepositoryWithFakeCollections()
    await repository.ensure_indexes()
    await repository.save_receipt(ReceiptEvent(), "processed")

    history_index_names = {index.document["name"] for index in repository.fake_history.indexes}
    receipt_index_names = {index.document["name"] for index in repository.fake_receipts.indexes}
    assert "history_expire_at_ttl" in history_index_names
    assert "receipt_expire_at_ttl" in receipt_index_names

    receipt = repository.fake_receipts.inserted[0]
    assert timedelta(days=89, hours=23) < (
        receipt["expire_at"] - receipt["processed_at"]
    ) <= timedelta(days=90)


def test_history_query_contains_all_supported_filters():
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    end = datetime(2026, 1, 2, tzinfo=timezone.utc)

    query = AlarmRepository.build_history_query(
        start_time=start,
        end_time=end,
        area="DCC",
        resource_type="camera",
        resource_id=10,
        status="ACTIVE",
    )

    assert query == {
        "started_at": {"$gte": start, "$lte": end},
        "areas": "DCC",
        "resource_type": "camera",
        "resource_id": 10,
        "status": "ACTIVE",
    }


class FakeApiService:
    async def process_batch(self, batch):
        return BatchProcessResponse(
            batch_event_id=batch.event_id,
            processed=1,
            duplicate=0,
            ignored=0,
            results=[
                EventProcessResult(
                    event_id=batch.events[0].event_id,
                    outcome="processed",
                    resource_key=batch.events[0].resource_key,
                    areas=["DCC"],
                )
            ],
        )

    async def status(self):
        return {"started": True, "alarm_output": {"started": True, "areas": {}}}


class FakeApiRepository:
    async def list_history(self, **kwargs):
        return {"page": kwargs["page"], "limit": kwargs["limit"], "total_items": 0, "total_pages": 0, "data": []}

    async def get_history(self, history_id):
        return None

    async def list_active(self):
        return []


@pytest.mark.asyncio
async def test_router_exposes_batch_history_active_and_status(monkeypatch):
    monkeypatch.setattr(router_module, "alarm_service", FakeApiService())
    monkeypatch.setattr(router_module, "repository", FakeApiRepository())
    monkeypatch.setattr(router_module, "startup_error", None)

    app = FastAPI()
    app.include_router(router_module.router)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        batch_response = await client.post(
            "/health-events/batch",
            json={
                "event_id": "batch-1",
                "event_type": "health_alert_batch",
                "timestamp": 1.0,
                "time": "26/08/19_10:00:00.000",
                "events": [
                    {
                        "event_id": "event-1",
                        "type": "CAMERA_DISCONNECTED",
                        "resource_type": "camera",
                        "resource_id": 10,
                        "status": "DISCONNECTED",
                        "timestamp": 1.0,
                        "time": "26/08/19_10:00:00.000",
                    }
                ],
            },
        )
        history_response = await client.get("/health-events/history?status=ACTIVE")
        active_response = await client.get("/health-events/active")
        status_response = await client.get("/health-events/status")

    assert batch_response.status_code == 200
    assert batch_response.json()["processed"] == 1
    assert history_response.status_code == 200
    assert active_response.json() == {"total_items": 0, "data": []}
    assert status_response.json()["started"] is True


def test_legacy_active_camera_uses_current_area_and_actual_receipt_time():
    repository = AlarmRepository(camera_mapping=CameraAreaMapping({"DCC": [3]}))
    started = datetime(2026, 8, 18, 2, 26, 40, tzinfo=timezone.utc)
    received = datetime(2026, 10, 15, 8, 46, 24, tzinfo=timezone.utc)
    original = {
        "resource_type": "camera", "resource_id": 3, "status": "ACTIVE",
        "areas": ["AREA_01"], "started_at": started,
        "created_at": started, "updated_at": received,
    }
    result = repository._serialize_history(original)

    assert result["areas"] == ["DCC"]
    assert result["recorded_areas"] == ["AREA_01"]
    assert result["last_disconnect_received_at"] == "2026-10-15T08:46:24Z"
    assert result["started_at"] == "2026-08-18T02:26:40Z"
    assert original["areas"] == ["AREA_01"]
    assert original["started_at"] == started


@pytest.mark.parametrize("resource_type,status", [("client", "ACTIVE"), ("camera", "RESOLVED")])
def test_legacy_client_snapshot_and_resolved_history_are_preserved(resource_type, status):
    repository = AlarmRepository(camera_mapping=CameraAreaMapping({"DCC": [3]}))
    created = datetime(2026, 8, 18, tzinfo=timezone.utc)
    updated = datetime(2026, 10, 15, tzinfo=timezone.utc)
    record = {
        "resource_type": resource_type, "resource_id": 3, "status": status,
        "areas": ["AREA_01"], "created_at": created, "updated_at": updated,
    }
    result = repository._serialize_history(record)

    assert result["areas"] == ["AREA_01"]
    assert "recorded_areas" not in result
    if status == "RESOLVED":
        assert result["last_disconnect_received_at"] == "2026-08-18T00:00:00Z"


@pytest.mark.asyncio
@pytest.mark.parametrize("resource_type,expected_areas", [("camera", ["DCC"]), ("client", ["AREA_01"])])
async def test_repeat_disconnect_keeps_episode_start_and_tracks_latest_event(
    monkeypatch, resource_type, expected_areas
):
    import app.health_alarm.repository as repository_module

    started = datetime(2026, 8, 18, tzinfo=timezone.utc)
    received = datetime(2026, 10, 15, tzinfo=timezone.utc)
    record = {
        "_id": "episode-1", "resource_key": f"{resource_type}:3",
        "status": "ACTIVE", "areas": ["AREA_01"], "started_at": started,
        "source_timestamp": started.timestamp(), "disconnect_event_id": "first",
        "additional_disconnect_event_ids": [], "missing_camera_ids": [],
    }

    class Collection:
        async def find_one(self, *args, **kwargs):
            return deepcopy(record)

        async def update_one(self, query, update):
            record.update(update["$set"])
            record["additional_disconnect_event_ids"].append(update["$addToSet"]["additional_disconnect_event_ids"])

    collection = Collection()
    monkeypatch.setattr(repository_module, "get_collection", lambda _name: collection)
    monkeypatch.setattr(repository_module, "utc_now", lambda: received)
    event = HealthEvent(
        event_id="new-disconnect", type=f"{resource_type.upper()}_DISCONNECTED",
        resource_type=resource_type, resource_id=3, status="DISCONNECTED",
        timestamp=received.timestamp(), time="26/10/15_07:00:00.000",
        message="new event", details={"reason": "latest reason"},
    )
    result = await AlarmRepository().create_or_update_active_episode(event, ["DCC"])

    assert result["areas"] == expected_areas
    assert result["started_at"] == started
    assert result["disconnect_event_id"] == "first"
    assert result["source_timestamp"] == started.timestamp()
    assert result["last_disconnect_at"] == received
    assert result["last_disconnect_received_at"] == received
    assert result["last_disconnect_message"] == "new event"
    assert result["last_disconnect_details"] == {"reason": "latest reason"}


def test_explicit_disconnect_receipt_time_is_preserved_after_recovery():
    repository = AlarmRepository()
    received = datetime(2026, 10, 15, 8, 0, tzinfo=timezone.utc)
    resolved = datetime(2026, 10, 15, 9, 0, tzinfo=timezone.utc)
    result = repository._serialize_history({
        "status": "RESOLVED", "last_disconnect_received_at": received,
        "updated_at": resolved,
    })

    assert result["last_disconnect_received_at"] == "2026-10-15T08:00:00Z"
