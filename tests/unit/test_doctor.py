from base64 import b64decode, b64encode
from binascii import crc32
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


STATUS = f"doctor/visits/{VISIT}/status"
SCHEDULE = "doctor/schedule?date=2026-12-19"
ARRIVAL = {"Idempotency-Key": "arrival"}


def test_status_transitions_and_replay(api, mis):
    (visit,) = api.get(SCHEDULE).json()
    assert visit["allowed_statuses"] == ["arrived", "no_show"]
    assert all(
        not row["allowed_statuses"] for row in api.get("doctor/schedule?date=2026-12-16").json()
    )
    assert api.patch(STATUS, json={"status": "arrived"}).status_code == 422
    invalid = api.patch(STATUS, headers=ARRIVAL, json={"status": "completed"})
    assert invalid.status_code == 422
    assert "переход" in invalid.json()["error"]["message"].lower()
    assert api.get(SCHEDULE).json() == [visit]

    arrived = api.patch(STATUS, headers=ARRIVAL, json={"status": "arrived"}).json()
    assert arrived["status"] == "arrived" and arrived["allowed_statuses"] == ["in_progress"]
    assert api.patch(STATUS, headers=ARRIVAL, json={"status": "in_progress"}).status_code == 422
    started = api.patch(
        STATUS, headers={"Idempotency-Key": "begin"}, json={"status": "in_progress"}
    )
    assert started.json()["allowed_statuses"] == ["completed"]
    done = api.patch(STATUS, headers={"Idempotency-Key": "finish"}, json={"status": "completed"})
    assert done.json()["allowed_statuses"] == [] and done.json()["status"] == "completed"
    assert api.patch(STATUS, headers=ARRIVAL, json={"status": "arrived"}).json() == arrived
    assert api.get(SCHEDULE).json() == [done.json()]
    assert sum(v.id == VISIT for v in mis.bookings) == 1


def test_no_show_after_timeout(api, mis):
    mis.faults["set_visit_status"] = "timeout"
    data = {"status": "no_show"}
    assert api.patch(STATUS, headers=ARRIVAL, json=data).status_code == 503
    assert mis.calls[-2:] == ["set_visit_status", "find_visit_status_operation"]
    assert api.get(SCHEDULE).json()[0]["status"] == "confirmed"
    mis.faults["set_visit_status"] = "lost_response"
    response = api.patch(STATUS, headers=ARRIVAL, json=data)
    assert mis.calls[-2:] == ["set_visit_status", "find_visit_status_operation"]
    assert response.json()["status"] == "no_show" and not response.json()["allowed_statuses"]
    assert api.get(SCHEDULE).json() == [response.json()]
    assert api.patch(STATUS, headers=ARRIVAL, json=data).json() == response.json()
    assert mis.calls.count("set_visit_status") == 2


def test_status_requires_branch_permission_even_on_replay(api, mis):
    data = {"status": "arrived"}
    for clinic, branch in (("samal", "samal-main"), ("arai", "arai-north")):
        headers = {**ARRIVAL, "X-Clinic-Id": clinic, "X-Branch-Id": branch}
        denied(api.patch(STATUS, headers=headers, json=data))
    foreign = "doctor/visits/visit-past-s-arai-north-1218-1400/status"
    denied(api.patch(foreign, headers=ARRIVAL, json=data))
    assert api.patch(STATUS, headers=ARRIVAL, json=data).status_code == 200
    mis.grants["dana"]["doctor"]["arai-center"] = ("schedule",)
    denied(api.patch(STATUS, headers=ARRIVAL, json=data))
    (visit,) = api.get(SCHEDULE).json()
    assert not visit["allowed_statuses"] and visit["status"] == "arrived"


PNG = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
SIGN = {"Idempotency-Key": "sign"}
IMAGES = {"signature_png": PNG, "stamp_png": PNG}


def png_of_size(size):
    # Добавляем корректный вспомогательный блок перед IEND, не меняя пиксели.
    raw = b64decode(PNG)
    length = size - len(raw) - 12
    chunk = b"tEXtComment\x00" + b"x" * (length - 8)
    block = length.to_bytes(4) + chunk + crc32(chunk).to_bytes(4)
    return b64encode(raw[:-12] + block + raw[-12:]).decode()


