"""Семейный кабинет: права представителя проверяются на каждом запросе (6.7, ТЗ стр. 13)."""

from dataclasses import replace

import pytest
from fastapi.testclient import TestClient
from starlette.datastructures import State

from app.integrations.mydoc.fake import FakeMyDocClient
from app.main import app
from app.services.auth import Sessions
from app.services.family import allowed_for_representative
from tests.unit.test_clinics import ARAI, ARAI_NORTH, SAMAL, login

AMINA = {"X-Patient-Id": "amina"}
SLOT = "s-arai-1216-1500"


@pytest.fixture
def mis(monkeypatch):
    client = FakeMyDocClient.with_visits()
    monkeypatch.setattr(app, "state", State({"mydoc": client, "sessions": Sessions()}))
    return client


@pytest.fixture
def api(mis):
    with TestClient(app, base_url="http://testserver/api/v1/") as client:
        client.headers.update(login(client) | ARAI)
        yield client


def book(api, slot=SLOT, key="child-1", headers=AMINA):
    return api.post(
        "patient/bookings/confirm",
        json={"slot_id": slot},
        headers={"Idempotency-Key": key} | headers,
    )


def denied(response):
    return response.status_code == 403 and response.json()["error"]["code"] == "access_denied"


def test_family_lists_children_and_only_verified_have_clinics(api):
    amina, arman = api.get("patient/family").json()
    assert (amina["id"], amina["name"], amina["verified"]) == ("amina", "Амина", True)
    assert {c["id"] for c in amina["clinics"]} == {"arai", "samal"}
    features = {f for c in amina["clinics"] for b in c["branches"] for f in b["features"]}
    assert features == {"booking", "visits", "history", "analyses", "documents", "care"}
    assert arman["verified"] is False and arman["clinics"] == []


def test_child_context_shows_who_and_whose_data(api):
    current = api.get("context/current", headers=AMINA).json()["context"]
    assert current["user_id"] == "amina" and current["acting_user_id"] == "aliya"
    assert "payments" not in current["features"]
    own = api.get("context/current").json()["context"]
    assert own["user_id"] == "aliya" and own["acting_user_id"] is None


def test_booking_for_child_is_childs_visit_and_idempotent(api, mis):
    first = book(api)
    assert first.status_code == 200
    assert book(api).json() == first.json()
    assert [b.patient_id for b in mis.bookings if b.slot.id == SLOT] == ["amina"]
    child_visits = api.get("patient/visits", headers=AMINA).json()
    # В демо у ребёнка есть прошлый завершённый приём с документом; новая запись — только одна.
    assert [v["id"] for v in child_visits if v["status"] != "completed"] == [first.json()["id"]]
    assert first.json()["id"] not in {v["id"] for v in api.get("patient/visits").json()}
    assert api.get(f"patient/visits/{first.json()['id']}").status_code in (403, 404)


def test_unverified_unknown_and_foreign_children_are_denied_alike(api, mis):
    for child in ("arman", "dana", "nobody"):
        assert denied(api.get("patient/visits", headers={"X-Patient-Id": child}))
    mis.guardians["dana"] = mis.guardians["aliya"]
    with TestClient(app, base_url="http://testserver/api/v1/") as other:
        doctor = login(other, "doctor") | {"X-Role": "patient"} | ARAI
        assert api.get("patient/visits", headers=doctor).status_code == 200
    assert denied(api.get("patient/visits", headers=AMINA | ARAI_NORTH))


def test_doctor_role_cannot_act_for_child(api):
    doctor = login(api, "doctor")
    assert denied(api.get("doctor/schedule", headers=doctor | AMINA))


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("get", "patient/payments"),
        ("get", "patient/bonuses"),
        ("get", "patient/profile"),
        ("get", "patient/family"),
        ("get", "patient/cases"),
        ("post", "patient/visits/visit-s-arai-1219-1000/voice/consent"),
        ("get", "patient/visits/visit-s-arai-1219-1000/intake"),
        ("post", "patient/analyses/explain"),
        ("get", "opinions"),
        # Напоминания — на устройстве самого пациента (одно событие — одно сообщение).
        ("post", "patient/reminders/task-aliya-lab/claim"),
        ("post", "patient/tasks/task-aliya-lab/reminders"),
    ],
)
def test_paths_outside_representative_list_are_closed(api, method, path):
    response = api.request(method, path, headers=AMINA | {"Idempotency-Key": "x"}, json={})
    assert denied(response)


def test_revoked_or_unverified_link_closes_next_request(api, mis):
    assert api.get("patient/visits", headers=AMINA).status_code == 200
    amina, arman = mis.guardians["aliya"]
    mis.guardians["aliya"] = (replace(amina, verified=False), arman)
    assert denied(api.get("patient/visits", headers=AMINA))
    mis.guardians["aliya"] = (arman,)
    assert denied(api.get("patient/visits", headers=AMINA))


def test_scope_narrows_child_rights(api, mis):
    amina, arman = mis.guardians["aliya"]
    mis.guardians["aliya"] = (replace(amina, scope=("visits",)), arman)
    assert api.get("patient/visits", headers=AMINA).status_code == 200
    assert denied(book(api))


def test_control_options_need_care_right_too(api, mis):
    amina, arman = mis.guardians["aliya"]
    mis.guardians["aliya"] = (replace(amina, scope=("booking", "visits")), arman)
    assert denied(api.get("patient/tasks/task-aliya-lab/options", headers=AMINA))


def test_child_documents_are_not_parents(api):
    own = api.get("patient/documents").json()
    assert own
    child = api.get("patient/documents", headers=AMINA).json()
    assert [d["id"] for d in child] == ["child-note"]
    assert not {d["id"] for d in own} & {d["id"] for d in child}
    download = api.get(f"patient/documents/{own[0]['id']}/download", headers=AMINA)
    assert download.status_code in (403, 404)


def test_child_in_other_clinic_and_waitlist(api):
    assert api.get("patient/visits", headers=AMINA | SAMAL).status_code == 200
    visit = book(api).json()
    entry = api.post(
        "patient/waitlist",
        json={"visit_id": visit["id"]},
        headers=AMINA | {"Idempotency-Key": "w-child"},
    )
    assert entry.status_code in (200, 409)
    assert api.get("patient/waitlist").json() == []


@pytest.mark.parametrize(
    ("method", "path", "allowed"),
    [
        ("GET", "/api/v1/patient/visits/v1", True),
        ("POST", "/api/v1/patient/visits/v1/cancel", True),
        ("GET", "/api/v1/patient/visits/v1/cancel", False),
        ("DELETE", "/api/v1/patient/visits/v1", False),
        ("PUT", "/api/v1/patient/plans", False),
        ("DELETE", "/api/v1/patient/waitlist/e1", True),
        ("GET", "/api/v1/patient/visits/", False),
        ("GET", "/api/v1/patient/visits\n", False),
        ("GET", "/api/v1/patient/visits/v1/../../payments", False),
    ],
)
def test_representative_list_checks_method_and_whole_path(method, path, allowed):
    assert allowed_for_representative(method, path) is allowed
