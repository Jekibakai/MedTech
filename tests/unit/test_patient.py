"""Кабинет пациента через HTTP, с отдельной демо-МИС для каждого сценария."""

from dataclasses import replace
from datetime import date, datetime, timedelta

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
            "study",
            "photo",
            "video",
            "ultrasound",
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
            if doc["media_type"] == "text/plain":
                assert name in file.text and doc["date"] in file.text
            else:
                assert file.content.startswith((b"\x89PNG", b"\x1aE\xdf\xa3"))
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


NORTH = {"X-Branch-Id": "arai-north"}
VISIT = "patient/visits/visit-s-arai-1219-1000"
SAMAL_VISIT = "patient/visits/visit-s-samal-1222-1000"
MOVE = f"{VISIT}/reschedule"
CANCEL = f"{VISIT}/cancel"
TARGET = {"slot_id": SLOT}


def test_visit_groups_and_clinic_rules(api, mis):
    (upcoming,) = api.get("patient/visits?status=upcoming").json()
    assert upcoming == api.get(VISIT).json() == api.get("patient/home").json()["next_visit"]
    assert upcoming["can_cancel"] and upcoming["can_reschedule"]
    past = api.get("patient/visits?status=past").json()
    assert past and past == api.get("patient/visits?status=completed").json()
    assert not any(v["can_cancel"] or v["can_reschedule"] for v in past)
    samal = api.get(SAMAL_VISIT, headers=SAMAL).json()
    assert not samal["can_cancel"] and not samal["can_reschedule"]
    for path, headers in ((SAMAL_VISIT, SAMAL), ("patient/visits/" + past[0]["id"], ARAI)):
        for action in ("cancel", "reschedule"):
            response = api.post(
                f"{path}/{action}", headers=headers | KEY, json={"slot_id": "s-samal-1216-1130"}
            )
            assert_error(response, 403, "access_denied")

    # Правило клиники применяется до проверки занятости и подбора замен.
    assert_error(
        api.post(
            f"{SAMAL_VISIT}/reschedule", headers=SAMAL | KEY, json={"slot_id": "s-samal-1222-1000"}
        ),
        403,
        "access_denied",
    )
    mis.now = mis.now.replace(day=19, hour=7)
    soon = api.get(VISIT).json()
    assert soon["can_cancel"] and not soon["can_reschedule"]
    assert_error(api.post(MOVE, headers=KEY, json=TARGET), 403, "access_denied")
    mis.now = mis.now.replace(day=19, hour=9)
    near = api.get(VISIT).json()
    assert not near["can_cancel"] and not near["can_reschedule"]
    assert_error(api.post(CANCEL, headers=KEY), 403, "access_denied")
    mis.now = mis.now.replace(hour=11)
    assert not api.get("patient/visits?status=upcoming").json()
    assert near in api.get("patient/visits?status=past").json()


def test_cancel_is_idempotent_and_releases_slot(api, mis):
    original = api.get(VISIT).json()
    assert_error(api.post(CANCEL), 422, "validation_error")
    mis.faults["cancel_visit"] = "lost_response"
    cancelled = api.post(CANCEL, headers=KEY | NORTH).json()
    assert cancelled["status"] == "cancelled"
    assert not cancelled["can_cancel"] and not cancelled["can_reschedule"]
    assert api.post(CANCEL, headers=KEY | NORTH).json() == cancelled
    assert mis.calls.count("cancel_visit") == 1
    assert original["slot"]["id"] not in mis.taken
    assert api.get("patient/home").json()["next_visit"] is None
    assert not api.get("patient/visits?status=upcoming").json()
    assert_error(api.post(MOVE, headers=KEY | NORTH, json=TARGET), 422, "validation_error")


