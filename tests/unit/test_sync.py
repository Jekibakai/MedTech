"""Повторные чтения из одной МИС, без перезапуска шлюза и обновления токена."""

from dataclasses import replace

import pytest
from fastapi.testclient import TestClient
from starlette.datastructures import State

from app.integrations.mydoc.fake import FakeMyDocClient
from app.integrations.mydoc.models import Branch
from app.main import app
from app.services.auth import Sessions


@pytest.fixture
def mis(monkeypatch):
    client = FakeMyDocClient.with_visits()
    monkeypatch.setattr(app, "state", State({"mydoc": client, "sessions": Sessions()}))
    return client


@pytest.fixture
def api(mis):
    with TestClient(app, base_url="http://testserver/api/v1/") as client:
        yield client


def login(api, role):
    credentials = {
        "doctor": {"phone": "+77000000002", "password": "dana-demo"},
        "patient": {"phone": "+77000000001", "password": "aliya-demo"},
    }
    login = api.post(f"auth/{role}/login", json=credentials[role]).json()
    return {
        "Authorization": "Bearer " + login["tokens"]["access_token"],
        "X-Role": role,
        "X-Clinic-Id": "arai",
        "X-Branch-Id": "arai-center",
    }


def test_phone_protocol_visible_on_computer(api, mis):
    phone, computer = login(api, "doctor"), login(api, "doctor")
    assert phone["Authorization"] != computer["Authorization"]
    path = "doctor/visits/visit-s-arai-1219-1000/protocol"
    assert api.get(path, headers=computer).status_code == 404
    data = {"template_id": "consultation", "fields": {"conclusion": "Итог приёма"}}
    saved = api.put(path, headers={**phone, "Idempotency-Key": "mobile"}, json=data)
    assert saved.status_code == 200
    assert api.get(path, headers=computer).json() == saved.json()
    mis.faults["get_protocol"] = "failure"
    assert api.get(path, headers=computer).status_code == 503


def test_admin_move_updates_schedule_visits_and_home(api, mis):
    doctor, patient = login(api, "doctor"), login(api, "patient")
    slot_id = "s-arai-1216-1030"
    visit = api.post(
        "patient/bookings/confirm",
        headers={**patient, "Idempotency-Key": "appointment"},
        json={"slot_id": slot_id},
    ).json()

    def check_time(time):
        schedule = api.get("doctor/schedule?date=2026-12-16", headers=doctor).json()
        visits = api.get("patient/visits", headers=patient).json()
        upcoming = api.get("patient/home", headers=patient).json()["next_visit"]
        (scheduled,) = [row for row in schedule if row["visit_id"] == visit["id"]]
        (listed,) = [row for row in visits if row["id"] == visit["id"]]
        assert upcoming == listed
        assert scheduled["slot"] == listed["slot"]
        assert listed["slot"]["start"] == f"2026-12-16T{time}:00+05:00"

    check_time("10:30")
    mis.move(slot_id, mis.now.replace(day=16, hour=12))
    check_time("12:00")


def test_context_refresh_and_immediate_revocation(api, mis):
    patient = login(api, "patient")
    branch = Branch("arai-new", "arai", "Новый филиал", "ул. Абая, 20")
    clinic = next(c for c in mis.clinics if c.id == branch.clinic_id)
    mis.clinics[mis.clinics.index(clinic)] = replace(clinic, branches=(*clinic.branches, branch))
    grants = mis.grants["aliya"]["patient"]
    selected = {**patient, "X-Branch-Id": branch.id}

    def branches():
        (role,) = api.get("context", headers=patient).json()["roles"]
        arai = next(c for c in role["clinics"] if c["id"] == clinic.id)
        return {b["id"] for b in arai["branches"]}

    assert branch.id not in branches()
    grants[branch.id] = ("visits",)
    assert branch.id in branches()
    assert api.get("patient/visits", headers=selected).status_code == 200
    del grants[branch.id]
    assert api.get("patient/visits", headers=selected).status_code == 403
    assert branch.id not in branches()
