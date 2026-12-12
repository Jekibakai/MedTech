import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.core.config import Settings
from app.main import install_cors


@pytest.mark.parametrize(
    "origin",
    [
        "*",
        "http://web.test",
        "https://user@web.test",
        "https://web.test/path",
        "https://web.test?query",
    ],
)
def test_invalid_panel_origin(origin):
    with pytest.raises(ValidationError):
        Settings(panel_origin=origin)


@pytest.mark.parametrize("origin", ["", "https://web.test:8443"])
def test_only_configured_panel_can_preflight(origin):
    server = FastAPI()
    install_cors(server, Settings(panel_origin=origin))
    with TestClient(server) as client:
        for site in ["https://web.test:8443", "https://other.test"]:
            response = client.options(
                "/api/v1/context",
                headers={
                    "Origin": site,
                    "Access-Control-Request-Method": "GET",
                    "Access-Control-Request-Headers": "Authorization,X-Role,X-Clinic-Id",
                },
            )
            assert response.headers.get("access-control-allow-origin") == (
                site if site == origin else None
            )
