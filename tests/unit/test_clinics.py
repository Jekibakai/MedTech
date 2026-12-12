"""Сверка кабинетов через HTTP на одной демо-МИС."""

from datetime import date, datetime, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from starlette.datastructures import State

from app.integrations.mydoc.fake import FakeMyDocClient
from app.main import app
from app.services.auth import Sessions

ARAI = {"X-Clinic-Id": "arai", "X-Branch-Id": "arai-center"}
ARAI_NORTH = {"X-Clinic-Id": "arai", "X-Branch-Id": "arai-north"}
SAMAL = {"X-Clinic-Id": "samal", "X-Branch-Id": "samal-main"}
BRANCHES = {"arai": {"arai-center", "arai-north"}, "samal": {"samal-main"}}
KEY = {"Idempotency-Key": "action-1"}
VISIT = "visit-s-arai-1219-1000"
SLOT = "s-arai-1216-1030"


@pytest.fixture
def mis(monkeypatch):
    client = FakeMyDocClient.with_visits()
    monkeypatch.setattr(app, "state", State({"mydoc": client, "sessions": Sessions()}))
    return client


@pytest.fixture
def api(mis):
    with TestClient(app, base_url="http://testserver/api/v1/") as client:
        yield client


def login(api, role="patient"):
    credentials = {
        "patient": {"phone": "+77000000001", "password": "aliya-demo"},
        "doctor": {"phone": "+77000000002", "password": "dana-demo"},
    }
    result = api.post(f"auth/{role}/login", json=credentials[role])
    assert result.status_code == 200
    return {"Authorization": "Bearer " + result.json()["tokens"]["access_token"], "X-Role": role}


@pytest.fixture
def patient(api):
    api.headers.update({**login(api), **ARAI})
    return api


def assert_error(response, status, code):
    assert response.status_code == status
    error = response.json()["error"]
    assert error["code"] == code and error["message"]


def test_shared_visit_and_published_document(patient):
    doctor = login(patient, "doctor")
    visit = patient.get(f"patient/visits/{VISIT}").json()
    (row,) = patient.get("doctor/schedule?date=2026-12-19", headers=doctor).json()
    assert row["slot"] == visit["slot"]
    assert row["slot"]["price"] == "12000"
    assert row["slot"]["start"] == "2026-12-19T10:00:00+05:00"
    assert row["prefill"]["clinic_name"] == visit["clinic"]
    assert row["prefill"]["branch_id"] == visit["slot"]["branch_id"]
    chart = patient.get("doctor/patients/aliya/chart", headers=doctor).json()
    history = patient.get("patient/history").json()
    entry = next(e for e in history if e["branch_id"] == "arai-center")
    # Пациент видит всю клинику, врач — только свой филиал.
    north = next(e for e in history if e["branch_id"] == "arai-north")
    assert north["visit_id"] not in {e["visit_id"] for e in chart["history"]}
    same = next(e for e in chart["history"] if e["visit_id"] == entry["visit_id"])
    for field in ("clinic_id", "branch_id", "date", "doctor", "conclusion"):
        assert entry[field] == same[field]
    (doc_id,) = entry["document_ids"]
    doc = next(d for d in patient.get("patient/documents").json() if d["id"] == doc_id)
    assert doc in chart["documents"]


def test_same_key_different_input_is_validation_error(patient):
    path = "patient/bookings/confirm"
    assert patient.post(path, headers=KEY, json={"slot_id": SLOT}).status_code == 200
    other = patient.post(path, headers=KEY, json={"slot_id": "s-arai-1216-1500"})
    assert_error(other, 422, "validation_error")
    protocol = f"doctor/visits/{VISIT}/protocol"
    body = {"template_id": "consultation", "fields": {"conclusion": "Итог"}}
    headers = {**login(patient, "doctor"), **KEY}
    assert patient.put(protocol, headers=headers, json=body).status_code == 200
    body["fields"]["conclusion"] = "Изменено"
    assert patient.put(protocol, headers=headers, json=body).json() == other.json()


