import asyncio

import httpx
import pytest

from risklens.api import Settings, create_app


@pytest.mark.parametrize("development", [False, True])
def test_health_and_docs(development: bool) -> None:
    asyncio.run(check_routes(development))


async def check_routes(development: bool) -> None:
    app = create_app(Settings(development=development))
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/api/health")
        assert response.status_code == 200
        assert response.json() == {"status": "ok"}
        expected = 200 if development else 404
        assert (await client.get("/docs")).status_code == expected
        assert (await client.get("/openapi.json")).status_code == expected


def test_openapi_branding() -> None:
    info = create_app(Settings(development=True)).openapi()["info"]
    assert info["title"] == "Mortgage Portfolio Signals"
    assert "Mortgage Credit Risk Analytics Platform" in info["description"]
