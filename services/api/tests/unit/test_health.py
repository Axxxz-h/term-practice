import asyncio

from httpx import ASGITransport, AsyncClient

from app.core.settings import Settings
from app.main import create_app


def test_health_returns_ok_without_exposing_configuration() -> None:
    async def request_health():
        async with AsyncClient(transport=ASGITransport(app=create_app(Settings())), base_url="http://test") as client:
            return await client.get("/health")

    response = asyncio.run(request_health())

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert "secret" not in response.text.lower()
