"""Учётка клиники MD входит на сайт в демо-режиме через MyDoc шлюза и не видит демо-функций."""

from asyncio import Runner

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.integrations.mydoc.client import InvalidCredentialsError
from app.integrations.mydoc.fake import FakeMyDocClient
from app.integrations.mydoc.models import (
    Access,
    BranchAccess,
    ClinicAccess,
    ContextOverview,
    RoleAccess,
)
from app.web.api import install_web
from tests.web_support import ORIGIN

PHONE, PASSWORD = "+77009990000", "md-clinic-pass"


class ClinicMyDoc(FakeMyDocClient):
    """MyDoc шлюза с одной учёткой пациента клиники md."""

    async def authenticate(self, role, phone, password):
        if (role, phone, password) != ("patient", PHONE, PASSWORD):
            raise InvalidCredentialsError
        return "md-patient-1"

    async def access(self, user_id):
        branch = BranchAccess("md-2", "md", "Первый филиал", "ул. Тестовая, 1", ("booking",))
        clinic = ClinicAccess("md", "MD", (branch,))
        return Access(user_id, (RoleAccess("patient", (clinic,)),))


@pytest.mark.parametrize(
    ("demo", "login"),
    [
        (True, PHONE),
        (True, PHONE[1:]),
        (False, PHONE[1:]),
        (False, "  +7 (700) 999-00-00 "),
        (False, "8 700 999 00 00"),
        (False, PHONE[2:]),
    ],
)
def test_clinic_account_signs_in_beside_demo_profiles(demo, login):
    app = FastAPI()
    app.state.mydoc = ClinicMyDoc()
    install_web(app, demo)
    with Runner() as runner:
        http = AsyncClient(transport=ASGITransport(app=app), base_url=ORIGIN)
        try:

            def call(method, path, headers=None, **kwargs):
                return runner.run(http.request(method, "/api/v1" + path, headers=headers, **kwargs))

            csrf = call("GET", "/web/session").json()["csrf"]
            head = {"Origin": ORIGIN, "X-CSRF-Token": csrf, "Idempotency-Key": "k1"}
            wrong = {"login": login, "role": "patient", "password": "nope"}
            assert call("POST", "/web/session", head, json=wrong).status_code == 401

            body = {"login": login, "role": "patient", "password": PASSWORD}
            malformed = {**body, "login": "abc" + PHONE}
            assert call("POST", "/web/session", head, json=malformed).status_code == 401
            session = call("POST", "/web/session", head, json=body)
            assert session.status_code == 200, session.text
            data = session.json()
            assert data["demo"] is False and data["now"] is None
            assert [(o["clinic"], o["features"]) for o in data["options"]] == [("md", [])]

            head = {
                "Origin": ORIGIN,
                "X-CSRF-Token": data["csrf"],
                "X-Web-Context": data["context"],
                "Idempotency-Key": "k2",
            }
            features = call("GET", "/web/capabilities", head).json()["features"]
            assert set(features.values()) == {"unavailable"}
            # Демо-функции и демо-управление закрыты для настоящей учётки.
            lab = {"branch_id": "md-2", "service_id": "arai-lab", "day": "2026-12-22"}
            assert call("POST", "/patient/lab-options", head, json=lab).status_code == 403
            assert call("POST", "/web/demo/reset", head, json={}).status_code == 403
        finally:
            runner.run(http.aclose())


class CountingMyDoc(ClinicMyDoc):
    """Считает проверки прав в MyDoc: каждая — отдельные запросы к МИС под её лимитом."""

    def __init__(self):
        super().__init__()
        self.access_calls = 0

    async def access(self, user_id):
        self.access_calls += 1
        return await super().access(user_id)

    async def context_overview(self, context):
        return ContextOverview(context, [], [])


def test_overview_checks_rights_once_per_request():
    app = FastAPI()
    mydoc = app.state.mydoc = CountingMyDoc()
    install_web(app, False)
    with Runner() as runner:
        http = AsyncClient(transport=ASGITransport(app=app), base_url=ORIGIN)
        try:

            def call(method, path, headers=None, **kwargs):
                return runner.run(http.request(method, "/api/v1" + path, headers=headers, **kwargs))

            csrf = call("GET", "/web/session").json()["csrf"]
            head = {"Origin": ORIGIN, "X-CSRF-Token": csrf, "Idempotency-Key": "k1"}
            body = {"login": PHONE, "role": "patient", "password": PASSWORD}
            data = call("POST", "/web/session", head, json=body).json()

            mydoc.access_calls = 0
            overview = call("GET", "/web/overview", {"X-Web-Context": data["context"]})
            assert overview.status_code == 200, overview.text
            assert overview.json()["context"]["branch_id"] == "md-2"
            # Права сверяются с МИС на каждый запрос, но один раз, а не повторно в обработчике.
            assert mydoc.access_calls == 1
        finally:
            runner.run(http.aclose())
