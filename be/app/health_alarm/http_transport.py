from __future__ import annotations

import os
from collections.abc import Callable
from typing import Any

import httpx

from app.health_alarm.config import AlarmOutputConfig


class HttpRelayTransport:
    """Send deterministic HTTP POST commands to a relay controller."""

    def __init__(
        self,
        client_factory: Callable[..., Any] | None = None,
    ) -> None:
        self._client_factory = client_factory or httpx.AsyncClient

    @staticmethod
    def _proxy_options(config: AlarmOutputConfig) -> dict[str, Any]:
        if config.proxy_mode == "environment":
            return {"trust_env": True}
        if config.proxy_mode == "direct":
            return {"trust_env": False}

        address = os.getenv(config.proxy_url_env, "").strip()
        if not address:
            raise ValueError(f"Proxy URL environment variable is missing: {config.proxy_url_env}")
        try:
            proxy_url = httpx.URL(address)
            if (
                proxy_url.scheme not in ("http", "https")
                or not proxy_url.host
                or proxy_url.userinfo
                or proxy_url.path not in ("", "/")
                or proxy_url.query
                or proxy_url.fragment
            ):
                raise ValueError
        except (httpx.InvalidURL, ValueError):
            # Do not include a potentially credential-bearing value in errors/logs.
            raise ValueError(
                f"Invalid HTTP proxy URL in {config.proxy_url_env}; configure credentials separately"
            ) from None

        auth = None
        if config.proxy_username_env and config.proxy_password_env:
            username = os.getenv(config.proxy_username_env)
            password = os.getenv(config.proxy_password_env)
            if not username or not password:
                raise ValueError(
                    "Proxy credentials are missing; set environment variables "
                    f"{config.proxy_username_env} and {config.proxy_password_env}"
                )
            auth = (username, password)
        return {"trust_env": False, "proxy": httpx.Proxy(proxy_url, auth=auth)}

    async def write(self, config: AlarmOutputConfig, enabled: bool) -> None:
        if not config.base_url or not config.on_path or not config.off_path:
            raise ValueError("HTTP base_url, on_path and off_path are required")

        path = config.on_path if enabled else config.off_path
        url = f"{config.base_url.rstrip('/')}{path}"
        async with self._client_factory(
            timeout=config.timeout_seconds,
            follow_redirects=True,
            **self._proxy_options(config),
        ) as client:
            response = await client.post(url)
            response.raise_for_status()
