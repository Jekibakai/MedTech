"""7.2 сквозь шлюз: запрос в чате → вариант → «Подтвердить запись» → расписание врача (стр. 14).

МИС — демо, модель — сценарий. Чат только предлагает; запись создаёт кнопка пациента.
"""

from dataclasses import replace

import pytest
from fastapi.testclient import TestClient
from starlette.datastructures import State

from app.ai.providers.fake import Call, Say, ScriptedProvider
from app.api.routes.ai import chat_provider
from app.integrations.mydoc.client import UnavailableError
from app.integrations.mydoc.fake import FakeMyDocClient
from app.main import app
from app.services.auth import Sessions
from tests.unit.ai.test_agent import KK, RU, SEARCH
from tests.unit.test_clinics import ARAI, SAMAL, login

ARAI_SLOT = "s-arai-1216-1030"
SAMAL_SLOT = "s-samal-1216-1130"
CONFIRM = "patient/bookings/confirm"
STATUS = "patient/bookings/status"
KEY = {"Idempotency-Key": "chat-booking-1"}


@pytest.fixture
def mis(monkeypatch):
    client = FakeMyDocClient.with_visits()
    monkeypatch.setattr(app, "state", State({"mydoc": client, "sessions": Sessions()}))
    return client


@pytest.fixture
def provider(monkeypatch):
    value = ScriptedProvider()
    monkeypatch.setitem(app.dependency_overrides, chat_provider, lambda: value)
    return value


@pytest.fixture
def api(mis, provider):
    with TestClient(app, base_url="http://testserver/api/v1/") as client:
        client.headers.update(login(client) | ARAI)
        yield client


def ask(text: str, language: str) -> dict:
    return {"language": language, "messages": [{"sender_type": "patient", "text": text}]}


def offers_for(api, provider, text=RU, language="ru"):
    provider.steps = [
        Call("find_free_slots", SEARCH),
        Call("prepare_booking", {"slot_id": ARAI_SLOT}),
        Call("prepare_booking", {"slot_id": SAMAL_SLOT}),
        Say("Есть два варианта. Выберите время и подтвердите запись."),
    ]
    result = api.post("chat", json=ask(text, language))
    assert result.status_code == 200, result.text
    return {o["clinic_id"]: o for o in result.json()["offers"]}, result.json()["reply"]


@pytest.mark.parametrize(
    ("lang", "text", "call_to_action"),
    [("ru", RU, "подтвердите запись"), ("kk", KK, "жазылуды растаңыз")],
)
def test_chat_offer_is_confirmed_and_lands_in_doctor_schedule(
    api, provider, mis, lang, text, call_to_action
):
    offers, reply = offers_for(api, provider, text, lang)
    arai, samal = offers["arai"], offers["samal"]
    assert (arai["time"], arai["price"], arai["doctor"]) == ("10:30", "12000", "Дана Омарова")
    assert (samal["time"], samal["price"]) == ("11:30", "9000")  # дешевле, стр. 14
    assert "12 000 ₸" in reply and "9 000 ₸" in reply and call_to_action in reply
    assert "create_booking" not in mis.calls  # чат ничего не записывает
    booked_before = len(mis.bookings)

    headers = {"X-Clinic-Id": arai["clinic_id"], "X-Branch-Id": arai["branch_id"], **KEY}
    visit = api.post(CONFIRM, json={"slot_id": arai["slot_id"]}, headers=headers)
    assert visit.status_code == 200, visit.text
    assert len(mis.bookings) == booked_before + 1

    doctor = {**login(api, "doctor"), **ARAI}
    schedule = api.get("doctor/schedule?date=2026-12-16", headers=doctor).json()
    (row,) = [r for r in schedule if r["visit_id"] == visit.json()["id"]]
    assert row["patient_id"] == "aliya"
    assert row["slot"]["start"] == "2026-12-16T10:30:00+05:00"


def test_taken_after_offer_gives_alternatives_and_chat_drops_it(api, provider, mis):
    offers, _ = offers_for(api, provider)
    mis.take(ARAI_SLOT)
    taken = api.post(CONFIRM, json={"slot_id": offers["arai"]["slot_id"]}, headers=KEY)
    assert taken.status_code == 409 and taken.json()["error"]["code"] == "slot_taken"
    alternatives = {s["id"] for s in taken.json()["error"]["alternatives"]}
    assert alternatives and ARAI_SLOT not in alternatives

    calls_before = len(mis.calls)
    again, _ = offers_for(api, provider)  # модель снова просит тот же слот
    assert ARAI_SLOT not in {o["slot_id"] for o in again.values()}
    assert "create_booking" not in mis.calls[calls_before:]  # чат ничего не записывает


@pytest.mark.parametrize("created", [True, False])
def test_lost_answer_asks_status_before_second_visit(api, provider, mis, monkeypatch, created):
    offers, _ = offers_for(api, provider)
    slot = offers["arai"]["slot_id"]
    create = mis.create_booking

    async def lost(**kwargs):
        if created:
            await create(**kwargs)
        raise UnavailableError

    monkeypatch.setattr(mis, "create_booking", lost)
    first = api.post(CONFIRM, json={"slot_id": slot}, headers=KEY)
    monkeypatch.setattr(mis, "create_booking", create)
    if created:
        status = api.get(STATUS, headers=KEY)
        again = api.post(CONFIRM, json={"slot_id": slot}, headers=KEY)
        assert first.status_code == 200
        assert first.json() == status.json() == again.json()
    else:
        assert first.status_code == 503
        assert api.get(STATUS, headers=KEY).status_code == 404
        assert api.post(CONFIRM, json={"slot_id": slot}, headers=KEY).status_code == 200
    assert sum(b.slot.id == slot for b in mis.bookings) == 1


@pytest.mark.parametrize(
    ("lang", "text", "admin"), [("ru", RU, "администратор"), ("kk", KK, "әкімші")]
)
def test_offer_without_price_goes_to_admin_not_to_button(api, provider, mis, lang, text, admin):
    mis.slots = [replace(s, price=None) if s.id == SAMAL_SLOT else s for s in mis.slots]
    offers, reply = offers_for(api, provider, text, lang)
    assert set(offers) == {"arai"}  # без цены кнопки «Подтвердить запись» нет (правило 6)
    assert "12 000 ₸" in reply and admin in reply.lower()
    assert "Самал" in reply and "None" not in reply


def test_no_price_anywhere_is_not_reported_as_changed_schedule(api, provider, mis):
    mis.slots = [replace(s, price=None) for s in mis.slots]
    offers, reply = offers_for(api, provider)
    assert offers == {}
    assert reply.count("цену уточните у администратора") == 2
    assert "подтвердите запись" not in reply


def test_offer_is_confirmed_only_in_its_clinic_and_with_booking_right(api, provider, mis):
    offers, _ = offers_for(api, provider)
    samal = offers["samal"]["slot_id"]
    wrong = api.post(CONFIRM, json={"slot_id": samal}, headers={**ARAI, **KEY})
    assert wrong.status_code == 403
    assert all(b.slot.id != samal for b in mis.bookings)

    mis.grants["aliya"]["patient"]["samal-main"] = ("chat",)
    denied = api.post(CONFIRM, json={"slot_id": samal}, headers={**SAMAL, **KEY})
    assert denied.status_code == 403
    assert all(b.slot.id != samal for b in mis.bookings)