def test_bonus_ledger_by_clinic(patient):
    for headers in (ARAI, SAMAL):
        data = patient.get("patient/bonuses", headers=headers).json()
        assert data["clinic_id"] == headers["X-Clinic-Id"] and data["terms"]
        amounts = []
        for entry in data["history"]:
            assert entry["branch_id"] in BRANCHES[headers["X-Clinic-Id"]]
            assert isinstance(entry["amount"], str)
            amount = Decimal(entry["amount"])
            amounts.append(amount)
            if amount > 0:
                assert date.fromisoformat(entry["expires"]) > date.fromisoformat(entry["date"])
            else:
                assert entry["expires"] is None
        assert min(amounts) < 0 < max(amounts)
        assert Decimal(data["balance"]) == sum(amounts)


def test_payment_is_bound_to_visit_and_tracks_mis(patient, mis):
    assert_error(patient.get("patient/payments/status", headers=KEY), 404, "not_found")
    body = {"visit_id": VISIT, "amount": "1", "status": "paid", "prepaid": "1"}
    created = patient.post("patient/payments", json=body, headers=KEY).json()
    assert created["amount"] == "12000" and created["prepaid"] == "0"
    assert created["status"] == "pending" and created["document_ids"] == []
    assert created["checkout_url"].startswith("https://") and ".invalid/" in created["checkout_url"]
    assert created["date"] == mis.now.date().isoformat()
    assert patient.post("patient/payments", json=body, headers=KEY).json() == created
    assert patient.get("patient/payments/status", headers=KEY).json() == created
    assert patient.get("patient/payments").json().count(created) == 1
    assert mis.calls.count("create_payment") == 1
    other = patient.post("patient/bookings/confirm", headers=KEY, json={"slot_id": SLOT}).json()
    assert_error(
        patient.post("patient/payments", json={"visit_id": other["id"]}, headers=KEY),
        422,
        "validation_error",
    )
    mis.payments[created["id"]].update(status="failed", checkout_url=None)
    current = patient.get("patient/payments/status", headers=KEY).json()
    assert current["status"] == "failed" and current["checkout_url"] is None
    assert patient.post("patient/payments", json=body, headers=KEY).json() == current
    assert current in patient.get("patient/payments").json()


@pytest.mark.parametrize("key", [None, "", "   ", "x" * 129])
def test_payment_key_required(patient, mis, key):
    headers = {} if key is None else {"Idempotency-Key": key}
    response = patient.post("patient/payments", json={"visit_id": VISIT}, headers=headers)
    assert_error(response, 422, "validation_error")
    assert_error(patient.get("patient/payments/status", headers=headers), 422, "validation_error")
    assert "create_payment" not in mis.calls


def test_money_permissions_and_receipts(patient, mis):
    body = {"visit_id": VISIT}
    paid = next(
        p for p in patient.get("patient/payments").json() if p["branch_id"] == "arai-center"
    )
    assert paid["status"] == "paid" and 0 < Decimal(paid["prepaid"]) <= Decimal(paid["amount"])
    (receipt,) = paid["document_ids"]
    url = f"patient/documents/{receipt}/download"
    assert paid["amount"] in patient.get(url).text
    assert_error(patient.get(url, headers=SAMAL), 403, "access_denied")
    assert_error(
        patient.post("patient/payments", headers=SAMAL | KEY, json=body), 403, "access_denied"
    )
    patient.post("patient/payments", json=body, headers=KEY).raise_for_status()
    assert_error(patient.get("patient/payments/status", headers=SAMAL | KEY), 403, "access_denied")
    dana = login(patient, "doctor")
    for path in ("payments", "bonuses"):
        assert_error(patient.get(f"patient/{path}", headers=dana), 403, "access_denied")
    dana["X-Role"] = "patient"
    assert patient.get("patient/payments", headers=dana).json() == []
    assert patient.get("patient/bonuses", headers=dana).json()["balance"] == "0"
    assert_error(patient.get("patient/payments/status", headers=dana | KEY), 404, "not_found")
    assert_error(
        patient.post("patient/payments", headers=dana | KEY, json=body), 403, "access_denied"
    )
    assert_error(patient.get(url, headers=dana), 403, "access_denied")
    mis.grants["aliya"]["patient"]["arai-center"] = ("documents",)
    for path in ("payments", "bonuses", "payments/status"):
        assert_error(patient.get(f"patient/{path}", headers=KEY), 403, "access_denied")
    assert_error(patient.get(url), 403, "access_denied")
    assert receipt not in {d["id"] for d in patient.get("patient/documents").json()}


write_scenarios = pytest.mark.parametrize(
    ("path", "body", "write", "lookup", "collection"),
    [
        (
            "patient/bookings/confirm",
            {"slot_id": SLOT},
            "create_booking",
            "find_booking",
            "bookings",
        ),
        ("patient/payments", {"visit_id": VISIT}, "create_payment", "payment_status", "payments"),
    ],
)


