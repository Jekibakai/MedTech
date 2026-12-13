"""Панель Angime (ТЗ v3, стр. 15–17): очередь, черновик, ответ сотрудника, режимы и отчёт."""

from datetime import datetime, timedelta

import pytest

from app.domain.angime_inbox import Inbox, VersionConflict, wishes
from app.integrations.mydoc.fake.store import ALMATY
from app.main import app
from app.services import angime
from tests.unit.ai import test_chat_api as chat
from tests.web_support import browser

NOW = datetime(2026, 12, 16, 10, 40, tzinfo=ALMATY)
QUEUE = "/clinic/angime/dialogs"


def say(box, text, patient="aliya", at=NOW, branch="arai-center"):
    return box.patient_message("arai", branch, patient, "Алия Н.", "ru", text, at)


def test_wishes_are_organisational_and_draft_offers_waitlist():
    box = Inbox()
    d = say(box, "Записана на 19 декабря, хочу перенести на 16 декабря утром к терапевту")
    assert wishes(d) == ["19 декабря", "16 декабря", "терапевту", "утро", "перенос"]
    box.hand_off(d, "patient_request")
    assert d.mode == "manual" and d.waiting
    assert "лист ожидания" in d.draft and d.draft_source == "template"
    # Черновик не утверждает ни врача, ни цену, ни время — их сверяет сотрудник.
    assert "₸" not in d.draft and "Дана" not in d.draft


def test_staff_reply_checks_version_and_counts_in_report():
    box = Inbox()
    d = say(box, "Нужен терапевт")
    box.ai_reply(d, "Есть 16.12 в 10:30", NOW + timedelta(seconds=30), ["slot-1"])
    with pytest.raises(VersionConflict):
        box.staff_reply(d, "Здравствуйте", d.version - 1, NOW)
    box.staff_reply(d, "Здравствуйте", d.version, NOW + timedelta(minutes=2))
    other = say(box, "Где вы находитесь?", patient="nurlan")
    box.booked("arai", "arai-center", "aliya", "slot-1", "visit-1")
    with pytest.raises(VersionConflict):
        # «Записан» ставит только подтверждение МИС.
        box.close(other, "booked", other.version)
    report = box.report("arai", "arai-center", freed=5, refilled=3)
    assert (report.dialogs, report.first_response_seconds) == (2, 30)
    assert (report.booked_share, report.staff_share, report.refilled_share) == (0.5, 0.5, 0.6)


def test_registrar_answers_handoff_from_queue():
    with browser() as api:
        box = angime.inbox_of(api.workspace.gateway.state)
        box.reset()
        angime.seed(box)
        foreign = say(box, "Здравствуйте", patient="nurlan", branch="arai-east")
        assert api.get(QUEUE).status_code == 403  # пациент
        registrar = api.as_user("registrar")
        (row,) = registrar.get(QUEUE).json()
        assert row["waiting_staff"] and row["has_draft"] and row["mode"] == "manual"
        assert registrar.get(f"{QUEUE}/{foreign.id}").status_code == 404
        d = registrar.get(f"{QUEUE}/{row['id']}").json()
        assert "16 декабря" in d["wishes"] and "лист ожидания" in d["draft"]
        stale = {"text": "Добавлю вас в лист ожидания.", "expected_version": d["version"] - 1}
        assert registrar.post(f"{QUEUE}/{row['id']}/reply", json=stale).status_code == 409
        sent = registrar.post(
            f"{QUEUE}/{row['id']}/reply", json=stale | {"expected_version": d["version"]}
        ).json()
        assert sent["messages"][-1]["sender_type"] == "admin" and sent["draft"] is None
        closed = registrar.post(
            f"{QUEUE}/{row['id']}/close",
            json={"outcome": "waitlist", "expected_version": sent["version"]},
        ).json()
        assert closed["closed"] and closed["outcome"] == "waitlist"
        report = registrar.get("/clinic/angime/report").json()
        assert report["dialogs"] == 1 and report["staff_share"] == 1.0
        manager = api.as_user("manager")
        assert manager.get(QUEUE).status_code == 403
        assert manager.post("/clinic/angime/settings", json={"mode": "review"}).json()["mode"] == (
            "review"
        )
        assert say(box, "Новый вопрос", patient="dina").mode == "review"


# --- мобильный чат ↔ очередь ------------------------------------------------------------

mis, provider, api = chat.mis, chat.provider, chat.api


def offer_steps(provider):
    from app.ai.providers.fake import Call, Say

    provider.steps = [
        Call("find_free_slots", chat.SEARCH),
        Call("prepare_booking", {"slot_id": chat.SLOT}),
        Say("«Арай», 10:30, 12 000 ₸. Дана Омарова."),
    ]


def test_review_mode_holds_offers_until_staff_checks(api, provider, mis):
    box = angime.inbox_of(app.state)
    box.defaults[("arai", "arai-center")] = "review"
    offer_steps(provider)
    answer = api.post("chat", json=chat.ask()).json()
    assert answer["offers"] == [] and "администратор" in answer["reply"]
    (dialog,) = box.queue("arai", "arai-center")
    assert dialog.draft_source == "ai" and "10:30" in dialog.draft
    assert any("10:30" in f.value and "12000" in f.value for f in dialog.facts)
    assert api.get("chat/inbox").json() == {"mode": "review", "messages": []}
    box.staff_reply(dialog, "Проверила: 16.12 в 10:30 свободно.", dialog.version, NOW)
    inbox = api.get("chat/inbox").json()
    assert [m["text"] for m in inbox["messages"]] == ["Проверила: 16.12 в 10:30 свободно."]


def test_manual_mode_pauses_ai_and_booking_closes_the_loop(api, provider, mis):
    box = angime.inbox_of(app.state)
    offer_steps(provider)
    assert api.post("chat", json=chat.ask()).json()["offers"]
    (dialog,) = box.queue("arai", "arai-center")
    booked = api.post(
        "patient/bookings/confirm",
        headers={"Idempotency-Key": "angime-1"},
        json={"slot_id": chat.SLOT},
    )
    assert booked.status_code == 200, booked.text
    assert dialog.booking_id == booked.json()["id"] and dialog.outcome == "booked"
    box.set_mode(dialog, "manual", dialog.version)
    calls = len(provider.requests)
    paused = api.post("chat", json=chat.ask("Ещё вопрос")).json()
    assert paused["handoff_reason"] == "manual" and len(provider.requests) == calls


def test_request_for_human_hands_off_with_template_draft(api, provider):
    reply = api.post("chat", json=chat.ask("Позовите администратора, хочу перенести запись"))
    assert reply.json()["handoff_reason"] == "patient_request"
    (dialog,) = angime.inbox_of(app.state).queue("arai", "arai-center")
    assert dialog.mode == "manual" and dialog.draft_source == "template"
    assert provider.requests == []
