from copy import deepcopy

import pytest

from app.health_alarm.config import (
    DEFAULT_CAMERA_MAPPING_PATH,
    load_camera_area_mapping,
)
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
            "areas": list(areas or []),
            "reason": reason,
            "missing_camera_ids": list(missing_camera_ids or []),
        }

    async def create_or_update_active_episode(
        self,
        event,
        areas,
        missing_camera_ids=None,
    ):
        episode = self.active.get(event.resource_key)
        if episode is None:
            episode = {
                "_id": f"episode-{len(self.history) + 1}",
                "resource_key": event.resource_key,
                "resource_type": event.resource_type,
                "resource_id": event.resource_id,
                "areas": list(areas),
                "status": "ACTIVE",
                "disconnect_event_id": event.event_id,
                "started_at": event.timestamp,
                "message": event.message,
                "disconnect_details": deepcopy(event.details),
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
        episode["resolved_at"] = event.timestamp
        episode["connect_details"] = deepcopy(event.details)
        return deepcopy(episode)


class FakeHttpAlarmOutput:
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


class FakePublisher:
    def __init__(self):
        self.events = []

    async def publish(self, action, source_event_id, episode):
        self.events.append(
            {
                "action": action,
                "source_event_id": source_event_id,
                "episode": deepcopy(episode),
            }
        )


def make_batch(*events, batch_id="health_alert_batch_1787020000123"):
    return HealthEventBatch.model_validate(
        {
            "event_id": batch_id,
            "event_type": "health_alert_batch",
            "timestamp": 1787020000.123,
            "time": "26/08/18_10:06:40.123",
            "events": list(events),
        }
    )


def camera_disconnected(event_id="camera_12_disconnected_1787020000123"):
    return {
        "event_id": event_id,
        "type": "CAMERA_DISCONNECTED",
        "resource_type": "camera",
        "resource_id": 12,
        "status": "DISCONNECTED",
        "timestamp": 1787020000.123,
        "time": "26/08/18_10:06:40.123",
        "threshold_seconds": 30.0,
        "detected_at": 1787020000.123,
        "disconnected_since": 1787019970.123,
        "disconnected_time": "26/08/18_10:06:10.123",
        "disconnected_seconds": 30.0,
        "message": "Camera 12 disconnected",
        "details": {
            "cameraId": 12,
            "area_name": "AREA_01",
            "source_owner": 2,
            "running_on_client": 3,
            "last_seen_at": 1787019970.123,
            "reason": "timeout",
        },
    }


def camera_connected(event_id="camera_12_connected_1787020150456"):
    return {
        "event_id": event_id,
        "type": "CAMERA_CONNECTED",
        "resource_type": "camera",
        "resource_id": 12,
        "status": "CONNECTED",
        "timestamp": 1787020150.456,
        "time": "26/08/18_10:09:10.456",
        "threshold_seconds": 30.0,
        "connected_at": 1787020150.456,
        "recovered_after_seconds": 180.333,
        "message": "Camera 12 connected",
        "details": {
            "cameraId": 12,
            "area_name": "AREA_01",
            "source_owner": 2,
            "running_on_client": 3,
            "last_seen_at": 1787020150.0,
            "reason": "connected",
        },
    }


def client_disconnected(
    event_id="client_3_disconnected_1787020000123",
    *,
    camera_ids=None,
    last_camera_ids=None,
):
    return {
        "event_id": event_id,
        "type": "CLIENT_DISCONNECTED",
        "resource_type": "client",
        "resource_id": 3,
        "status": "DISCONNECTED",
        "timestamp": 1787020000.123,
        "time": "26/08/18_10:06:40.123",
        "threshold_seconds": 30.0,
        "detected_at": 1787020000.123,
        "disconnected_since": 1787019970.123,
        "disconnected_time": "26/08/18_10:06:10.123",
        "disconnected_seconds": 30.0,
        "message": "Client 3 disconnected",
        "details": {
            "client_id": 3,
            "last_seen_at": 1787019970.123,
            "camera_ids": [10, 11, 12] if camera_ids is None else camera_ids,
            "last_camera_ids": (
                [10, 11, 12]
                if last_camera_ids is None
                else last_camera_ids
            ),
            "reason": "heartbeat_timeout",
        },
    }


def client_connected(event_id="client_3_connected_1787020150456"):
    return {
        "event_id": event_id,
        "type": "CLIENT_CONNECTED",
        "resource_type": "client",
        "resource_id": 3,
        "status": "CONNECTED",
        "timestamp": 1787020150.456,
        "time": "26/08/18_10:09:10.456",
        "threshold_seconds": 30.0,
        "connected_at": 1787020150.456,
        "recovered_after_seconds": 180.333,
        "message": "Client 3 connected",
        "details": {
            "client_id": 3,
            "last_seen_at": 1787020150.0,
            "camera_ids": [10, 11, 12],
            "last_camera_ids": [10, 11, 12],
            "reason": "connected",
        },
    }


@pytest.fixture
def guide_service():
    repository = FakeRepository()
    output = FakeHttpAlarmOutput()
    publisher = FakePublisher()
    mapping = load_camera_area_mapping(DEFAULT_CAMERA_MAPPING_PATH)
    service = HealthAlarmService(
        repository,
        mapping,
        output,
        event_publisher=publisher,
    )
    return service, repository, output, publisher


def test_all_four_guide_event_payloads_are_accepted_with_extra_fields():
    parsed = make_batch(
        camera_disconnected(),
        camera_connected(),
        client_disconnected(),
        client_connected(),
    )

    assert [event.type.value for event in parsed.events] == [
        "CAMERA_DISCONNECTED",
        "CAMERA_CONNECTED",
        "CLIENT_DISCONNECTED",
        "CLIENT_CONNECTED",
    ]
    assert parsed.events[0].detected_at == 1787020000.123
    assert parsed.events[1].connected_at == 1787020150.456
    assert parsed.events[2].details["last_camera_ids"] == [10, 11, 12]
    assert parsed.events[3].recovered_after_seconds == 180.333


@pytest.mark.asyncio
async def test_camera_disconnect_then_connect_lifecycle(guide_service):
    service, repository, output, publisher = guide_service

    down = await service.process_batch(make_batch(camera_disconnected()))
    up = await service.process_batch(make_batch(camera_connected()))

    assert down.processed == 1
    assert down.results[0].areas == ["AREA_01"]
    assert up.processed == 1
    assert up.results[0].areas == ["AREA_01"]
    assert output.triggers == [["AREA_01"]]
    assert repository.history[0]["status"] == "RESOLVED"
    assert "camera:12" not in repository.active
    assert [event["action"] for event in publisher.events] == [
        "ACTIVE",
        "RESOLVED",
    ]


@pytest.mark.asyncio
async def test_client_disconnect_then_connect_lifecycle(guide_service):
    service, repository, output, publisher = guide_service

    down = await service.process_batch(make_batch(client_disconnected()))
    up = await service.process_batch(make_batch(client_connected()))

    assert down.processed == 1
    assert down.results[0].areas == ["AREA_01"]
    assert up.processed == 1
    assert up.results[0].areas == ["AREA_01"]
    assert output.triggers == [["AREA_01"]]
    assert repository.history[0]["status"] == "RESOLVED"
    assert "client:3" not in repository.active
    assert [event["action"] for event in publisher.events] == [
        "ACTIVE",
        "RESOLVED",
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "down_event, up_event, resource_key",
    [
        (camera_disconnected(), camera_connected(), "camera:12"),
        (client_disconnected(), client_connected(), "client:3"),
    ],
)
async def test_disconnect_then_connect_in_same_batch_keeps_order(
    guide_service,
    down_event,
    up_event,
    resource_key,
):
    service, repository, output, publisher = guide_service

    response = await service.process_batch(make_batch(down_event, up_event))

    assert response.processed == 2
    assert [result.resource_key for result in response.results] == [
        resource_key,
        resource_key,
    ]
    assert resource_key not in repository.active
    assert output.triggers == [["AREA_01"]]
    assert [event["action"] for event in publisher.events] == [
        "ACTIVE",
        "RESOLVED",
    ]


@pytest.mark.asyncio
async def test_duplicate_disconnect_does_not_trigger_output_twice(guide_service):
    service, repository, output, publisher = guide_service
    event = camera_disconnected("camera_12_duplicate_test")

    first = await service.process_batch(make_batch(event, batch_id="batch-first"))
    retry = await service.process_batch(make_batch(event, batch_id="batch-retry"))

    assert first.processed == 1
    assert retry.duplicate == 1
    assert output.triggers == [["AREA_01"]]
    assert len(repository.history) == 1
    assert len(publisher.events) == 1


@pytest.mark.asyncio
async def test_client_falls_back_to_camera_ids_when_last_list_is_empty(
    guide_service,
):
    service, repository, output, publisher = guide_service
    event = client_disconnected(
        "client_3_fallback_camera_ids",
        camera_ids=[10, 11, 12],
        last_camera_ids=[],
    )

    response = await service.process_batch(make_batch(event))

    assert response.processed == 1
    assert response.results[0].areas == ["AREA_01"]
    assert output.triggers == [["AREA_01"]]
    assert publisher.events[0]["action"] == "ACTIVE"


@pytest.mark.asyncio
async def test_client_with_both_camera_lists_empty_is_ignored(guide_service):
    service, repository, output, publisher = guide_service
    event = client_disconnected(
        "client_3_empty_camera_lists",
        camera_ids=[],
        last_camera_ids=[],
    )

    response = await service.process_batch(make_batch(event))

    assert response.ignored == 1
    assert response.results[0].reason == "client_camera_ids_empty"
    assert output.triggers == []
    assert publisher.events == []


@pytest.mark.asyncio
async def test_unmapped_camera_disconnect_is_ignored(guide_service):
    service, repository, output, publisher = guide_service
    event = camera_disconnected("camera_999_unmapped")
    event["resource_id"] = 999
    event["details"]["cameraId"] = 999

    response = await service.process_batch(make_batch(event))

    assert response.ignored == 1
    assert response.results[0].reason == "camera_not_found_in_mapping"
    assert response.results[0].missing_camera_ids == [999]
    assert output.triggers == []
    assert publisher.events == []


@pytest.mark.asyncio
async def test_client_partial_mapping_alarms_valid_area_and_reports_missing_camera(
    guide_service,
):
    service, repository, output, publisher = guide_service
    event = client_disconnected(
        "client_3_partial_mapping",
        camera_ids=[10, 999],
        last_camera_ids=[10, 999],
    )

    response = await service.process_batch(make_batch(event))

    assert response.processed == 1
    assert response.results[0].areas == ["AREA_01"]
    assert response.results[0].missing_camera_ids == [999]
    assert output.triggers == [["AREA_01"]]
    assert repository.history[0]["missing_camera_ids"] == [999]
    assert publisher.events[0]["action"] == "ACTIVE"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "event, expected_resource_key",
    [
        (camera_connected("camera_connected_without_down"), "camera:12"),
        (client_connected("client_connected_without_down"), "client:3"),
    ],
)
async def test_connected_without_active_disconnect_is_ignored(
    guide_service,
    event,
    expected_resource_key,
):
    service, repository, output, publisher = guide_service

    response = await service.process_batch(make_batch(event))

    assert response.ignored == 1
    assert response.results[0].resource_key == expected_resource_key
    assert response.results[0].reason == "active_alarm_not_found"
    assert output.triggers == []
    assert publisher.events == []
