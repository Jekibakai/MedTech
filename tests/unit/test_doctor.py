from dataclasses import replace
from datetime import date

import pytest
from fastapi.testclient import TestClient
from starlette.datastructures import State

from app.integrations.mydoc.client import AccessDeniedError, UnavailableError
from app.integrations.mydoc.fake import FakeMyDocClient
from app.integrations.mydoc.fake.doctor import DOCTOR_FEATURES
from app.integrations.mydoc.models import RequestContext
from app.main import app
from app.services.auth import Sessions

ARAI = RequestContext("dana", "doctor", "arai", "arai-center", DOCTOR_FEATURES)
SAMAL = RequestContext("aidos", "doctor", "samal", "samal-main", DOCTOR_FEATURES)
VISIT = "visit-s-arai-1219-1000"
PROTOCOL = f"doctor/visits/{VISIT}/protocol"
SAVE = {"Idempotency-Key": "save-1"}
PUBLISH = {"Idempotency-Key": "publish-1"}
BODY = {
    "template_id": "therapist",
    "fields": {
        "complaints": "Нет жалоб",
        "conclusion": "Осмотр завершён",
        "prescriptions": "Контрольный анализ",
        "recommendations": "Вести дневник",
    },
}


@pytest.fixture
def mis(monkeypatch):
    client = FakeMyDocClient.with_visits()
    monkeypatch.setattr(app, "state", State({"mydoc": client, "sessions": Sessions()}))
    return client


@pytest.fixture
def api(mis):
    with TestClient(app, base_url="http://testserver/api/v1/") as client:
        login = client.post(
            "auth/doctor/login", json={"phone": "+77000000002", "password": "dana-demo"}
        )
        client.headers.update(
            {
                "Authorization": f"Bearer {login.json()['tokens']['access_token']}",
                "X-Role": "doctor",
                "X-Clinic-Id": "arai",
                "X-Branch-Id": "arai-center",
            }
        )
        yield client


def denied(response):
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "access_denied"


async def test_schedules_in_two_clinics(mis):
    day = date(2026, 12, 16)
    mis.grants["aidos"] = {"doctor": {"samal-main": DOCTOR_FEATURES}}
    arai = await mis.doctor_schedule(ARAI, day)
    samal = await mis.doctor_schedule(SAMAL, day)
    assert [row["slot"].start.strftime("%H:%M") for row in arai] == ["10:30", "15:00"]
    assert [row["slot"].start.strftime("%H:%M") for row in samal] == ["11:30"]
    assert {row["slot"].clinic_id for row in samal} == {"samal"}
    with pytest.raises(AccessDeniedError):
        await mis.doctor_schedule(
            RequestContext("dana", "doctor", "samal", "samal-main", DOCTOR_FEATURES), day
        )


async def test_schedule_tracks_booking_and_free_window(api, mis):
    booking = await mis.create_booking(
        patient_id="aliya", slot_id="s-arai-1216-1030", idempotency_key="book"
    )
    busy, free = api.get("doctor/schedule?date=2026-12-16").json()
    assert busy["visit_id"] == booking.id
    assert busy["status"] == "created" and busy["service"] == "Приём терапевта"
    assert busy["patient_id"] == "aliya" and busy["patient_name"] == "Алия"
    assert busy["slot"]["duration_minutes"] == 30
    assert busy["slot"]["start"] == "2026-12-16T10:30:00+05:00"
    assert free["status"] == "free"
    assert free["visit_id"] is free["patient_id"] is free["patient_name"] is free["prefill"] is None
    assert api.get("doctor/schedule?date=2026-12-22").json() == []  # Только лаборатория
    assert api.get("doctor/schedule?date=bad").status_code == 422


