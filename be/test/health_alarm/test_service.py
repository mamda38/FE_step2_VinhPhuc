from copy import deepcopy

import pytest

from app.health_alarm.config import CameraAreaMapping
from app.health_alarm.schemas import HealthEventBatch
from app.health_alarm.service import HealthAlarmService


class FakeRepository:
    def __init__(self):
        self.receipts = {}
        self.active = {}
        self.history = []

    async def ensure_indexes(self):
        return None

    async def count_active(self):
        return len(self.active)

    async def receipt_exists(self, event_id):
        return event_id in self.receipts

    async def save_receipt(
        self,
        event,
        outcome,
        *,
        areas=None,
        reason=None,
        missing_camera_ids=None,
    ):
        self.receipts[event.event_id] = {
            "outcome": outcome,
            "areas": areas or [],
            "reason": reason,
            "missing_camera_ids": missing_camera_ids or [],
        }

    async def create_or_update_active_episode(
        self, event, areas, missing_camera_ids=None
    ):
        episode = self.active.get(event.resource_key)
        if episode is None:
            episode = {
                "resource_key": event.resource_key,
                "areas": list(areas),
                "status": "ACTIVE",
                "disconnect_event_id": event.event_id,
                "source_timestamp": event.timestamp,
                "missing_camera_ids": list(missing_camera_ids or []),
            }
            self.active[event.resource_key] = episode
            self.history.append(episode)
        return deepcopy(episode)

    async def resolve_active_episode(self, event):
        episode = self.active.pop(event.resource_key, None)
        if episode is None:
            return None
        episode["status"] = "RESOLVED"
        episode["connect_event_id"] = event.event_id
        return deepcopy(episode)


class FakeOutputManager:
    def __init__(self):
        self.started = False
        self.triggers = []

    async def start(self):
        self.started = True

    async def stop(self):
        self.started = False

    async def trigger_areas(self, areas):
        self.triggers.append(list(areas))

    async def status(self):
        return {"started": self.started, "areas": {}}


def make_batch(*events):
    return HealthEventBatch.model_validate(
        {
            "event_id": "batch-1",
            "event_type": "health_alert_batch",
            "timestamp": 100.0,
            "time": "26/08/19_10:00:00.000",
            "events": list(events),
        }
    )


def camera_event(event_id, transition, timestamp=100.0, camera_id=10):
    connected = transition == "CONNECTED"
    return {
        "event_id": event_id,
        "type": f"CAMERA_{transition}",
        "resource_type": "camera",
        "resource_id": camera_id,
        "status": transition,
        "timestamp": timestamp,
        "time": "26/08/19_10:00:00.000",
        "message": f"Camera {camera_id} {transition.lower()}",
        "details": {"reason": "connected" if connected else "timeout"},
    }


def client_disconnect(event_id, last_camera_ids=None, camera_ids=None):
    return {
        "event_id": event_id,
        "type": "CLIENT_DISCONNECTED",
        "resource_type": "client",
        "resource_id": 3,
        "status": "DISCONNECTED",
        "timestamp": 100.0,
        "time": "26/08/19_10:00:00.000",
        "details": {
            "last_camera_ids": last_camera_ids or [],
            "camera_ids": camera_ids or [],
        },
    }


@pytest.fixture
def service_parts():
    repository = FakeRepository()
    output = FakeOutputManager()
    mapping = CameraAreaMapping(
        {
            "AREA_01": [10, 11],
            "AREA_02": [],
            "AREA_03": [12],
            "AREA_04": [],
        }
    )
    service = HealthAlarmService(repository, mapping, output)
    return service, repository, output


@pytest.mark.asyncio
async def test_camera_disconnect_duplicate_and_connect(service_parts):
    service, repository, output = service_parts
    await service.start()

    disconnected = camera_event("camera-down-1", "DISCONNECTED")
    first = await service.process_batch(make_batch(disconnected))
    duplicate = await service.process_batch(make_batch(disconnected))
    connected = await service.process_batch(
        make_batch(camera_event("camera-up-1", "CONNECTED", timestamp=150.0))
    )

    assert first.processed == 1
    assert duplicate.duplicate == 1
    assert connected.processed == 1
    assert output.triggers == [["AREA_01"]]
    assert repository.history[0]["status"] == "RESOLVED"
    assert "camera:10" not in repository.active


@pytest.mark.asyncio
async def test_client_uses_last_camera_ids_and_keeps_partial_mapping(service_parts):
    service, repository, output = service_parts
    await service.start()

    response = await service.process_batch(
        make_batch(
            client_disconnect(
                "client-down-1",
                last_camera_ids=[10, 12, 999],
                camera_ids=[11],
            )
        )
    )

    assert response.processed == 1
    assert response.results[0].areas == ["AREA_01", "AREA_03"]
    assert response.results[0].missing_camera_ids == [999]
    assert repository.active["client:3"]["areas"] == ["AREA_01", "AREA_03"]
    assert output.triggers == [["AREA_01", "AREA_03"]]


@pytest.mark.asyncio
async def test_empty_client_camera_list_is_logged_as_ignored(service_parts):
    service, repository, output = service_parts
    await service.start()

    response = await service.process_batch(
        make_batch(client_disconnect("client-down-empty"))
    )

    assert response.ignored == 1
    assert response.results[0].reason == "client_camera_ids_empty"
    assert output.triggers == []
    assert repository.receipts["client-down-empty"]["outcome"] == "ignored"


@pytest.mark.asyncio
async def test_disconnect_then_connect_in_same_batch_finishes_resolved(service_parts):
    service, repository, output = service_parts
    await service.start()

    response = await service.process_batch(
        make_batch(
            camera_event("camera-down-batch", "DISCONNECTED", timestamp=100.0),
            camera_event("camera-up-batch", "CONNECTED", timestamp=120.0),
        )
    )

    assert response.processed == 2
    assert repository.history[0]["status"] == "RESOLVED"
    assert output.triggers == [["AREA_01"]]
