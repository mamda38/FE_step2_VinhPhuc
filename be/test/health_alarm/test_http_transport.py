import asyncio
import base64

import httpx
import pytest

from app.health_alarm.config import AlarmOutputConfig
from app.health_alarm.http_transport import HttpRelayTransport


def http_config():
    return AlarmOutputConfig(
        enabled=True,
        base_url="http://192.168.1.72/",
        on_path="/AllOn",
        off_path="/AllOff",
        timeout_seconds=2,
    )


@pytest.mark.asyncio
async def test_http_transport_sends_all_on_and_all_off_post_requests():
    requests = []

    def handler(request):
        requests.append((request.method, str(request.url), request.content))
        status = 200 if request.method == "POST" else 404
        return httpx.Response(status, request=request)

    mock_transport = httpx.MockTransport(handler)

    def client_factory(**kwargs):
        return httpx.AsyncClient(transport=mock_transport, **kwargs)

    transport = HttpRelayTransport(client_factory=client_factory)
    await transport.write(http_config(), True)
    await transport.write(http_config(), False)

    assert requests == [
        ("POST", "http://192.168.1.72/AllOn", b""),
        ("POST", "http://192.168.1.72/AllOff", b""),
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize("status_code", [404, 407, 503])
@pytest.mark.parametrize("enabled", [True, False])
async def test_http_transport_rejects_unsuccessful_response(status_code, enabled):
    def handler(request):
        return httpx.Response(status_code, request=request)

    mock_transport = httpx.MockTransport(handler)

    def client_factory(**kwargs):
        return httpx.AsyncClient(transport=mock_transport, **kwargs)

    with pytest.raises(httpx.HTTPStatusError):
        await HttpRelayTransport(client_factory=client_factory).write(
            http_config(), enabled
        )


@pytest.mark.asyncio
@pytest.mark.parametrize("mode,trust_env", [("environment", True), ("direct", False)])
async def test_proxy_policy_is_passed_to_client(mode, trust_env, monkeypatch):
    monkeypatch.setenv("HTTP_PROXY", "http://unreachable.invalid:8080")
    monkeypatch.setenv("HTTPS_PROXY", "http://unreachable.invalid:8080")
    monkeypatch.setenv("ALL_PROXY", "http://unreachable.invalid:8080")
    captured = {}
    mock_transport = httpx.MockTransport(lambda request: httpx.Response(200, request=request))

    def factory(**kwargs):
        captured.update(kwargs)
        return httpx.AsyncClient(transport=mock_transport, **kwargs)

    config = http_config().model_copy(update={"proxy_mode": mode})
    await HttpRelayTransport(client_factory=factory).write(config, False)
    assert captured["trust_env"] is trust_env
    assert "proxy" not in captured


@pytest.mark.asyncio
async def test_explicit_proxy_forwards_post_and_proxy_auth_without_touching_device(monkeypatch):
    requests = []

    async def handler(reader, writer):
        try:
            requests.append(await reader.readuntil(b"\r\n\r\n"))
            writer.write(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: close\r\n\r\nok")
            await writer.drain()
        finally:
            writer.close()
            await writer.wait_closed()

    server = await asyncio.start_server(handler, "127.0.0.1", 0)
    try:
        port = server.sockets[0].getsockname()[1]
        monkeypatch.setenv("HEALTH_ALARM_PROXY_URL", f"http://127.0.0.1:{port}")
        monkeypatch.setenv("TEST_PROXY_USER", "TESTDOMAIN\\testuser")
        monkeypatch.setenv("TEST_PROXY_PASSWORD", "test-password")
        monkeypatch.setenv("HTTP_PROXY", "http://unreachable.invalid:1")
        monkeypatch.setenv("NO_PROXY", "*")
        config = AlarmOutputConfig(
            enabled=True, base_url="http://relay.invalid:80",
            on_path="/AllOn", off_path="/AllOff", timeout_seconds=2,
            proxy_mode="explicit", proxy_username_env="TEST_PROXY_USER",
            proxy_password_env="TEST_PROXY_PASSWORD",
        )
        transport = HttpRelayTransport()
        await transport.write(config, True)
        await transport.write(config, False)
    finally:
        server.close()
        await server.wait_closed()

    assert len(requests) == 2
    assert requests[0].startswith(b"POST http://relay.invalid/AllOn HTTP/1.1\r\n")
    assert requests[1].startswith(b"POST http://relay.invalid/AllOff HTTP/1.1\r\n")
    expected_auth = base64.b64encode(b"TESTDOMAIN\\testuser:test-password")
    for request in requests:
        assert b"proxy-authorization: basic " + expected_auth.lower() in request.lower()
        assert b"\r\nauthorization:" not in request.lower()


@pytest.mark.parametrize("value", [
    "", "not a url", "socks5://proxy:8080",
    "http://user:secret@proxy:8080", "http://proxy:8080/path",
])
def test_explicit_proxy_errors_do_not_expose_credentials(monkeypatch, value):
    monkeypatch.setenv("HEALTH_ALARM_PROXY_URL", value)
    config = http_config().model_copy(update={"proxy_mode": "explicit"})
    with pytest.raises(ValueError) as error:
        HttpRelayTransport._proxy_options(config)
    assert "secret" not in str(error.value)
    assert "user:" not in str(error.value)


def test_explicit_proxy_requires_credentials_when_configured(monkeypatch):
    monkeypatch.setenv("HEALTH_ALARM_PROXY_URL", "http://proxy.invalid:8080")
    monkeypatch.setenv("TEST_PROXY_USER", "test-user")
    monkeypatch.delenv("TEST_PROXY_PASSWORD", raising=False)
    config = http_config().model_copy(update={
        "proxy_mode": "explicit", "proxy_username_env": "TEST_PROXY_USER",
        "proxy_password_env": "TEST_PROXY_PASSWORD",
    })
    with pytest.raises(ValueError, match="credentials are missing"):
        HttpRelayTransport._proxy_options(config)
