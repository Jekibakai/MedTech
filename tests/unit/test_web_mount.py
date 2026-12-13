"""Веб-кабинет и мобильный API делят префикс /api/v1 и не перехватывают маршруты друг друга."""

from fastapi.testclient import TestClient

from app.main import app


def test_web_and_mobile_share_prefix() -> None:
    with TestClient(app, base_url="https://testserver/api/v1/") as api:
        # Веб-слой отвечает на свои пути: без сессии выдаёт одноразовый CSRF для входа.
        session = api.get("web/session")
        assert session.status_code == 200
        assert session.json()["csrf"]
        # Мобильный маршрут с неверным методом остаётся 405, веб-слой его не забирает.
        assert api.put("auth/patient/login", json={}).status_code == 405
        # Неизвестный путь — обычный 404 шлюза, а не отказ веб-слоя по Origin или сессии.
        assert api.post("no-such-route", json={}).status_code == 404
