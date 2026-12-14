"""The cookie and Bearer clients must exercise the same clinical and clinic operations."""

from uuid import uuid4

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.api.errors import install_handlers
from app.api.routes import auth, context, patient
from app.integrations.mydoc.fake import FakeMyDocClient
from app.services.auth import Sessions
from app.web.api import install_web

ORIGIN = "https://testserver"
BASE = ORIGIN + "/api/v1/"


def client():
    app = FastAPI()
    app.state.mydoc = FakeMyDocClient.with_visits()
    app.state.sessions = Sessions()
    install_handlers(app)
    for router in (auth.router, context.router, patient.router):
        app.include_router(router, prefix="/api/v1")
    app.state.web = install_web(app, True)
    return AsyncClient(transport=ASGITransport(app=app), base_url=BASE)


async def sign_in(http):
    csrf = (await http.get("web/session")).json()["csrf"]
    result = await http.post(
        "web/session",
        headers={"Origin": ORIGIN, "X-CSRF-Token": csrf},
        json={"role": "patient", "login": "aliya", "password": "aliya-demo"},
    )
    s = result.json()
    return {
        "Origin": ORIGIN,
        "X-Web-Context": s["context"],
        "X-CSRF-Token": s["csrf"],
        "X-Role": "patient",
        "X-Clinic-Id": "arai",
        "X-Branch-Id": "arai-center",
    }


@pytest.mark.asyncio
async def test_one_booking_on_both_clients():
    async with client() as http:
        web = await sign_in(http)
        session = await http.post(
            "auth/patient/login", json={"phone": "+77000000001", "password": "aliya-demo"}
        )
        token = session.json()["tokens"]["access_token"]
        phone = {
            "Authorization": "Bearer " + token,
            "X-Role": "patient",
            "X-Clinic-Id": "arai",
            "X-Branch-Id": "arai-center",
        }
        query = {
            "branch_id": "arai-center",
            "day": "2026-12-22",
            "service_id": "arai-lab",
            "visit_id": "demo-control-23",
        }
        result = await http.post(
            "patient/lab-options", headers={**phone, "Idempotency-Key": uuid4().hex}, json=query
        )
        option = result.json()["options"][0]
        payload = query | dict(
            slot_id=option["slot_id"], expected_version=3, price=4500, start=option["start"]
        )
        key = uuid4().hex
        for headers in (web, phone):
            booking = await http.post(
                "patient/lab-options/confirm",
                headers={**headers, "Idempotency-Key": key},
                json=payload,
            )
            assert booking.status_code == 200, booking.text
            visits = await http.get("patient/visits", headers=headers)
            assert visits.status_code == 200, visits.text
            assert sum(v["slot"]["id"] == option["slot_id"] for v in visits.json()) == 1
        assert (await http.get("clinic/demand", headers=phone)).status_code == 403
        assert (
            await http.get("patient/offers", headers={**phone, "X-Patient-Id": "amina"})
        ).status_code == 403
        assert (
            await http.get("patient/offers", headers={**phone, "X-Role": "doctor"})
        ).status_code == 403
        await http.post("auth/logout", headers=phone)
        assert (await http.get("patient/offers", headers=phone)).status_code == 401


@pytest.mark.asyncio
async def test_browser_requires_context_origin_and_csrf():
    async with client() as http:
        web = await sign_in(http)
        assert (await http.get("context", headers=web)).status_code == 200
        assert (await http.get("context")).status_code == 403
        assert (await http.get("context", headers={**web, "X-Role": "doctor"})).status_code == 403
        for invalid in ({"Origin": "https://other.invalid"}, {"X-CSRF-Token": "wrong"}):
            res = await http.post(
                "patient/visits/demo-control-23/cancel",
                headers={**web, **invalid, "Idempotency-Key": uuid4().hex},
            )
            assert res.status_code == 403
        assert (await http.delete("web/session", headers=web)).status_code == 200
        assert (await http.get("context", headers=web)).status_code == 401