def test_reschedule_replays_before_rechecking_slot(api, mis):
    before = len(mis.bookings)
    original = api.get(VISIT).json()
    assert_error(api.post(MOVE, json=TARGET), 422, "validation_error")
    moved = api.post(MOVE, json=TARGET, headers=KEY).json()
    assert moved["id"] == original["id"] and moved["slot"]["id"] == SLOT
    assert api.get(VISIT).json() == moved
    assert SLOT in mis.taken and original["slot"]["id"] not in mis.taken
    assert api.post(MOVE, json=TARGET, headers=KEY).json() == moved
    assert len(mis.bookings) == before and mis.calls.count("reschedule_visit") == 1
    changed = api.post(MOVE, json={"slot_id": "s-arai-1216-1500"}, headers=KEY)
    assert_error(changed, 422, "validation_error")
    assert_error(api.post(CANCEL, headers=KEY), 422, "validation_error")
    assert_error(api.post(MOVE, headers=KEY | SAMAL, json=TARGET), 403, "access_denied")


def test_reschedule_rechecks_slot_at_commit(api, mis, monkeypatch):
    original = api.get(VISIT).json()
    get_slot = mis.get_slot

    async def race(slot_id):
        available = await get_slot(slot_id)
        mis.take(slot_id)
        return available

    monkeypatch.setattr(mis, "get_slot", race)
    assert_error(api.post(MOVE, headers=KEY, json=TARGET), 409, "slot_taken")
    assert api.get(VISIT).json() == original and original["slot"]["id"] in mis.taken


def test_reschedule_conflict_preserves_original(api, mis):
    original = api.get(VISIT).json()
    assert api.get(f"patient/slots/{SLOT}").status_code == 200
    mis.take(SLOT)
    result = api.post(MOVE, headers=KEY, json=TARGET)
    assert_error(result, 409, "slot_taken")
    (alternative,) = result.json()["error"]["alternatives"]
    assert alternative["id"] == "s-arai-1216-1500"
    assert api.get(VISIT).json() == original and original["slot"]["id"] in mis.taken


@pytest.mark.parametrize("fault", ["timeout", "lost_response"])
def test_reschedule_checks_status_after_interruption(api, mis, fault):
    original = api.get(VISIT).json()
    mis.faults["reschedule_visit"] = fault
    result = api.post(MOVE, headers=KEY, json=TARGET)
    index = mis.calls.index("reschedule_visit")
    assert "find_visit_operation" in mis.calls[index + 1 :]
    assert mis.calls.count("reschedule_visit") == 1
    if fault == "lost_response":
        assert result.json()["slot"]["id"] == SLOT
    else:
        assert_error(result, 503, "mydoc_unavailable")
        assert api.get(VISIT).json() == original
        assert original["slot"]["id"] in mis.taken and SLOT not in mis.taken
    mis.faults.clear()
    mis.faults["find_visit_operation"] = "timeout"
    assert_error(api.post(MOVE, headers=KEY, json=TARGET), 503, "mydoc_unavailable")
    assert mis.calls.count("reschedule_visit") == 1
    mis.faults.clear()
    assert api.post(MOVE, headers=KEY, json=TARGET).json()["slot"]["id"] == SLOT
    assert mis.calls.count("reschedule_visit") == (2 if fault == "timeout" else 1)


def test_visit_changes_check_owner_clinic_and_both_branches(api, mis):
    original = api.get(VISIT).json()
    north_slot = {"slot_id": "s-arai-north-1218-1400"}
    for headers, body in (
        (ARAI, north_slot),
        (NORTH, north_slot),
        (NORTH, TARGET),
        (ARAI, {"slot_id": "s-samal-1216-1130"}),
    ):
        assert_error(api.post(MOVE, json=body, headers=headers | KEY), 403, "access_denied")
    assert_error(api.post(CANCEL, headers=KEY | SAMAL), 403, "access_denied")
    assert api.get(VISIT).json() == original
    other = api.post("auth/doctor/login", json={"phone": "+77000000002", "password": "dana-demo"})
    api.headers["Authorization"] = "Bearer " + other.json()["tokens"]["access_token"]
    for path in (CANCEL, MOVE):
        assert_error(api.post(path, headers=KEY, json=TARGET), 403, "access_denied")
    assert SLOT not in mis.taken


MEDIA_KINDS = {"photo", "video", "ultrasound"}