@pytest.mark.parametrize("fault", ["failure", "timeout", "lost_response"])
@write_scenarios
def test_retry_checks_status_before_another_write(
    patient, mis, fault, path, body, write, lookup, collection
):
    records = getattr(mis, collection)
    before = len(records)
    mis.faults[write] = fault
    first = patient.post(path, headers=KEY, json=body)
    operations = [name for name in mis.calls if name in (write, lookup)]
    assert operations == [lookup, write, lookup]
    if fault == "lost_response":
        assert first.status_code == 200 and len(records) == before + 1
    else:
        assert_error(first, 503, "mydoc_unavailable")
        assert "MyDoc" in first.json()["error"]["message"] and len(records) == before

    mis.faults = {lookup: "timeout"}
    mis.calls.clear()
    assert_error(patient.post(path, headers=KEY, json=body), 503, "mydoc_unavailable")
    assert lookup in mis.calls and write not in mis.calls

    mis.faults.clear()
    mis.calls.clear()
    recovered = patient.post(path, headers=KEY, json=body)
    assert recovered.status_code == 200 and len(records) == before + 1
    operations = [name for name in mis.calls if name in (write, lookup)]
    if fault == "lost_response":
        assert operations == [lookup] and recovered.json() == first.json()
    else:
        assert operations == [lookup, write]


def test_failure_switch_for_read_and_login(patient, mis):
    mis.faults["patient_bonuses"] = "failure"
    assert_error(patient.get("patient/bonuses"), 503, "mydoc_unavailable")
    assert patient.get("patient/payments").status_code == 200
    mis.faults = {"*": "timeout"}
    assert_error(patient.get("context"), 503, "mydoc_unavailable")
    response = patient.post("auth/patient/login", json={"phone": "+77000000001", "password": "d"})
    assert_error(response, 503, "mydoc_unavailable")
    mis.faults.clear()
    assert patient.get("patient/bonuses").status_code == 200


