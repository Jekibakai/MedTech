from asyncio import Runner
from contextlib import contextmanager
from uuid import uuid4

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.web.api import install_web

ORIGIN = "https://testserver"


class Browser:
    def __init__(self, http, workspace, runner):
        self.run = runner.run
        self.http = http
        self.workspace = workspace
        self.as_user("aliya")

    @property
    def client(self):
        return self.workspace.client

    def as_user(self, user, role=None):
        self.http.cookies.clear()
        csrf = self.run(self.http.get("/api/v1/web/session")).json()["csrf"]
        self.headers = {"Origin": ORIGIN, "X-CSRF-Token": csrf}
        role = role or (
            {"dana": "doctor"}.get(
                user, user if user in {"manager", "registrar", "helper"} else "patient"
            )
        )
        result = self.post(
            "/web/session", json={"login": user, "role": role, "password": f"{user}-demo"}
        )
        assert result.status_code == 200, result.text
        self.headers.update(
            {"X-CSRF-Token": result.json()["csrf"], "X-Web-Context": result.json()["context"]}
        )
        return self

    def request(self, method, path, headers=None, **kwargs):
        return self.run(
            self.http.request(
                method,
                "/api/v1" + path,
                headers={**self.headers, "Idempotency-Key": uuid4().hex, **(headers or {})},
                **kwargs,
            )
        )

    def get(self, path, **kwargs):
        return self.request("GET", path, **kwargs)

    def post(self, path, **kwargs):
        return self.request("POST", path, **kwargs)

    def put(self, path, **kwargs):
        return self.request("PUT", path, **kwargs)

    def patch(self, path, **kwargs):
        return self.request("PATCH", path, **kwargs)


@contextmanager
def browser():
    app = FastAPI()
    workspace = install_web(app, True)
    with Runner() as runner:
        http = AsyncClient(transport=ASGITransport(app=app), base_url=ORIGIN)
        try:
            yield Browser(http, workspace, runner)
        finally:
            runner.run(http.aclose())