def test_chart_scoped_to_patient_and_branch(api, mis):
    chart = api.get("doctor/patients/aliya/chart").json()
    assert chart["name"] == "Алия" and chart["patient_id"] == "aliya"
    for key in ("history", "analyses", "documents"):
        assert chart[key] and {row["branch_id"] for row in chart[key]} == {"arai-center"}
    past = {row["visit_id"] for row in chart["history"]}
    assert VISIT not in past
    assert {row["visit_id"] for row in chart["protocols"]} == past
    assert all(row["conclusion"] and row["prescriptions"] for row in chart["history"])
    assert chart["analyses"][0]["document_ids"][0] in {d["id"] for d in chart["documents"]}
    denied(api.get("doctor/patients/dana/chart"))
    mis.grants["dana"]["doctor"]["arai-center"] = ("schedule",)
    denied(api.get("doctor/patients/aliya/chart"))
    denied(api.get("doctor/templates"))


def test_chart_access_does_not_grant_protocol_access(api, mis):
    mis.grants["dana"]["doctor"]["arai-center"] = ("chart",)
    chart = api.get("doctor/patients/aliya/chart").json()
    assert chart["protocols"] == []
    assert all(d["kind"] != "protocol" for d in chart["documents"])
    for entry in chart["history"]:
        source = mis.protocols[entry["visit_id"]]
        if source["status"] == "saved":
            assert entry["conclusion"] is None
            assert not entry["prescriptions"] and not entry["recommendations"]
        else:
            assert entry["conclusion"] == source["content"]["fields"]["conclusion"]
    denied(api.get(PROTOCOL))


def test_other_doctors_draft_is_private_even_in_same_branch(api, mis):
    visit = next(v for v in mis.bookings if mis.protocols.get(v.id, {}).get("status") == "saved")
    mis.bookings[mis.bookings.index(visit)] = replace(
        visit, slot=replace(visit.slot, doctor_id="lab-arai")
    )
    chart = api.get("doctor/patients/aliya/chart").json()
    assert all(p["visit_id"] != visit.id for p in chart["protocols"])
    entry = next(e for e in chart["history"] if e["visit_id"] == visit.id)
    assert entry["conclusion"] is None and not entry["prescriptions"]
    path = f"doctor/visits/{visit.id}/protocol"
    denied(api.get(path))
    denied(api.put(path, headers=SAVE, json=BODY))
    denied(api.post(path + "/publish", headers=PUBLISH))


@pytest.mark.parametrize(
    "path", ["doctor/patients/aliya/chart", "doctor/schedule?date=2026-12-16", PROTOCOL]
)
def test_unauthorized_context(api, path):
    denied(api.get(path, headers={"X-Clinic-Id": "samal", "X-Branch-Id": "samal-main"}))
    denied(api.get(path, headers={"X-Role": "patient"}))


def test_foreign_visit_cannot_be_read_saved_or_published(api):
    path = "doctor/visits/visit-past-s-samal-1216-1130/protocol"
    denied(api.get(path))
    denied(api.put(path, headers=SAVE, json=BODY))
    denied(api.post(path + "/publish", headers=PUBLISH))


def test_template_and_prefill(api):
    templates = api.get("doctor/templates").json()
    assert {t["id"] for t in templates} == {
        "therapist",
        "consultation",
        "ultrasound",
        "certificate",
    }
    therapist = next(t for t in templates if t["id"] == "therapist")
    assert all(f["label"] and f["format"] for f in therapist["fields"])
    assert {f["id"] for f in therapist["fields"] if f["required"]} == {"complaints", "conclusion"}
    (appointment,) = api.get("doctor/schedule?date=2026-12-19").json()
    assert appointment["visit_id"] == VISIT
    prefill = appointment["prefill"]
    assert prefill == {
        "patient_id": "aliya",
        "patient_name": "Алия",
        "doctor_id": "dana",
        "doctor_name": "Дана Омарова",
        "clinic_id": "arai",
        "clinic_name": "Арай",
        "branch_id": "arai-center",
    }
    saved = api.put(PROTOCOL, headers=SAVE, json={**BODY, "prefill": {"doctor_id": "aidos"}})
    assert saved.json()["prefill"] == prefill


