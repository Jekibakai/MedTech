"""Лист ожидания через HTTP на демо-МИС (6.3, ТЗ стр. 4 и 16)."""

from dataclasses import replace
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from starlette.datastructures import State

from app.integrations.mydoc.client import UnavailableError
from app.integrations.mydoc.fake import FakeMyDocClient
from app.main import app
from app.services.auth import Sessions
from app.services.waitlist import WaitlistStore

ALMATY = ZoneInfo("Asia/Almaty")
ARAI = {"X-Role": "patient", "X-Clinic-Id": "arai", "X-Branch-Id": "arai-center"}
VISIT = "visit-s-arai-1219-1000"
EARLY = "s-arai-1216-1030"
LATER_EARLY = "s-arai-1216-1500"
URL = "patient/waitlist"


class Clock:
    def __init__(self):
        self.now = datetime(2026, 12, 13, 9, tzinfo=ALMATY)

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def mis(monkeypatch, clock):
    client = FakeMyDocClient.with_visits()
    store = WaitlistStore(ttl=timedelta(minutes=30), clock=clock)
    monkeypatch.setattr(
        app, "state", State({"mydoc": client, "sessions": Sessions(), "waitlist": store})
    )
    return client


def login(phone: str, password: str) -> TestClient:
    client = TestClient(app, base_url="http://testserver/api/v1/")
    token = client.post("auth/patient/login", json={"phone": phone, "password": password}).json()
    client.headers.update({"Authorization": f"Bearer {token['tokens']['access_token']}", **ARAI})
    return client


@pytest.fixture
def aliya(mis):
    with login("+77000000001", "aliya-demo") as client:
        yield client


@pytest.fixture
def dana(mis):
    """Дана Омарова как пациентка: записана к себе же на 20 декабря (вымышленный слот)."""
    late = replace(mis.slots[3], id="s-arai-1220-1000", start=mis.slots[3].start + timedelta(1))
    mis.slots.append(late)
    with login("+77000000002", "dana-demo") as client:
        booked = client.post(
            "patient/bookings/confirm", json={"slot_id": late.id}, headers={"Idempotency-Key": "d1"}
        )
        assert booked.status_code == 200
        client.visit_id = booked.json()["id"]
        yield client


def join(client, visit_id=VISIT, key="w1", **body):
    return client.post(URL, json={"visit_id": visit_id, **body}, headers={"Idempotency-Key": key})


def code(response):
    return response.json()["error"]["code"]


def test_join_offers_earlier_time_with_both_dates(aliya):
    entry = join(aliya).json()
    assert entry["status"] == "offered"
    assert entry["current_start"] == "2026-12-19T10:00:00+05:00"
    offer = entry["offer"]
    assert offer["slot_id"] == EARLY and offer["start"] == "2026-12-16T10:30:00+05:00"
    assert offer["doctor"] == "Дана Омарова"
    assert offer["expires_at"] == "2026-12-13T09:30:00+05:00"
    assert aliya.get(URL).json() == [entry]


def test_join_is_idempotent_and_one_entry_per_visit(aliya):
    first = join(aliya).json()
    assert join(aliya).json()["id"] == first["id"]
    assert join(aliya, key="w2").json()["id"] == first["id"]
    assert len(aliya.get(URL).json()) == 1
    assert join(aliya, any_doctor=True).status_code == 422


def test_accept_moves_visit_and_keeps_one_booking(aliya, mis):
    offer = join(aliya).json()["offer"]
    accept = f"{URL}/offers/{offer['id']}/accept"
    moved = aliya.post(accept, headers={"Idempotency-Key": "a1"})
    assert moved.status_code == 200
    assert moved.json()["id"] == VISIT and moved.json()["slot"]["id"] == EARLY
    again = aliya.post(accept, headers={"Idempotency-Key": "a1"})
    assert again.status_code == 200 and again.json() == moved.json()
    assert [b.slot.id for b in mis.bookings if b.id == VISIT] == [EARLY]
    assert "s-arai-1219-1000" not in mis.taken
    (entry,) = aliya.get(URL).json()
    assert entry["status"] == "accepted" and entry["offer"]["status"] == "accepted"


def test_taken_time_keeps_old_visit_and_returns_to_queue(aliya, mis):
    offer = join(aliya).json()["offer"]
    mis.taken.add(EARLY)
    taken = aliya.post(f"{URL}/offers/{offer['id']}/accept", headers={"Idempotency-Key": "a1"})
    assert taken.status_code == 409 and code(taken) == "slot_taken"
    assert next(b for b in mis.bookings if b.id == VISIT).slot.id == "s-arai-1219-1000"
    (entry,) = aliya.get(URL).json()
    assert entry["status"] == "offered" and entry["offer"]["slot_id"] == LATER_EARLY


def test_lost_response_then_retry_does_not_move_twice(aliya, mis, monkeypatch):
    offer = join(aliya).json()["offer"]
    original = mis.reschedule_visit

    async def lost(*args, **kwargs):
        await original(*args, **kwargs)
        raise UnavailableError

    monkeypatch.setattr(mis, "reschedule_visit", lost)
    accept = f"{URL}/offers/{offer['id']}/accept"
    retried = aliya.post(accept, headers={"Idempotency-Key": "a1"})
    assert retried.status_code == 200 and retried.json()["slot"]["id"] == EARLY
    monkeypatch.setattr(mis, "reschedule_visit", original)
    assert aliya.post(accept, headers={"Idempotency-Key": "a1"}).json() == retried.json()
    assert aliya.post(accept, headers={"Idempotency-Key": "a2"}).status_code == 409