def test_analyses_and_media_scoped_and_downloaded_from_mis(api, mis):
    analyses = api.get("patient/analyses").json()
    assert analyses == api.get("patient/analyses", headers=NORTH).json()
    assert {r["branch_id"] for r in analyses} == {"arai-center", "arai-north"}
    samal = api.get("patient/analyses", headers=SAMAL).json()
    assert samal and {r["id"] for r in analyses}.isdisjoint(r["id"] for r in samal)
    for headers, rows in ((ARAI, analyses), (SAMAL, samal)):
        docs = {d["id"]: d for d in api.get("patient/documents", headers=headers).json()}
        media = [d for d in docs.values() if d["kind"] in MEDIA_KINDS]
        assert {m["kind"] for m in media} == MEDIA_KINDS
        for row in rows:
            assert row["clinic_id"] == headers["X-Clinic-Id"] and row["result"]
            assert row["document_ids"]
            for doc_id in row["document_ids"]:
                doc = docs[doc_id]
                assert doc["kind"] == "study"
                for field in ("date", "clinic_id", "branch_id"):
                    assert doc[field] == row[field]
                file = api.get(f"patient/documents/{doc_id}/download", headers=headers)
                assert row["result"] in file.text and file.headers["cache-control"] == "no-store"
    mis.faults["download_document"] = "timeout"
    path = f"patient/documents/{analyses[0]['document_ids'][0]}/download"
    assert_error(api.get(path), 503, "mydoc_unavailable")


def test_analysis_and_attachment_use_study_date_not_visit_date(api, mis):
    row = api.get("patient/analyses").json()[0]
    (doc_id,) = row["document_ids"]
    studied = date.fromisoformat(row["date"]) + timedelta(days=1)
    mis.studies[doc_id] = replace(mis.studies[doc_id], date=studied)
    assert api.get("patient/analyses").json()[0]["date"] == studied.isoformat()
    doc = next(d for d in api.get("patient/documents").json() if d["id"] == doc_id)
    assert doc["date"] == studied.isoformat()
    assert api.get(f"patient/documents/{doc_id}/download").headers["X-Document-Date"] == doc["date"]


def test_media_matches_latest_published_visit_before_study_or_stays_in_documents(api, mis):
    def media():
        return [d for d in api.get("patient/documents").json() if d["kind"] in MEDIA_KINDS]

    email = next(m for m in media() if m["kind"] == "ultrasound" and "e-mail" in m["name"])
    assert email["visit_id"] == "visit-past-s-arai-1216-1030"
    assert any(m["visit_id"] is None for m in media())
    source = next(b for b in mis.bookings if b.id == email["visit_id"])
    latest = replace(
        source, id="newer", slot=replace(source.slot, start=source.slot.start + timedelta(hours=1))
    )
    mis.bookings.append(latest)
    mis.protocols[latest.id] = {
        **mis.protocols[source.id],
        "visit_id": latest.id,
        "id": "newer-protocol",
    }
    linked = api.get("patient/documents?visit_id=newer").json()
    assert {m["id"] for m in linked if m["kind"] in MEDIA_KINDS} == {email["id"]}
    mis.protocols[latest.id]["status"] = "saved"
    assert email in media()
    del mis.protocols[source.id]
    assert {**email, "visit_id": None} in media()
    assert api.get(f"patient/documents/{email['id']}/download").status_code == 200
    mis.media[email["id"]] = replace(mis.media[email["id"]], published=False)
    assert all(m["id"] != email["id"] for m in media())
    assert_error(api.get(f"patient/documents/{email['id']}/download"), 404, "not_found")


