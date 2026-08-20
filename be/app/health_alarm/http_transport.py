from __future__ import annotations

from collections.abc import Callable
from typing import Any

import httpx

from app.health_alarm.config import AlarmOutputConfig


class HttpRelayTransport:
    """Send deterministic HTTP GET commands to a relay controller."""

    def __init__(
        self,
        client_factory: Callable[..., Any] | None = None,
    ) -> None:
        self._client_factory = client_factory or httpx.AsyncClient

    async def write(self, config: AlarmOutputConfig, enabled: bool) -> None:
        if not config.base_url or not config.on_path or not config.off_path:
            raise ValueError("HTTP base_url, on_path and off_path are required")

        path = config.on_path if enabled else config.off_path
        url = f"{config.base_url.rstrip('/')}{path}"
        async with self._client_factory(
            timeout=config.timeout_seconds,
            follow_redirects=True,
        ) as client:
            response = await client.get(url)
            response.raise_for_status()