def test_first_in_queue_gets_freed_time_then_next_after_decline(aliya, dana, mis):
    mis.taken.update({EARLY, LATER_EARLY})
    assert join(aliya).json()["status"] == "waiting"
    assert join(dana, dana.visit_id, key="d-w1").json()["status"] == "waiting"
    mis.taken.discard(EARLY)
    (dana_entry,) = dana.get(URL).json()
    assert dana_entry["status"] == "waiting"
    (aliya_entry,) = aliya.get(URL).json()
    assert aliya_entry["offer"]["slot_id"] == EARLY
    declined = aliya.post(f"{URL}/offers/{aliya_entry['offer']['id']}/decline")
    assert declined.json()["status"] == "waiting" and declined.json()["offer"] is None
    (dana_entry,) = dana.get(URL).json()
    assert dana_entry["offer"]["slot_id"] == EARLY
    assert aliya.get(URL).json()[0]["status"] == "waiting"


def test_expired_offer_goes_to_next(aliya, dana, mis, clock):
    mis.taken.add(LATER_EARLY)
    offer = join(aliya).json()["offer"]
    join(dana, dana.visit_id, key="d-w1")
    clock.now += timedelta(minutes=30)
    (dana_entry,) = dana.get(URL).json()
    assert dana_entry["offer"]["slot_id"] == EARLY
    late = aliya.post(f"{URL}/offers/{offer['id']}/accept", headers={"Idempotency-Key": "a1"})
    assert late.status_code == 409 and code(late) == "state_conflict"
    assert next(b for b in mis.bookings if b.id == VISIT).slot.id == "s-arai-1219-1000"


def test_other_patient_clinic_and_branch_do_not_see_entry(aliya, dana):
    entry = join(aliya).json()
    assert join(dana, VISIT, key="x").status_code in (403, 404)
    assert dana.get(URL).json() == []
    offer = f"{URL}/offers/{entry['offer']['id']}"
    assert dana.post(f"{offer}/accept", headers={"Idempotency-Key": "x"}).status_code == 404
    assert dana.post(f"{offer}/decline").status_code == 404
    assert dana.delete(f"{URL}/{entry['id']}").status_code == 404
    north = {"X-Branch-Id": "arai-north"}
    assert aliya.get(URL, headers=north).json() == []
    samal = {"X-Clinic-Id": "samal", "X-Branch-Id": "samal-main"}
    assert aliya.get(URL, headers=samal).json() == []


def test_leave_frees_offer_for_next(aliya, dana, mis):
    mis.taken.add(LATER_EARLY)
    entry = join(aliya).json()
    join(dana, dana.visit_id, key="d-w1")
    assert aliya.delete(f"{URL}/{entry['id']}").status_code == 204
    assert aliya.get(URL).json() == []
    assert dana.get(URL).json()[0]["offer"]["slot_id"] == EARLY


def test_cancelled_visit_closes_entry(aliya, mis):
    mis.taken.update({EARLY, LATER_EARLY})
    join(aliya)
    cancelled = aliya.post(f"patient/visits/{VISIT}/cancel", headers={"Idempotency-Key": "c1"})
    assert cancelled.status_code == 200
    assert aliya.get(URL).json()[0]["status"] == "closed"


def test_requires_session_and_booking_right(aliya, mis):
    with TestClient(app, base_url="http://testserver/api/v1/") as anonymous:
        assert anonymous.get(URL, headers=ARAI).status_code == 401
    mis.grants["aliya"]["patient"]["arai-center"] = ("visits",)
    assert aliya.get(URL).status_code == 403


def test_retry_after_expiry_asks_mis_by_key_first(aliya, mis, clock, monkeypatch):
    offer = join(aliya).json()["offer"]
    original = mis.reschedule_visit

    async def lost(*args, **kwargs):
        await original(*args, **kwargs)
        raise UnavailableError

    monkeypatch.setattr(mis, "reschedule_visit", lost)
    find = mis.find_visit_operation
    monkeypatch.setattr(mis, "find_visit_operation", _never_found(mis))
    accept = f"{URL}/offers/{offer['id']}/accept"
    assert aliya.post(accept, headers={"Idempotency-Key": "a1"}).status_code == 503
    monkeypatch.setattr(mis, "reschedule_visit", original)
    monkeypatch.setattr(mis, "find_visit_operation", find)
    clock.now += timedelta(hours=1)
    retried = aliya.post(accept, headers={"Idempotency-Key": "a1"})
    assert retried.status_code == 200 and retried.json()["slot"]["id"] == EARLY
    assert [b.slot.id for b in mis.bookings if b.id == VISIT] == [EARLY]


def _never_found(mis):
    async def lookup(*args, **kwargs):
        raise UnavailableError

    return lookup


def test_accept_after_visit_moved_elsewhere_is_refused(aliya, mis):
    offer = join(aliya).json()["offer"]
    moved = aliya.post(
        f"patient/visits/{VISIT}/reschedule",
        json={"slot_id": LATER_EARLY},
        headers={"Idempotency-Key": "r1"},
    )
    assert moved.status_code == 200
    late = aliya.post(f"{URL}/offers/{offer['id']}/accept", headers={"Idempotency-Key": "a1"})
    assert late.status_code == 409 and code(late) == "state_conflict"
    assert next(b for b in mis.bookings if b.id == VISIT).slot.id == LATER_EARLY
