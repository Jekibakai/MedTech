"""Кабинет пациента через HTTP, с отдельной демо-МИС для каждого сценария."""

import pytest
from fastapi.testclient import TestClient
from starlette.datastructures import State

from app.integrations.mydoc.client import UnavailableError
from app.integrations.mydoc.fake import FakeMyDocClient
from app.main import app
from app.services.auth import Sessions

ARAI = {"X-Clinic-Id": "arai", "X-Branch-Id": "arai-center"}
SAMAL = {"X-Clinic-Id": "samal", "X-Branch-Id": "samal-main"}
KEY = {"Idempotency-Key": "booking-1"}
SLOT = "s-arai-1216-1030"
CONFIRM = "patient/bookings/confirm"
STATUS = "patient/bookings/status"


@pytest.fixture
def mis(monkeypatch):
    client = FakeMyDocClient.with_visits()
    monkeypatch.setattr(app, "state", State({"mydoc": client, "sessions": Sessions()}))
    return client


@pytest.fixture
def api(mis):
    with TestClient(app, base_url="http://testserver/api/v1/") as client:
        login = client.post(
            "auth/patient/login", json={"phone": "+77000000001", "password": "aliya-demo"}
        ).json()
        client.headers.update(
            {
                "Authorization": f"Bearer {login['tokens']['access_token']}",
                "X-Role": "patient",
                **ARAI,
            }
        )
        yield client


def assert_error(response, status, code):
    assert response.status_code == status
    assert response.json()["error"]["code"] == code


def test_booking_from_context_to_home_and_details(api):
    role = api.get("context").json()["roles"][0]
    clinic = next(c for c in role["clinics"] if c["id"] == "arai")
    branch = clinic["branches"][0]
    api.headers.update(
        {"X-Role": role["role"], "X-Clinic-Id": clinic["id"], "X-Branch-Id": branch["id"]}
    )
    previous = api.get("patient/home").json()["next_visit"]
    assert previous["slot"]["start"].startswith("2026-12-19")
    (service,) = api.get("patient/services", params={"q": "терапевт"}).json()
    (doctor,) = api.get("patient/doctors", params={"service_id": service["id"]}).json()
    selection = {"service_id": service["id"], "doctor_id": doctor["id"]}
    days = api.get(
        "patient/dates", params={**selection, "date_from": "2026-12-12", "date_to": "2026-12-31"}
    ).json()
    assert days == ["2026-12-16"]
    params = {**selection, "date": days[0]}
    first, second = api.get("patient/slots", params=params).json()
    assert first["id"] == SLOT and first["start"] == "2026-12-16T10:30:00+05:00"
    preview = api.get(f"patient/slots/{SLOT}").json()
    assert preview == {
        "slot": first,
        "doctor": doctor["name"],
        "clinic": clinic["name"],
        "branch": branch["name"],
        "address": branch["address"],
        "service": service["name"],
    }
    assert_error(api.get(STATUS, headers=KEY), 404, "not_found")
    booked = api.post(CONFIRM, json={"slot_id": first["id"]}, headers=KEY).json()
    assert booked["status"] == "created"
    assert all(booked[key] == value for key, value in preview.items())
    assert "idempotency_key" not in booked and "patient_id" not in booked
    assert api.get(STATUS, headers=KEY).json() == booked
    assert api.get("patient/home").json() == {"next_visit": booked}
    assert api.get(f"patient/visits/{booked['id']}").json() == booked
    assert api.get("patient/visits?status=created").json() == [booked]
    assert api.get("patient/slots", params=params).json() == [second]


@pytest.mark.parametrize("key", [None, "", "  ", "x" * 129])
def test_key_required(api, mis, key):
    headers = {"Idempotency-Key": key} if key is not None else {}
    assert_error(
        api.post(CONFIRM, json={"slot_id": SLOT}, headers=headers), 422, "validation_error"
    )
    assert_error(api.get(STATUS, headers=headers), 422, "validation_error")
    assert "create_booking" not in mis.calls


def test_double_confirmation_and_status_are_scoped(api, mis):
    before = len(mis.bookings)
    first = api.post(CONFIRM, json={"slot_id": SLOT}, headers=KEY)
    second = api.post(CONFIRM, json={"slot_id": SLOT}, headers=KEY)
    assert first.status_code == second.status_code == 200
    assert first.json() == second.json() and len(mis.bookings) == before + 1
    assert mis.calls.count("create_booking") == 1
    assert_error(api.get(STATUS, headers={**SAMAL, **KEY}), 403, "access_denied")
    assert_error(
        api.post(CONFIRM, json={"slot_id": SLOT}, headers={**SAMAL, **KEY}), 403, "access_denied"
    )


def test_taken_between_preview_and_confirmation(api, mis):
    assert api.get(f"patient/slots/{SLOT}").status_code == 200
    mis.take(SLOT)
    for response in (
        api.post(CONFIRM, json={"slot_id": SLOT}, headers=KEY),
        api.get(f"patient/slots/{SLOT}"),
    ):
        assert_error(response, 409, "slot_taken")
        (alternative,) = response.json()["error"]["alternatives"]
        assert alternative["id"] == "s-arai-1216-1500"
        assert alternative["price"] == "12000"
        assert alternative["branch_id"] == "arai-center"
    assert_error(api.get(STATUS, headers=KEY), 404, "not_found")


