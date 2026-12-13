"""Правила листа ожидания без МИС и HTTP (6.3)."""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from app.domain import waitlist as w

ALMATY = ZoneInfo("Asia/Almaty")
NOW = datetime(2026, 12, 13, 9, tzinfo=ALMATY)
TTL = timedelta(minutes=30)


def entry(seq: int, *, patient: str = "aliya", doctor: str = "dana", any_doctor: bool = False):
    return w.Entry(
        id=f"e{seq}",
        seq=seq,
        patient_id=patient,
        clinic_id="arai",
        branch_id="arai-center",
        visit_id=f"v{seq}",
        service_id="arai-therapist",
        doctor_id=doctor,
        any_doctor=any_doctor,
        current_start=datetime(2026, 12, 19, 10, tzinfo=ALMATY),
        created_at=NOW,
    )


def slot(slot_id: str = "s16", *, day: int = 16, doctor: str = "dana", branch="arai-center"):
    return w.Candidate(
        slot_id=slot_id,
        clinic_id="arai",
        branch_id=branch,
        service_id="arai-therapist",
        doctor_id=doctor,
        start=datetime(2026, 12, day, 10, 30, tzinfo=ALMATY),
    )


def test_first_in_queue_gets_the_offer_not_the_one_who_found_it():
    later, first = entry(2, patient="dana"), entry(1)
    assert w.pick([later, first], slot()) is first


def test_slot_must_be_earlier_same_branch_service_and_doctor():
    e = entry(1)
    assert not w.matches(e, slot(day=20))
    assert not w.matches(e, slot(day=19))
    assert not w.matches(e, slot(branch="arai-north"))
    assert not w.matches(e, slot(doctor="erlan"))
    assert w.matches(entry(1, any_doctor=True), slot(doctor="erlan"))


def test_one_active_offer_per_slot():
    a, b = entry(1), entry(2, patient="dana")
    w.make_offer(a, slot(), "o1", NOW, TTL)
    assert a.status == "offered"
    assert w.pick([a, b], slot()) is None
    assert w.pick([a, b], slot("s16b")) is b


def test_decline_passes_slot_to_next_and_not_back():
    a, b = entry(1), entry(2, patient="dana")
    w.make_offer(a, slot(), "o1", NOW, TTL)
    w.release(a, "declined")
    assert a.status == "waiting" and a.offer.status == "declined"
    assert w.pick([a, b], slot()) is b


def test_expired_offer_goes_to_next():
    a, b = entry(1), entry(2, patient="dana")
    w.make_offer(a, slot(), "o1", NOW, TTL)
    assert w.expire([a, b], NOW + TTL - timedelta(seconds=1)) == []
    assert w.expire([a, b], NOW + TTL) == [a]
    assert a.offer.status == "expired"
    with pytest.raises(ValueError):
        w.accept(a, NOW + TTL)
    assert w.pick([a, b], slot()) is b


def test_accept_only_active_and_in_time():
    a = entry(1)
    with pytest.raises(ValueError):
        w.accept(a, NOW)
    w.make_offer(a, slot(), "o1", NOW, TTL)
    with pytest.raises(ValueError):
        w.accept(a, NOW + TTL)
    assert w.accept(a, NOW).status == "accepted"
    assert a.status == "accepted"


def test_taken_slot_returns_patient_to_queue():
    a = entry(1)
    w.make_offer(a, slot(), "o1", NOW, TTL)
    w.release(a, "taken")
    assert a.status == "waiting" and "s16" in a.passed


def test_leaving_frees_the_offer():
    a, b = entry(1), entry(2, patient="dana")
    w.make_offer(a, slot(), "o1", NOW, TTL)
    w.close(a, "cancelled")
    assert a.offer.status == "declined"
    assert w.pick([a, b], slot()) is b


def test_offer_requires_waiting_and_match():
    a = entry(1)
    with pytest.raises(ValueError):
        w.make_offer(a, slot(day=20), "o1", NOW, TTL)
    w.make_offer(a, slot(), "o1", NOW, TTL)
    with pytest.raises(ValueError):
        w.make_offer(a, slot("s16b"), "o2", NOW, TTL)