@pytest.mark.asyncio
async def test_native_staff_is_not_a_patient():
    async with client() as http:
        result = await http.post(
            "web/staff-session",
            json={"role": "manager", "login": "manager", "password": "manager-demo"},
        )
        headers = {
            "Authorization": "Bearer " + result.json()["access_token"],
            "X-Role": "manager",
            "X-Branch-Id": "arai-center",
            "X-Clinic-Id": "arai",
        }
        assert (await http.get("clinic/lab-rules", headers=headers)).status_code == 200
        board = (await http.get("clinic/radar", headers=headers)).json()
        assert {v["color"] for v in board["visits"]} == {"red", "yellow", "green"}
        branch = {**headers, "X-Branch-Id": "arai-north"}
        assert (await http.get("clinic/radar", headers=branch)).status_code == 403
        key = {**headers, "Idempotency-Key": uuid4().hex}
        request = {"visit_ids": [board["visits"][0]["id"]]}
        sent = await http.post("clinic/radar/confirm", headers=key, json=request)
        assert sent.json() == {"queued": 1, "skipped": 0}
        assert (await http.get("web/operations/" + key["Idempotency-Key"], headers=headers)).json()[
            "result"
        ] == sent.json()
        assert (await http.get("context", headers=headers)).status_code == 401
        assert (
            await http.get("web/session", headers={**headers, "X-Role": "registrar"})
        ).status_code == 403
        await http.delete("web/staff-session", headers=headers)
        assert (await http.get("web/session", headers=headers)).status_code == 401


@pytest.mark.asyncio
async def test_browser_exchange_is_bound_to_origin_and_one_time():
    async with client() as http:
        nonce = (await http.get("web/session")).json()["csrf"]
        login = await http.post(
            "auth/doctor/login", json={"phone": "+77000000002", "password": "dana-demo"}
        )
        headers = {
            "Authorization": "Bearer " + login.json()["tokens"]["access_token"],
            "X-Role": "doctor",
            "X-Clinic-Id": "arai",
            "X-Branch-Id": "arai-center",
            "X-CSRF-Token": nonce,
        }
        assert (await http.post("web/attach", headers=headers)).status_code == 403
        headers["Origin"] = ORIGIN
        result = await http.post("web/attach", headers=headers)
        assert result.status_code == 200
        assert result.json()["role"] == "doctor"
        assert (await http.post("web/attach", headers=headers)).status_code == 401
        web = {"X-Web-Context": result.json()["context"]}
        assert (await http.get("context", headers=web)).status_code == 200


@pytest.mark.asyncio
async def test_clients_advertise_only_installed_bundles(tmp_path, monkeypatch):
    monkeypatch.setattr("app.web.api.DIST", tmp_path)
    async with client() as http:
        data = (await http.get("web/session")).json()
        assert data["support"] == {"clinic_api": 1, "care_web": False, "staff_demo": True}
        (tmp_path / "care").mkdir()
        (tmp_path / "care/index.html").write_text("care test")
        headers = await sign_in(http)
        data = (await http.get("web/session", headers=headers)).json()
        assert data["support"]["care_web"] is True
        assert (await http.get(ORIGIN + "/care/")).text == "care test"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("user", "phone"),
    [
        ("aliya", "+77000000001"),
        ("nurlan", "+77000000071"),
        ("dina", "+77000000072"),
        ("arman", "+77000000073"),
        ("madina", "+77000000074"),
    ],
)
async def test_demo_patient_picker_opens_same_profile_on_both_clients(user, phone):
    async with client() as http:
        password = f"{user}-demo"
        login = await http.post("auth/patient/login", json={"phone": phone, "password": password})
        assert login.status_code == 200
        headers = {
            "Authorization": "Bearer " + login.json()["tokens"]["access_token"],
            "X-Role": "patient",
            "X-Clinic-Id": "arai",
            "X-Branch-Id": "arai-center",
        }
        mobile = await http.get("web/session", headers=headers)
        assert mobile.status_code == 200
        nonce = (await http.get("web/session")).json()["csrf"]
        browser = await http.post(
            "web/session",
            headers={"Origin": ORIGIN, "X-CSRF-Token": nonce},
            json={"role": "patient", "login": user, "password": password},
        )
        assert browser.status_code == 200
        assert mobile.json()["user"] == browser.json()["user"] == user
        assert mobile.json()["options"] == browser.json()["options"]