def test_analysis_and_media_permissions_rechecked_per_branch_and_owner(api, mis):
    docs = api.get("patient/documents").json()
    north = [d for d in docs if d["branch_id"] == "arai-north"]
    study = next(d for d in north if d["kind"] == "study")
    media = next(d for d in north if d["kind"] in MEDIA_KINDS)
    grants = mis.grants["aliya"]["patient"]
    grants["arai-north"] = ("visits", "documents")
    assert {r["branch_id"] for r in api.get("patient/analyses").json()} == {"arai-center"}
    assert_error(api.get("patient/analyses", headers=NORTH), 403, "access_denied")
    assert study not in api.get("patient/documents").json()
    assert_error(api.get(f"patient/documents/{study['id']}/download"), 403, "access_denied")
    grants["arai-north"] = ("visits", "analyses")
    assert not next(
        r for r in api.get("patient/analyses").json() if r["branch_id"] == "arai-north"
    )["document_ids"]
    assert_error(api.get(f"patient/documents/{media['id']}/download"), 403, "access_denied")
    other = api.post("auth/doctor/login", json={"phone": "+77000000002", "password": "dana-demo"})
    api.headers["Authorization"] = "Bearer " + other.json()["tokens"]["access_token"]
    assert api.get("patient/analyses").json() == []
    assert api.get("patient/documents").json() == []
    for doc in docs:
        if doc["kind"] in MEDIA_KINDS | {"study"}:
            assert_error(api.get(f"patient/documents/{doc['id']}/download"), 403, "access_denied")


@pytest.mark.parametrize(
    "headers,branches", [(ARAI, {"arai-center", "arai-north"}), (SAMAL, {"samal-main"})]
)
def test_patient_cabinet_clinic_branch_and_date(api, headers, branches):
    api.headers.update(headers)
    clinic = headers["X-Clinic-Id"]

    def check(row):
        if "slot" in row:
            slot = row["slot"]
            assert slot["clinic_id"] == clinic and slot["branch_id"] in branches
            assert datetime.fromisoformat(slot["start"]).tzinfo
        else:
            assert row["clinic_id"] == clinic and row["branch_id"] in branches
            assert date.fromisoformat(row["date"])

    nearest = api.get("patient/home").json()["next_visit"]
    check(nearest)
    for route in ("visits", "history", "analyses", "documents", "payments"):
        rows = api.get(f"patient/{route}").json()
        assert rows
        for row in rows:
            check(row)
            if route == "visits":
                check(api.get(f"patient/visits/{row['id']}").json())
            if route == "documents":
                file = api.get(f"patient/documents/{row['id']}/download")
                assert file.headers["X-Clinic-Id"] == row["clinic_id"]
                assert file.headers["X-Branch-Id"] == row["branch_id"]
                assert file.headers["X-Document-Date"] == row["date"]
    bonuses = api.get("patient/bonuses").json()
    assert bonuses["clinic_id"] == clinic and bonuses["history"]
    for entry in bonuses["history"]:
        check({"clinic_id": bonuses["clinic_id"], **entry})
    check(api.post("patient/payments", headers=KEY, json={"visit_id": nearest["id"]}).json())
    check(api.get("patient/payments/status", headers=KEY).json())
    if headers == ARAI:
        # Каталоги записи задают контекст поиска, дата и филиал конкретного окна — в Slot.
        service = next(s for s in api.get("patient/services").json() if s["id"] == "arai-therapist")
        assert service["clinic_id"] == clinic
        selection = {"service_id": service["id"]}
        (doctor,) = api.get("patient/doctors", params=selection).json()
        assert doctor["clinic_id"] == clinic and headers["X-Branch-Id"] in doctor["branch_ids"]
        selection["doctor_id"] = doctor["id"]
        days = api.get(
            "patient/dates",
            params={**selection, "date_from": "2026-12-12", "date_to": "2026-12-31"},
        ).json()
        assert days
        for day in days:
            slots = api.get("patient/slots", params={**selection, "date": day}).json()
            assert slots
            for slot in slots:
                check({"slot": slot})
                assert slot["branch_id"] == headers["X-Branch-Id"]
                assert datetime.fromisoformat(slot["start"]).date() == date.fromisoformat(day)
        check(api.get(f"patient/slots/{SLOT}").json())
        check(api.post(CONFIRM, headers=KEY, json=TARGET).json())
        check(api.get(STATUS, headers=KEY).json())
        check(
            api.post(
                MOVE, headers={"Idempotency-Key": "move"}, json={"slot_id": "s-arai-1216-1500"}
            ).json()
        )
        check(api.post(CANCEL, headers={"Idempotency-Key": "cancel"}).json())