@pytest.mark.parametrize("created", [True, False])
def test_lost_answer_checks_mis_before_retry(api, mis, monkeypatch, created):
    create = mis.create_booking
    find = mis.find_booking
    calls = []

    async def lost(**kwargs):
        calls.append("create")
        if created:
            await create(**kwargs)
        calls.append("timeout")
        raise UnavailableError

    async def status(**kwargs):
        calls.append("status")
        return await find(**kwargs)

    monkeypatch.setattr(mis, "create_booking", lost)
    monkeypatch.setattr(mis, "find_booking", status)
    result = api.post(CONFIRM, json={"slot_id": SLOT}, headers=KEY)
    assert calls[-2:] == ["timeout", "status"] and calls.count("create") == 1
    if created:
        assert result.status_code == 200 and result.json() == api.get(STATUS, headers=KEY).json()
    else:
        assert_error(result, 503, "mydoc_unavailable")
        assert_error(api.get(STATUS, headers=KEY), 404, "not_found")


def test_foreign_clinic_ids_and_revoked_rights(api, mis):
    foreign = "s-samal-1216-1130"
    for response in (
        api.get("patient/doctors?service_id=samal-therapist"),
        api.get("patient/slots?service_id=arai-therapist&doctor_id=aidos&date=2026-12-16"),
        api.get(f"patient/slots/{foreign}"),
        api.post(CONFIRM, json={"slot_id": foreign}, headers=KEY),
        api.get("patient/home", headers={"X-Clinic-Id": "other"}),
        api.get("patient/visits", headers={"X-Branch-Id": "samal-main"}),
    ):
        assert_error(response, 403, "access_denied")
    assert foreign not in mis.taken
    mis.grants["aliya"]["patient"]["arai-center"] = ("history",)
    for path in ("services", "home", "documents", "visits"):
        assert_error(api.get(f"patient/{path}"), 403, "access_denied")


def test_documents_stay_in_clinic_and_belong_to_patient(api):
    arai = api.get("patient/documents").json()
    samal = api.get("patient/documents", headers=SAMAL).json()
    assert {d["id"] for d in arai}.isdisjoint(d["id"] for d in samal)
    for docs, headers, name in ((arai, ARAI, "Арай"), (samal, SAMAL, "Самал")):
        assert {d["kind"] for d in docs} == {
            "conclusion",
            "consent",
            "contract",
            "certificate",
            "receipt",
        }
        for doc in docs:
            assert doc["clinic_id"] == headers["X-Clinic-Id"]
            assert doc["branch_id"].startswith(headers["X-Clinic-Id"]) and doc["date"]
            url = f"patient/documents/{doc['id']}/download"
            file = api.get(url, headers=headers)
            assert (
                file.status_code == 200
                and file.headers["content-type"] == "application/octet-stream"
            )
            assert name in file.text and doc["date"] in file.text
            assert_error(
                api.get(url, headers=SAMAL if headers == ARAI else ARAI), 403, "access_denied"
            )
    visit = samal[0]["visit_id"]
    for path in (f"visits/{visit}", f"documents?visit_id={visit}", f"history?visit_id={visit}"):
        assert_error(api.get(f"patient/{path}"), 403, "access_denied")

    other = api.post("auth/doctor/login", json={"phone": "+77000000002", "password": "dana-demo"})
    api.headers["Authorization"] = "Bearer " + other.json()["tokens"]["access_token"]
    assert api.get("patient/home").json() == {"next_visit": None}
    assert api.get("patient/documents").json() == api.get("patient/history").json() == []
    assert_error(api.get(f"patient/documents/{arai[0]['id']}/download"), 403, "access_denied")
    assert_error(api.get(f"patient/visits/{arai[0]['visit_id']}"), 403, "access_denied")


def test_history_reads_publication_from_shared_store(api, mis):
    past = api.get("patient/visits?status=completed").json()
    history = api.get("patient/history").json()
    assert {e["branch_id"] for e in history} == {"arai-center", "arai-north"}
    assert {e["doctor"] for e in history} == {"Дана Омарова", "Ерлан Ахметов"}
    entry = next(e for e in history if e["branch_id"] == "arai-center")
    assert entry["visit_id"] in {b["id"] for b in past}
    assert entry["conclusion"] and entry["recommendations"] and entry["prescriptions"]
    assert entry["clinic_id"] == "arai" and entry["branch_id"] == "arai-center"
    assert entry["date"] and entry["doctor"] == "Дана Омарова"
    draft = next(p for p in mis.protocols.values() if p["status"] == "saved")
    params = {"visit_id": draft["visit_id"]}
    url = f"patient/documents/{draft['id']}/download"
    assert api.get("patient/history", params=params).json() == []
    assert api.get("patient/documents", params=params).json() == []
    assert_error(api.get(url), 404, "not_found")
    draft["content"]["fields"]["conclusion"] = "Новое заключение"
    draft["status"] = "published"
    (published,) = api.get("patient/history", params=params).json()
    assert published["conclusion"] == "Новое заключение"
    (doc,) = api.get("patient/documents", params=params).json()
    assert published["document_ids"] == [doc["id"]]
    assert "Новое заключение" in api.get(url).text