def test_demo_steps_1_to_5(api, mis):
    # 1. Пациент получает контексты МИС и выбирает «Арай».
    aliya = login(api)
    (role,) = api.get("context", headers=aliya).json()["roles"]
    assert role["role"] == "patient"
    clinics = {c["name"]: c for c in role["clinics"]}
    assert set(clinics) == {"Арай", "Самал"}
    arai, samal = clinics["Арай"], clinics["Самал"]

    def select(user, clinic):
        headers = user | {"X-Clinic-Id": clinic["id"], "X-Branch-Id": clinic["branches"][0]["id"]}
        overview = api.get("context/current", headers=headers).raise_for_status().json()
        assert overview["context"]["clinic_id"] == clinic["id"]
        return headers

    patient_headers = select(aliya, arai)

    # 2. Созданная запись видна как ближайшая. В старой истории открывается документ.
    def options(headers):
        services = api.get("patient/services", headers=headers).json()
        service = next(s for s in services if s["specialty"] == "терапевт")
        (doctor,) = api.get(
            "patient/doctors", headers=headers, params={"service_id": service["id"]}
        ).json()
        params = {"service_id": service["id"], "doctor_id": doctor["id"], "date": "2026-12-16"}
        slots = api.get("patient/slots", headers=headers, params=params).json()
        return {s["name"] for s in services}, slots

    arai_services, slots = options(patient_headers)
    slot = slots[0]
    preview = api.get(f"patient/slots/{slot['id']}", headers=patient_headers).json()
    assert preview["slot"] == slot and preview["clinic"] == "Арай"
    booked = api.post(
        "patient/bookings/confirm", headers=patient_headers | KEY, json={"slot_id": slot["id"]}
    ).json()
    assert api.get("patient/home", headers=patient_headers).json()["next_visit"] == booked
    assert booked in api.get("patient/visits", headers=patient_headers).json()
    history = api.get("patient/history", headers=patient_headers).json()
    past = next(e for e in history if e["branch_id"] == patient_headers["X-Branch-Id"])
    document = f"patient/documents/{past['document_ids'][0]}/download"
    assert past["conclusion"] in api.get(document, headers=patient_headers).text

    # 3. Дана видит именно созданную запись и историю Алии.
    dana = login(api, "doctor")
    roles = api.get("context", headers=dana).json()["roles"]
    (clinic,) = next(r for r in roles if r["role"] == "doctor")["clinics"]
    assert clinic["id"] == arai["id"]
    doctor_headers = select(dana, clinic)
    schedule = "doctor/schedule?date=2026-12-16"
    rows = api.get(schedule, headers=doctor_headers).json()
    appointment = next(r for r in rows if r["visit_id"] == booked["id"])
    assert appointment["slot"] == slot
    chart = api.get(
        f"doctor/patients/{appointment['patient_id']}/chart", headers=doctor_headers
    ).json()
    assert past["visit_id"] in {row["visit_id"] for row in chart["history"]}

    # 4. Время демо продвигается за конец приёма. Протокол остаётся закрытым до публикации.
    mis.now = datetime.fromisoformat(slot["start"]) + timedelta(minutes=slot["duration_minutes"])
    templates = api.get("doctor/templates", headers=doctor_headers).json()
    template = next(t for t in templates if t["id"] == "therapist")
    fields = {
        "complaints": "Жалоб нет",
        "conclusion": "Состоялся повторный осмотр",
        "recommendations": "Вести дневник",
        "prescriptions": "Контрольный анализ",
    }
    assert {f["id"] for f in template["fields"] if f["required"]} <= fields.keys()
    data = {"template_id": template["id"], "fields": fields}
    visit_id = booked["id"]
    path = f"doctor/visits/{visit_id}/protocol"
    saved = api.put(path, headers=doctor_headers | {"Idempotency-Key": "save"}, json=data).json()
    assert saved["status"] == "saved" and saved["prefill"] == appointment["prefill"]
    assert mis.protocols[visit_id]["content"] == data
    assert api.get(path, headers=doctor_headers).json() == saved
    history = f"patient/history?visit_id={visit_id}"
    assert api.get(history, headers=patient_headers).json() == []
    published = api.post(
        path + "/publish", headers=doctor_headers | {"Idempotency-Key": "publish"}
    ).json()
    assert published["status"] == "published" and published["id"] == saved["id"]
    (entry,) = api.get(history, headers=patient_headers).json()
    assert entry["conclusion"] == fields["conclusion"] and entry["document_ids"] == [
        published["id"]
    ]
    assert entry["recommendations"] == [fields["recommendations"]]
    assert entry["prescriptions"] == [fields["prescriptions"]]
    file_url = f"patient/documents/{published['id']}/download"
    assert fields["conclusion"] in api.get(file_url, headers=patient_headers).text

    # 5. Тот же пациент в «Самал», тот же врач без доступа к «Самал».
    other_headers = select(aliya, samal)
    other_services, other_slots = options(other_headers)
    assert arai_services != other_services
    assert slots[0]["start"] != other_slots[0]["start"]
    assert slots[0]["price"] != other_slots[0]["price"]
    assert_error(api.get(schedule, headers=dana | SAMAL), 403, "access_denied")
    assert_error(api.get(file_url, headers=other_headers), 403, "access_denied")
    for route in ("documents", "payments"):
        left = api.get("patient/" + route, headers=patient_headers).json()
        right = api.get("patient/" + route, headers=other_headers).json()
        assert left and right and {v["id"] for v in left}.isdisjoint(v["id"] for v in right)
        for rows, headers in ((left, ARAI), (right, SAMAL)):
            assert all(
                r["clinic_id"] == headers["X-Clinic-Id"]
                and r["branch_id"] in BRANCHES[headers["X-Clinic-Id"]]
                for r in rows
            )
    balances = [
        api.get("patient/bonuses", headers=h).json() for h in (patient_headers, other_headers)
    ]
    for key in ("balance", "terms", "history"):
        assert balances[0][key] != balances[1][key]


def test_second_device_gets_existing_payment_and_respects_document_rights(patient, mis):
    second = login(patient) | {"Idempotency-Key": "other-device"}
    body = {"visit_id": VISIT}
    paid, north = sorted(
        patient.get("patient/payments").json(), key=lambda p: p["branch_id"] != "arai-center"
    )
    pending = patient.post("patient/payments", headers=KEY, json=body).json()
    assert patient.post("patient/payments", headers=second, json=body).json() == pending
    assert patient.get("patient/payments/status", headers=second).json() == pending
    original = patient.post(
        "patient/payments",
        headers={"Idempotency-Key": "already-paid"},
        json={"visit_id": paid["visit_id"]},
    )
    assert original.json() == paid and paid["checkout_url"] is None
    assert patient.get("patient/payments").json() == [pending, paid, north]
    mis.grants["aliya"]["patient"]["arai-center"] = ("payments",)
    assert all(not p["document_ids"] for p in patient.get("patient/payments").json())
    assert_error(
        patient.get(f"patient/documents/{paid['document_ids'][0]}/download"), 403, "access_denied"
    )


