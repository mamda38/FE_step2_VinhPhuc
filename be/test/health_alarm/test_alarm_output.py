import asyncio

import pytest

from app.health_alarm.config import AlarmOutputConfig
from app.health_alarm.alarm_output import (
    AreaAlarmWorker,
)


class FakeTransport:
    def __init__(self):
        self.writes = []

    async def write(self, config, enabled):
        self.writes.append(enabled)


class FailingTransport:
    async def write(self, config, enabled):
        raise ConnectionError("device unavailable")


def enabled_config():
    return AlarmOutputConfig(
        enabled=True,
        base_url="http://127.0.0.1",
        on_path="/AllOn",
        off_path="/AllOff",
        timeout_seconds=1,
    )


@pytest.mark.asyncio
async def test_worker_turns_on_and_off_and_resets_deadline():
    transport = FakeTransport()
    worker = AreaAlarmWorker(
        "AREA_01",
        enabled_config(),
        duration_seconds=0.08,
        on_retry_initial_seconds=0.01,
        on_retry_max_seconds=0.02,
        off_retry_seconds=0.01,
        transport=transport,
    )

    await worker.start()
    await worker.trigger()
    await asyncio.sleep(0.05)
    await worker.trigger()
    await asyncio.sleep(0.05)

    assert transport.writes[:2] == [False, True]
    assert transport.writes.count(False) == 1

    await asyncio.sleep(0.06)
    assert transport.writes[-1] is False

    await worker.stop()
    assert transport.writes[-1] is False


@pytest.mark.asyncio
async def test_disabled_worker_does_not_write_output():
    transport = FakeTransport()
    worker = AreaAlarmWorker(
        "AREA_01",
        AlarmOutputConfig(enabled=False),
        duration_seconds=0.01,
        on_retry_initial_seconds=0.01,
        on_retry_max_seconds=0.02,
        off_retry_seconds=0.01,
        transport=transport,
    )

    await worker.start()
    triggered = await worker.trigger()
    await worker.stop()

    assert triggered is False
    assert transport.writes == []


@pytest.mark.asyncio
async def test_http_connection_error_stays_inside_worker():
    worker = AreaAlarmWorker(
        "AREA_01",
        enabled_config(),
        duration_seconds=0.03,
        on_retry_initial_seconds=0.01,
        on_retry_max_seconds=0.01,
        off_retry_seconds=0.01,
        transport=FailingTransport(),
    )

    await worker.start()
    assert await worker.trigger() is True
    await asyncio.sleep(0.02)

    worker_status = await worker.status()
    assert worker_status["output_state"] == "UNKNOWN"
    assert worker_status["last_error"] == "device unavailable"

    await worker.stop()
