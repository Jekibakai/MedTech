"""Веб-кабинет за прокси (Vercel → Railway): Origin браузера — домен панели, а не шлюза."""

from asyncio import Runner

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.web.api import install_web

PANEL = "https://panel.test"


def login_status(panel_origin: str, origin: str) -> int:
    app = FastAPI()
    install_web(app, True, panel_origin=panel_origin)

    async def scenario() -> int:
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="https://gateway.test") as http:
            csrf = (await http.get("/api/v1/web/session")).json()["csrf"]
            response = await http.post(
                "/api/v1/web/session",
                headers={"Origin": origin, "X-CSRF-Token": csrf},
                json={"login": "aliya", "role": "patient", "password": "aliya-demo"},
            )
            return response.status_code

    with Runner() as runner:
        return runner.run(scenario())


@pytest.mark.parametrize(
    ("panel_origin", "origin", "status"),
    [
        (PANEL, PANEL, 200),  # панель за прокси
        (PANEL, "https://gateway.test", 200),  # сам шлюз остаётся своим
        (PANEL, "https://evil.test", 403),
        ("", PANEL, 403),  # без настройки чужой Origin не пускаем
    ],
)
def test_configured_panel_origin_may_change_state(panel_origin, origin, status):
    assert login_status(panel_origin, origin) == status