@write_scenarios
def test_outage_after_commit_and_during_lookup(
    patient, mis, monkeypatch, path, body, write, lookup, collection
):
    original = getattr(mis, write)
    records = getattr(mis, collection)
    before = len(records)
    mis.faults[write] = "lost_response"

    async def disconnect(*args, **kwargs):
        try:
            return await original(*args, **kwargs)
        finally:
            mis.faults[lookup] = "timeout"

    monkeypatch.setattr(mis, write, disconnect)
    assert_error(patient.post(path, headers=KEY, json=body), 503, "mydoc_unavailable")
    assert len(records) == before + 1
    mis.faults.clear()
    recovered = patient.post(path, headers=KEY, json=body)
    assert recovered.status_code == 200 and mis.calls.count(write) == 1
    assert len(records) == before + 1


def test_patient_data_spans_branches_booking_stays_in_branch(patient, mis):
    """Правило 3: документы, платежи, бонусы — по клинике. Запись — в выбранном филиале."""
    routes = ("visits", "history", "documents", "payments", "bonuses")
    center = {r: patient.get(f"patient/{r}").json() for r in routes}
    north = {r: patient.get(f"patient/{r}", headers=ARAI_NORTH).json() for r in routes}
    assert center == north
    for route in ("visits", "history", "documents", "payments"):
        branches = {
            (row["slot"] if route == "visits" else row)["branch_id"] for row in center[route]
        }
        assert branches == BRANCHES["arai"], route
    assert {row["branch_id"] for row in center["bonuses"]["history"]} == BRANCHES["arai"]
    assert Decimal(center["bonuses"]["balance"]) == sum(
        Decimal(row["amount"]) for row in center["bonuses"]["history"]
    )

    visit = next(v for v in center["visits"] if v["slot"]["branch_id"] == "arai-north")
    assert visit["branch"] == "Северный филиал" and visit["address"] == "пр. Сейфуллина, 45"
    assert patient.get(f"patient/visits/{visit['id']}").json() == visit
    doc = next(d for d in center["documents"] if d["branch_id"] == "arai-north")
    file = patient.get(f"patient/documents/{doc['id']}/download")
    assert "Северный филиал" in file.text

    # Запись: врачи и окна только выбранного филиала.
    def doctors(headers):
        params = {"service_id": "arai-therapist"}
        return {
            d["id"] for d in patient.get("patient/doctors", headers=headers, params=params).json()
        }

    assert doctors(ARAI) == {"dana"} and doctors(ARAI_NORTH) == {"erlan"}
    params = {"service_id": "arai-therapist", "doctor_id": "erlan", "date": "2026-12-18"}
    assert_error(patient.get("patient/slots", params=params), 403, "access_denied")
    (slot,) = patient.get("patient/slots", params=params, headers=ARAI_NORTH).json()
    assert_error(patient.get(f"patient/slots/{slot['id']}"), 403, "access_denied")

    # Права МИС действуют по филиалу: без «истории» в Северном его записи скрыты.
    mis.grants["aliya"]["patient"]["arai-north"] = ("booking", "visits")
    history = patient.get("patient/history").json()
    assert {e["branch_id"] for e in history} == {"arai-center"}
    assert_error(patient.get("patient/history", headers=ARAI_NORTH), 403, "access_denied")
    assert all(d["branch_id"] == "arai-center" for d in patient.get("patient/documents").json())
    assert_error(patient.get(f"patient/documents/{doc['id']}/download"), 403, "access_denied")


def test_download_has_file_name(patient):
    doc = next(d for d in patient.get("patient/documents").json() if d["kind"] == "contract")
    disposition = patient.get(f"patient/documents/{doc['id']}/download").headers[
        "content-disposition"
    ]
    assert disposition.startswith("attachment; filename=")
    assert f'filename="{doc["id"]}.txt"' in disposition
    assert "filename*=UTF-8''" in disposition and "%D0%94" in disposition  # «Д» из «Договор»
