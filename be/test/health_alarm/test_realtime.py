from copy import deepcopy
from datetime import datetime, timezone

import pytest
from bson import ObjectId

from app.health_alarm.config import CameraAreaMapping
from app.health_alarm.realtime import HealthAlarmRealtimeHub
from app.health_alarm.schemas import HealthEventBatch
from app.health_alarm.service import HealthAlarmService


class FakeWebSocket:
    def __init__(self, *, fail_send=False):
        self.accepted = False
        self.closed = False
        self.fail_send = fail_send
        self.messages = []

    async def accept(self):
        self.accepted = True

    async def send_json(self, payload):
        if self.fail_send:
            raise RuntimeError("socket unavailable")
        self.messages.append(payload)

    async def close(self):
        self.closed = True


@pytest.mark.asyncio
async def test_realtime_hub_broadcasts_serialized_payload_and_drops_failed_socket():
    hub = HealthAlarmRealtimeHub()
    healthy = FakeWebSocket()
    failed = FakeWebSocket(fail_send=True)
    await hub.connect(healthy)
    await hub.connect(failed)

    episode_id = ObjectId()
    await hub.publish(
        "ACTIVE",
        "camera-down-1",
        {
            "_id": episode_id,
            "status": "ACTIVE",
            "started_at": datetime(2026, 8, 19, tzinfo=timezone.utc),
        },
    )

    assert healthy.accepted is True
    assert healthy.messages == [
        {
            "type": "health_alarm",
            "action": "ACTIVE",
            "source_event_id": "camera-down-1",
            "episode": {
                "_id": str(episode_id),
                "status": "ACTIVE",
                "started_at": "2026-08-19T00:00:00Z",
            },
        }
    ]
    assert hub.connection_count == 1

    await hub.disconnect_all()
    assert healthy.closed is True
    assert hub.connection_count == 0


class FakeRepository:
    def __init__(self):
        self.receipts = set()
        self.active = {}

    async def ensure_indexes(self):
        return None

    async def count_active(self):
        return len(self.active)

    async def receipt_exists(self, event_id):
        return event_id in self.receipts

    async def save_receipt(self, event, _outcome, **_kwargs):
        self.receipts.add(event.event_id)

    async def create_or_update_active_episode(
        self, event, areas, missing_camera_ids=None
    ):
        episode = self.active.get(event.resource_key)
        if episode is None:
            episode = {
                "_id": f"episode-{event.resource_key}",
                "resource_key": event.resource_key,
                "resource_type": event.resource_type,
                "resource_id": event.resource_id,
                "areas": list(areas),
                "status": "ACTIVE",
                "disconnect_event_id": event.event_id,
                "additional_disconnect_event_ids": [],
                "started_at": datetime.fromtimestamp(
                    event.timestamp, tz=timezone.utc
                ),
            }
            self.active[event.resource_key] = episode
        elif event.event_id != episode["disconnect_event_id"]:
            episode["additional_disconnect_event_ids"].append(event.event_id)
        return deepcopy(episode)

    async def resolve_active_episode(self, event):
        episode = self.active.pop(event.resource_key, None)
        if episode is None:
            return None
        episode["status"] = "RESOLVED"
        episode["connect_event_id"] = event.event_id
        episode["resolved_at"] = datetime.fromtimestamp(
            event.timestamp, tz=timezone.utc
        )
        return deepcopy(episode)


class FakeOutputManager:
    def __init__(self):
        self.triggers = []

    async def start(self):
        return None

    async def stop(self):
        return None

    async def trigger_areas(self, areas):
        self.triggers.append(list(areas))

    async def status(self):
        return {"started": True, "areas": {}}


class FakePublisher:
    def __init__(self, *, fail=False):
        self.fail = fail
        self.events = []

    async def publish(self, action, source_event_id, episode):
        if self.fail:
            raise RuntimeError("publish failed")
        self.events.append((action, source_event_id, deepcopy(episode)))


def camera_event(event_id, transition, timestamp):
    return {
        "event_id": event_id,
        "type": f"CAMERA_{transition}",
        "resource_type": "camera",
        "resource_id": 10,
        "status": transition,
        "timestamp": timestamp,
        "time": "26/08/19_10:00:00.000",
        "message": f"Camera 10 {transition.lower()}",
        "details": {"reason": "timeout"},
    }


def batch(*events):
    return HealthEventBatch.model_validate(
        {
            "event_id": "batch-realtime",
            "event_type": "health_alert_batch",
            "timestamp": 100.0,
            "time": "26/08/19_10:00:00.000",
            "events": list(events),
        }
    )


def make_service(publisher):
    repository = FakeRepository()
    output = FakeOutputManager()
    mapping = CameraAreaMapping(
        {"AREA_01": [10], "AREA_02": [], "AREA_03": [], "AREA_04": []}
    )
    return (
        HealthAlarmService(
            repository,
            mapping,
            output,
            event_publisher=publisher,
        ),
        output,
    )


@pytest.mark.asyncio
async def test_service_publishes_active_then_resolved_and_skips_duplicate():
    publisher = FakePublisher()
    service, output = make_service(publisher)

    response = await service.process_batch(
        batch(
            camera_event("camera-down-1", "DISCONNECTED", 100.0),
            camera_event("camera-up-1", "CONNECTED", 120.0),
        )
    )
    duplicate = await service.process_batch(
        batch(camera_event("camera-down-1", "DISCONNECTED", 100.0))
    )

    assert response.processed == 2
    assert duplicate.duplicate == 1
    assert output.triggers == [["AREA_01"]]
    assert [(event[0], event[1]) for event in publisher.events] == [
        ("ACTIVE", "camera-down-1"),
        ("RESOLVED", "camera-up-1"),
    ]
    assert publisher.events[0][2]["status"] == "ACTIVE"
    assert publisher.events[1][2]["status"] == "RESOLVED"


@pytest.mark.asyncio
async def test_publisher_failure_does_not_fail_ingestion_or_output_trigger():
    service, output = make_service(FakePublisher(fail=True))

    response = await service.process_batch(
        batch(camera_event("camera-down-2", "DISCONNECTED", 100.0))
    )

    assert response.processed == 1
    assert output.triggers == [["AREA_01"]]


@pytest.mark.asyncio
async def test_ignored_event_is_not_published():
    publisher = FakePublisher()
    repository = FakeRepository()
    output = FakeOutputManager()
    mapping = CameraAreaMapping(
        {"AREA_01": [], "AREA_02": [], "AREA_03": [], "AREA_04": []}
    )
    service = HealthAlarmService(
        repository,
        mapping,
        output,
        event_publisher=publisher,
    )

    response = await service.process_batch(
        batch(camera_event("unmapped-camera", "DISCONNECTED", 100.0))
    )

    assert response.ignored == 1
    assert publisher.events == []
    assert output.triggers == []