def test_validation_precedes_persistence(api, mis):
    assert api.put(PROTOCOL, json=BODY).status_code == 422
    invalid = {**BODY, "fields": {"complaints": "  ", "recommendations": "private"}}
    response = api.put(PROTOCOL, headers=SAVE, json=invalid)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"
    assert response.json()["error"]["missing_fields"] == ["complaints", "conclusion"]
    assert "private" not in response.text
    assert VISIT not in mis.protocols
    assert api.get(PROTOCOL).status_code == 404
    assert api.post(PROTOCOL + "/publish", headers=PUBLISH).status_code == 404
    assert api.put(PROTOCOL, headers=SAVE, json=BODY).status_code == 200


async def test_save_read_edit_and_publish(api, mis):
    before = len(mis.protocols)
    saved = api.put(PROTOCOL, headers=SAVE, json=BODY).json()
    assert saved["status"] == "saved" and saved["content"] == BODY
    assert saved["visit_id"] == VISIT
    assert api.put(PROTOCOL, headers=SAVE, json=BODY).json() == saved
    assert len(mis.protocols) == before + 1
    assert api.get(PROTOCOL).json() == saved
    assert (await mis.get_protocol(ARAI, VISIT))["content"] == BODY

    edited = {**BODY, "fields": {**BODY["fields"], "conclusion": "Новое заключение"}}
    assert api.put(PROTOCOL, headers=SAVE, json=edited).status_code == 422
    update = api.put(PROTOCOL, headers={"Idempotency-Key": "save-2"}, json=edited).json()
    assert update["id"] == saved["id"] and update["content"] == edited
    assert api.post(PROTOCOL + "/publish").status_code == 422
    published = api.post(PROTOCOL + "/publish", headers=PUBLISH).json()
    assert published["status"] == "published" and published["id"] == saved["id"]
    assert api.post(PROTOCOL + "/publish", headers=PUBLISH).json() == published
    assert api.put(PROTOCOL, headers=SAVE, json=BODY).json() == saved
    assert api.get(PROTOCOL).json() == published
    assert mis.protocols[VISIT]["status"] == "published"
    assert len(mis.protocols) == before + 1
    mis.grants["dana"]["doctor"]["arai-center"] = ("schedule",)
    denied(api.put(PROTOCOL, headers=SAVE, json=BODY))
    denied(api.post(PROTOCOL + "/publish", headers=PUBLISH))


@pytest.mark.parametrize("action", ["save_protocol", "publish_protocol"])
def test_lost_response_recovers_by_key(api, mis, monkeypatch, action):
    original = getattr(mis, action)

    async def lost_response(*args, **kwargs):
        await original(*args, **kwargs)
        raise UnavailableError

    monkeypatch.setattr(mis, action, lost_response)
    result = api.put(PROTOCOL, headers=SAVE, json=BODY)
    if action == "publish_protocol":
        result = api.post(PROTOCOL + "/publish", headers=PUBLISH)
        assert result.json()["status"] == "published"
    assert result.status_code == 200
    assert result.json() == api.get(PROTOCOL).json()


def test_key_bound_to_visit_and_template_validation(api, mis):
    data = {"template_id": "ultrasound", "fields": {"conclusion": "Итог"}}
    invalid = api.put(PROTOCOL, headers=SAVE, json=data)
    assert invalid.status_code == 422
    assert invalid.json()["error"]["missing_fields"] == ["study"]
    data["fields"]["study"] = "Описание"
    assert api.put(PROTOCOL, headers=SAVE, json=data).status_code == 200
    other = next(v for v in mis.bookings if v.slot.doctor_id == "dana" and v.id != VISIT)
    path = f"doctor/visits/{other.id}/protocol"
    before = api.get(path).json()
    assert api.put(path, headers=SAVE, json=data).status_code == 422
    assert api.get(path).json() == before