def test_png_size_boundary_and_key_bound_to_images(api, mis):
    path = PROTOCOL + "/sign"
    api.put(PROTOCOL, headers=SAVE, json=BODY)
    images = {**IMAGES, "stamp_png": png_of_size(1024 * 1024)}
    assert api.post(path, headers=SIGN, json=images).status_code == 200
    assert api.post(path, headers=SIGN, json=IMAGES).status_code == 422
    stored = mis.protocol_signatures[VISIT]
    assert stored.signature == b64decode(PNG) and len(stored.stamp) == 1024 * 1024


def test_sign_saved_version_and_publish(api, mis):
    path = PROTOCOL + "/sign"
    assert api.post(path, headers=SIGN, json=IMAGES).status_code == 404
    assert not api.put(PROTOCOL, headers=SAVE, json=BODY).json()["signed"]
    mis.faults["sign_protocol"] = "lost_response"
    signed = api.post(path, headers=SIGN, json=IMAGES)
    assert signed.status_code == 200 and signed.json()["signed"]
    assert PNG not in signed.text and api.get(PROTOCOL).json() == signed.json()
    assert mis.protocol_signatures[VISIT].signature == b64decode(PNG)
    assert mis.protocol_signatures[VISIT].stamp == b64decode(PNG)
    assert api.post(PROTOCOL + "/publish", headers=PUBLISH).json()["signed"]
    assert api.post(path, headers={"Idempotency-Key": "late"}, json=IMAGES).status_code == 422
    edited = {**BODY, "fields": {**BODY["fields"], "conclusion": "Уточнение"}}
    assert not api.put(PROTOCOL, headers={"Idempotency-Key": "edit"}, json=edited).json()["signed"]
    assert api.post(path, headers=SIGN, json=IMAGES).json() == signed.json()
    assert not api.get(PROTOCOL).json()["signed"] and VISIT not in mis.protocol_signatures
    mis.grants["dana"]["doctor"]["arai-center"] = ("chart",)
    denied(api.post(path, headers=SIGN, json=IMAGES))


@pytest.mark.parametrize("field", ["signature_png", "stamp_png"])
@pytest.mark.parametrize("case", ["invalid", "not_png", "truncated", "corrupt", "oversize"])
def test_invalid_png_never_reaches_mis(api, mis, field, case):
    api.put(PROTOCOL, headers=SAVE, json=BODY)
    raw = b64decode(PNG)
    if case == "oversize":
        invalid = png_of_size(1024 * 1024 + 1)
    else:
        invalid = {
            "invalid": "bad base64!",
            "not_png": b64encode(b"GIF89a!!" + raw[8:]).decode(),
            "truncated": b64encode(raw[:8]).decode(),
            "corrupt": b64encode(raw[:-13] + b"\x00" + raw[-12:]).decode(),
        }[case]
    result = api.post(PROTOCOL + "/sign", headers=SIGN, json={**IMAGES, field: invalid})
    assert result.status_code == 422
    assert "sign_protocol" not in mis.calls
    assert VISIT not in mis.protocol_signatures


def test_download_only_visible_chart_documents(api, mis):
    path = "doctor/patients/aliya/documents"
    chart = api.get("doctor/patients/aliya/chart").json()
    for doc in chart["documents"]:
        response = api.get(f"{path}/{doc['id']}/download")
        assert response.status_code == 200 and doc["name"] in response.text
        assert response.headers["cache-control"] == "no-store"
        assert "filename*=" in response.headers["content-disposition"]
    draft = next(d["id"] for d in chart["documents"] if d["kind"] == "protocol")
    study = chart["analyses"][0]["document_ids"][0]
    denied(api.get(f"doctor/patients/dana/documents/{draft}/download"))
    assert api.get(f"{path}/protocol-visit-past-s-arai-north-1218-1400/download").status_code in (
        403,
        404,
    )
    mis.grants["dana"]["doctor"]["arai-center"] = ("chart",)
    assert api.get(f"{path}/{draft}/download").status_code in (403, 404)
    assert api.get(f"{path}/{study}/download").status_code == 200
    mis.grants["dana"]["doctor"]["arai-center"] = ("protocols",)
    denied(api.get(f"{path}/{study}/download"))
