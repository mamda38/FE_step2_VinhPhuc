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
async def test_http_transport_sends_all_on_and_all_off_get_requests():
    requests = []

    def handler(request):
        requests.append((request.method, str(request.url)))
        return httpx.Response(200, request=request)

    mock_transport = httpx.MockTransport(handler)

    def client_factory(**kwargs):
        return httpx.AsyncClient(transport=mock_transport, **kwargs)

    transport = HttpRelayTransport(client_factory=client_factory)
    await transport.write(http_config(), True)
    await transport.write(http_config(), False)

    assert requests == [
        ("GET", "http://192.168.1.72/AllOn"),
        ("GET", "http://192.168.1.72/AllOff"),
    ]


@pytest.mark.asyncio
async def test_http_transport_rejects_unsuccessful_response():
    def handler(request):
        return httpx.Response(503, request=request)

    mock_transport = httpx.MockTransport(handler)

    def client_factory(**kwargs):
        return httpx.AsyncClient(transport=mock_transport, **kwargs)

    with pytest.raises(httpx.HTTPStatusError):
        await HttpRelayTransport(client_factory=client_factory).write(
            http_config(), True
        )
