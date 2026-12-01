from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Any, Protocol

from app.health_alarm.config import AlarmOutputConfig
from app.health_alarm.http_transport import HttpRelayTransport
from shared.logging import get_logger


logger = get_logger("health_alarm")


def _utc_iso_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


class AlarmOutputTransport(Protocol):
    async def write(self, config: AlarmOutputConfig, enabled: bool) -> None: ...


class AreaAlarmWorker:
    def __init__(
        self,
        area: str,
        config: AlarmOutputConfig,
        *,
        duration_seconds: float,
        on_retry_initial_seconds: float,
        on_retry_max_seconds: float,
        off_retry_seconds: float,
        transport: AlarmOutputTransport,
    ) -> None:
        self.area = area
        self.config = config
        self.duration_seconds = duration_seconds
        self.on_retry_initial_seconds = on_retry_initial_seconds
        self.on_retry_max_seconds = on_retry_max_seconds
        self.off_retry_seconds = off_retry_seconds
        self.transport = transport

        self._lock = asyncio.Lock()
        self._wakeup = asyncio.Event()
        self._task: asyncio.Task[None] | None = None
        self._running = False
        self._alarm_until: float | None = None
        self._output_state = "DISABLED" if not config.enabled else "UNKNOWN"
        self._trigger_count = 0
        self._last_trigger_at: str | None = None
        self._last_command_at: str | None = None
        self._last_error: str | None = None

    async def start(self) -> None:
        if self._running:
            return
        self._running = True
        if not self.config.enabled:
            logger.info(f"Alarm output for {self.area} is disabled")
            return

        await self._write_output(False)
        self._task = asyncio.create_task(
            self._run(), name=f"health-alarm-output-{self.area}"
        )

    async def stop(self) -> None:
        self._running = False
        self._wakeup.set()
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

        if self.config.enabled:
            await self._write_output(False)
        async with self._lock:
            self._alarm_until = None

    async def trigger(self) -> bool:
        async with self._lock:
            self._trigger_count += 1
            self._last_trigger_at = _utc_iso_now()
            if not self.config.enabled:
                self._last_error = "Alarm output is not configured/enabled"
                logger.warning(
                    f"Health alarm received for {self.area}, but output is disabled"
                )
                return False
            self._alarm_until = (
                asyncio.get_running_loop().time() + self.duration_seconds
            )
        self._wakeup.set()
        return True

    async def status(self) -> dict[str, Any]:
        async with self._lock:
            remaining = None
            if self._alarm_until is not None:
                remaining = max(
                    0.0,
                    self._alarm_until - asyncio.get_running_loop().time(),
                )
            return {
                "area": self.area,
                "enabled": self.config.enabled,
                "protocol": "http",
                "operation": "http_post",
                "proxy_mode": self.config.proxy_mode,
                "target": self.config.base_url,
                "output_state": self._output_state,
                "alarm_remaining_seconds": remaining,
                "trigger_count": self._trigger_count,
                "last_trigger_at": self._last_trigger_at,
                "last_command_at": self._last_command_at,
                "last_error": self._last_error,
            }

    async def _run(self) -> None:
        while self._running:
            await self._wakeup.wait()
            self._wakeup.clear()
            on_retry_seconds = self.on_retry_initial_seconds

            while self._running:
                async with self._lock:
                    deadline = self._alarm_until
                    output_state = self._output_state
                if deadline is None:
                    break

                now = asyncio.get_running_loop().time()
                if now < deadline:
                    if output_state != "ON":
                        if await self._write_output(True):
                            on_retry_seconds = self.on_retry_initial_seconds
                            continue
                        await self._wait_or_wakeup(
                            min(on_retry_seconds, max(0.0, deadline - now))
                        )
                        on_retry_seconds = min(
                            self.on_retry_max_seconds, on_retry_seconds * 2
                        )
                        continue

                    await self._wait_or_wakeup(deadline - now)
                    continue

                if await self._write_output(False):
                    async with self._lock:
                        current_deadline = self._alarm_until
                        current_time = asyncio.get_running_loop().time()
                        if current_deadline is not None and current_deadline <= current_time:
                            self._alarm_until = None
                    continue

                await self._wait_or_wakeup(self.off_retry_seconds)

    async def _wait_or_wakeup(self, timeout: float) -> None:
        if timeout <= 0:
            await asyncio.sleep(0)
            return
        self._wakeup.clear()
        try:
            await asyncio.wait_for(self._wakeup.wait(), timeout=timeout)
        except asyncio.TimeoutError:
            pass
        finally:
            self._wakeup.clear()

    async def _write_output(self, enabled: bool) -> bool:
        try:
            await self.transport.write(self.config, enabled)
            async with self._lock:
                self._output_state = "ON" if enabled else "OFF"
                self._last_command_at = _utc_iso_now()
                self._last_error = None
            logger.info(
                f"Alarm output for {self.area} set to "
                f"{'ON' if enabled else 'OFF'}"
            )
            return True
        except Exception as exc:
            async with self._lock:
                self._output_state = "UNKNOWN"
                self._last_command_at = _utc_iso_now()
                self._last_error = str(exc)
            logger.error(
                f"Failed to set alarm output for {self.area} to "
                f"{'ON' if enabled else 'OFF'}: {exc}"
            )
            return False


class HttpAlarmOutputManager:
    def __init__(
        self,
        outputs: dict[str, AlarmOutputConfig],
        *,
        duration_seconds: float,
        on_retry_initial_seconds: float,
        on_retry_max_seconds: float,
        off_retry_seconds: float,
        transport: AlarmOutputTransport | None = None,
    ) -> None:
        selected_transport = transport or HttpRelayTransport()
        self.workers = {
            area: AreaAlarmWorker(
                area,
                output,
                duration_seconds=duration_seconds,
                on_retry_initial_seconds=on_retry_initial_seconds,
                on_retry_max_seconds=on_retry_max_seconds,
                off_retry_seconds=off_retry_seconds,
                transport=selected_transport,
            )
            for area, output in outputs.items()
        }
        self._started = False

    async def start(self) -> None:
        if self._started:
            return
        await asyncio.gather(*(worker.start() for worker in self.workers.values()))
        self._started = True

    async def stop(self) -> None:
        if not self._started:
            return
        await asyncio.gather(*(worker.stop() for worker in self.workers.values()))
        self._started = False

    async def trigger_areas(self, areas: list[str]) -> None:
        for area in sorted(set(areas)):
            worker = self.workers.get(area)
            if worker is None:
                logger.error(f"No alarm output worker configured for {area}")
                continue
            await worker.trigger()

    async def status(self) -> dict[str, Any]:
        return {
            "started": self._started,
            "areas": {
                area: await worker.status()
                for area, worker in self.workers.items()
            },
        }
