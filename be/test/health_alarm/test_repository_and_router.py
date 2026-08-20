from datetime import datetime, timedelta, timezone

import httpx
import pytest
from fastapi import FastAPI

import app.health_alarm.router as router_module
from app.health_alarm.repository import AlarmRepository
from app.health_alarm.schemas import BatchProcessResponse, EventProcessResult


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
        area="AREA_01",
        resource_type="camera",
        resource_id=10,
        status="ACTIVE",
    )

    assert query == {
        "started_at": {"$gte": start, "$lte": end},
        "areas": "AREA_01",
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
                    areas=["AREA_01"],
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
