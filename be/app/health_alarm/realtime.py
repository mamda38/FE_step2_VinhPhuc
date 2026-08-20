from __future__ import annotations

from typing import Any

from fastapi import WebSocket

from app.health_alarm.repository import serialize_mongo
from shared.logging import get_logger


logger = get_logger("health_alarm_realtime")


class HealthAlarmRealtimeHub:
    """Best-effort WebSocket broadcaster for health alarm state changes."""

    def __init__(self) -> None:
        self._connections: set[WebSocket] = set()

    @property
    def connection_count(self) -> int:
        return len(self._connections)

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        self._connections.add(websocket)
        logger.info(
            f"Health alarm WebSocket connected; total={self.connection_count}"
        )

    def disconnect(self, websocket: WebSocket) -> None:
        self._connections.discard(websocket)
        logger.info(
            f"Health alarm WebSocket disconnected; total={self.connection_count}"
        )

    async def publish(
        self,
        action: str,
        source_event_id: str,
        episode: dict[str, Any],
    ) -> None:
        if not self._connections:
            return

        payload = {
            "type": "health_alarm",
            "action": action,
            "source_event_id": source_event_id,
            "episode": serialize_mongo(episode),
        }
        disconnected: list[WebSocket] = []
        for websocket in list(self._connections):
            try:
                await websocket.send_json(payload)
            except Exception as exc:
                logger.warning(f"Health alarm WebSocket send failed: {exc}")
                disconnected.append(websocket)

        for websocket in disconnected:
            self._connections.discard(websocket)

    async def disconnect_all(self) -> None:
        connections = list(self._connections)
        self._connections.clear()
        for websocket in connections:
            try:
                await websocket.close()
            except Exception as exc:
                logger.warning(f"Health alarm WebSocket close failed: {exc}")


health_alarm_realtime_hub = HealthAlarmRealtimeHub()
