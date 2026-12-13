"""Контрольный анализ: где сдать, сравнение клиник, запись и конец напоминаний (6.6, ТЗ стр. 8)."""

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from starlette.datastructures import State

from app.integrations.mydoc.fake import FakeMyDocClient
from app.main import app
from app.services.auth import Sessions
from tests.unit.test_clinics import ARAI, ARAI_NORTH, SAMAL, login
from tests.unit.test_uploads import PDF

TASK = "task-aliya-lab"
OPTIONS = f"patient/tasks/{TASK}/options"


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


def key() -> dict:
    return {"Idempotency-Key": str(uuid4())}


def test_options_per_clinic_with_branch_price_and_times(api):
    (arai,) = api.get(OPTIONS).json()
    assert arai["clinic"] == "Арай" and arai["branch"] == "Центральный филиал"
    assert arai["service_id"] == "arai-lab" and arai["price"] == "4500"
    assert arai["starts"][0] == "2026-12-22T09:00:00+05:00"
    assert api.get(OPTIONS, headers=ARAI_NORTH).json() == [arai]
    (samal,) = api.get(OPTIONS, headers=SAMAL).json()
    assert samal["clinic"] == "Самал" and samal["service_id"] == "samal-lab"
    assert samal["price"] == "5200" and samal["slot_ids"] == ["s-samal-1223-0830"]


def test_book_chosen_time_rechecks_slot(api, mis):
    (arai,) = api.get(OPTIONS).json()
    slot = arai["slot_ids"][0]
    booked = api.post("patient/bookings/confirm", json={"slot_id": slot}, headers=key())
    assert booked.status_code == 200 and booked.json()["slot"]["id"] == slot
    (after,) = api.get(OPTIONS).json()
    assert slot not in after["slot_ids"]
    taken = api.post("patient/bookings/confirm", json={"slot_id": slot}, headers=key())
    assert taken.status_code == 409 and taken.json()["error"]["alternatives"]


def test_no_options_and_no_reminders_after_result(api, mis):
    task = mis.care.tasks[TASK]
    task.prescription = task.prescription.model_copy(update={"due_date": mis.now.date()})
    (before,) = [t for t in api.get("patient/tasks").json() if t["id"] == TASK]
    assert before["reminders_active"]
    upload = api.post("patient/uploads", content=PDF, headers=key()).json()["id"]
    sent = api.post(
        f"patient/tasks/{TASK}/submissions", json={"document_id": upload}, headers=key()
    )
    assert sent.status_code == 200
    assert api.get(OPTIONS).json() == []
    assert api.get(OPTIONS, headers=SAMAL).json() == []
    (task,) = [t for t in api.get("patient/tasks").json() if t["id"] == TASK]
    assert not task["reminders_active"]
    assert all(r["task_id"] != TASK for r in api.get("patient/reminders").json())


def test_other_patient_and_rights(api, mis):
    doctor_as_patient = login(api, "doctor") | {"X-Role": "patient"}
    assert api.get(OPTIONS, headers=doctor_as_patient).status_code == 404
    assert api.get("patient/tasks/unknown/options").status_code == 404
    mis.grants["aliya"]["patient"]["samal-main"] = ("visits",)
    assert api.get(OPTIONS, headers=SAMAL).status_code == 403
    with TestClient(app, base_url="http://testserver/api/v1/") as anonymous:
        assert anonymous.get(OPTIONS, headers=ARAI | {"X-Role": "patient"}).status_code == 401


def test_only_catalogue_code_not_name_matches(api, mis):
    from app.integrations.mydoc.fake import store

    store.SERVICE_CODES.pop("samal-lab")
    try:
        assert api.get(OPTIONS, headers=SAMAL).json() == []
    finally:
        store.SERVICE_CODES["samal-lab"] = "lab-blood-control"
