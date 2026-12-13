"""Этап 6. Подготовка к визиту, вопросы врачу, самооценка и пересказ назначения."""

from tests.unit import test_follow_up as follow_up
from tests.unit.test_follow_up import TASK, VISIT, send

# Общие фикстуры сопровождения: отдельная демо-МИС и сессии пациента и врача.
api, doctor, mis = follow_up.api, follow_up.doctor, follow_up.mis

UPCOMING = "visit-s-arai-1219-1000"


def support(api, visit=UPCOMING, headers=None, prefix="patient"):
    response = api.get(f"{prefix}/visits/{visit}/support", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def test_preparation_checklist(api):
    view = support(api)
    assert [i["id"] for i in view["instructions"]] == ["reports"] and view["ready"] is False
    assert view["delay_minutes"] is None  # визит не сегодня — оценку не придумываем
    path = f"patient/visits/{UPCOMING}/support"
    send(api, path, {"action": "preparation", "checked": ["unknown"]}, status=422)
    assert send(api, path, {"action": "preparation", "checked": ["reports"]})["ready"] is True


def test_question_once_and_answer_by_doctor_only(api, doctor):
    path = f"visits/{UPCOMING}/support"
    ask = {"action": "ask", "text": "Нужно ли приходить натощак?"}
    first = send(api, "patient/" + path, ask, token="ask")
    assert send(api, "patient/" + path, ask, token="ask") == first
    send(api, "patient/" + path, ask | {"text": "Другой вопрос"}, token="ask", status=422)
    (question,) = first["questions"]
    assert not question["answered"]

    answer = {"action": "answer", "question_id": question["id"], "text": "Да, утром натощак."}
    send(api, "patient/" + path, answer, status=403)
    send(api, "doctor/" + path, ask, doctor, status=403)
    view = send(api, "doctor/" + path, answer, doctor)
    assert view["questions"][0]["answer"] == "Да, утром натощак."
    send(api, "doctor/" + path, answer, doctor, status=409)
    assert support(api)["questions"][0]["answered"] is True


def test_wellness_survey_and_closed_visit(api):
    path = f"patient/visits/{UPCOMING}/support"
    view = send(api, path, {"action": "wellness", "wellbeing": 6, "activity": 4})
    assert (view["survey"]["wellbeing"], view["survey"]["activity"]) == (6, 4)
    assert view["previous_visit_id"] == "visit-past-s-arai-1216-1500"
    send(api, path, {"action": "wellness", "wellbeing": 11, "activity": 4}, status=422)
    send(api, f"patient/visits/{VISIT}/support", {"action": "ask", "text": "?"}, status=409)


def test_teach_back_waits_for_doctor(api, doctor):
    path = f"visits/{VISIT}/support"
    explain = {"action": "explain", "task_id": TASK, "text": "Сдать анализ крови до 22 декабря."}
    view = send(api, "patient/" + path, explain)
    (item,) = view["explanations"]
    assert item["needs_review"] and item["prescription"] == "Контрольный анализ крови."
    send(api, "patient/" + path, explain, status=409)
    reply = {"action": "clarify", "explanation_id": item["id"], "text": "Верно, натощак."}
    send(api, "patient/" + path, reply, status=403)
    done = send(api, "doctor/" + path, reply, doctor)
    assert done["explanations"][0]["reply"] == "Верно, натощак."
    assert not support(api, VISIT)["explanations"][0]["needs_review"]


def test_only_participants_of_the_visit(api, doctor, mis):
    assert api.get("patient/visits/visit-unknown/support").status_code == 404
    assert api.get(f"patient/visits/{UPCOMING}/support", headers=doctor).status_code == 403
    mis.grants["dana"]["doctor"]["arai-center"] = ("schedule",)
    assert api.get(f"doctor/visits/{UPCOMING}/support", headers=doctor).status_code == 403


def test_deadline_conflict_never_modifies_task(api, mis):
    task = mis.care.tasks[TASK]
    before = task.prescription.due_date
    body = {
        "action": "explain",
        "task_id": TASK,
        "text": "Сдать 25 декабря",
        "expected_version": task.version,
    }
    path = f"patient/visits/{VISIT}/support"
    send(api, path, body | {"expected_version": 99}, status=409)
    response = send(api, path, body)
    assert response["explanations"][0]["deadline_check"] == "different"
    assert task.prescription.due_date == before and task.marked_at is None


def test_due_day_ru_kk():
    from datetime import date

    from app.domain.visit_support import check_deadline

    due = date(2026, 12, 23)
    assert check_deadline("до 23 декабря", due) == "matches"
    assert check_deadline("25 желтоқсанға дейін", due) == "different"
    assert check_deadline("23.12.2027", due) == "different"
    assert check_deadline("22 или 23 декабря", due) == "unclear"
    assert check_deadline("не помню", due) == "unclear"


def test_defer_question_and_edit_list(api, doctor):
    path = f"visits/{UPCOMING}/support"
    for text in ("Один", "Два"):
        view = send(api, "patient/" + path, {"action": "ask", "text": text})
    first, second = view["questions"]
    cmd = {
        "action": "organize",
        "question_id": second["id"],
        "operation": "primary",
        "expected_version": view["questions_version"],
    }
    view = send(api, "patient/" + path, cmd)
    assert view["questions"][0]["primary"]
    send(api, "patient/" + path, cmd, status=409)
    cmd = {
        "action": "answer",
        "question_id": first["id"],
        "text": "Уточню",
        "outcome": "later",
        "hours": 24,
    }
    view = send(api, "doctor/" + path, cmd, doctor, token="later")
    assert send(api, "doctor/" + path, cmd, doctor, token="later") == view
    assert view["questions"][1]["due_at"] and view["questions"][1]["responsible"] == "dana"
    assert not view["questions"][1]["answered"]


def test_preparation_revision_and_help(api, mis):
    path = f"patient/visits/{UPCOMING}/support"
    view = support(api)
    cmd = {
        "action": "preparation",
        "checked": [],
        "response": "help",
        "revision": view["preparation_revision"],
    }
    assert send(api, path, cmd)["preparation_response"] == "help"
    mis.support.instructions["arai-center", "arai-therapist"][0].version += 1
    send(api, path, cmd, status=409)
    assert support(api)["preparation_response"] is None


def test_doctor_estimate_expires_and_releases(mis):
    from dataclasses import replace
    from datetime import timedelta

    b = next(v for v in mis.bookings if v.id == UPCOMING)
    now = b.slot.start - timedelta(minutes=5)
    prev = replace(
        b,
        id="previous",
        slot=replace(b.slot, start=now - timedelta(minutes=5)),
        status="in_progress",
    )
    store = mis.support
    store.events[prev.id] = {
        "in_progress": prev.slot.start,
        "estimate": b.slot.start + timedelta(minutes=20),
        "estimated_at": now,
    }
    assert store.delay(b, [prev, b], now) == (20, now)
    assert store.delay(b, [prev, b], now + timedelta(hours=2)) == (None, None)
    store.events[prev.id]["completed"] = now
    assert store.delay(b, [replace(prev, status="completed"), b], now) == (0, now)


def test_short_form_respects_its_scale(api):
    path = f"patient/visits/{UPCOMING}/support"
    short = {"action": "wellness", "form_version": 2, "wellbeing": 5, "activity": 4}
    survey = send(api, path, short)["survey"]
    assert survey["maximum"] == 5 and survey["form_version"] == 2
    send(api, path, short | {"activity": 6}, status=422)


def test_voice_explanation_is_only_a_draft_for_the_patient(api, doctor, monkeypatch):
    from app.api.routes import voice as routes
    from app.core.config import Settings
    from app.domain.voice import Segment
    from app.main import app

    class Whisper:
        calls = 0

        async def transcribe(self, media_type, data, language):
            Whisper.calls += 1
            assert language == "kk"
            return [Segment(start=0, end=3, text=" Қан тапсыру 25 желтоқсан ")]

    m4a = b"\x00\x00\x00\x18ftypM4A \x00\x00\x00\x00M4A isom" + b"\x00" * 16
    path = f"patient/visits/{VISIT}/support/transcription"

    def post(query, headers=None, status=200):
        response = api.post(f"{path}?{query}", content=m4a, headers=headers)
        assert response.status_code == status, response.text
        return response.json()

    app.dependency_overrides[routes.voice_transcriber] = Whisper
    try:
        # Без разрешения внешней обработки и без согласия пациента — ничего не уходит провайдеру.
        post("consent=true&language=kk", status=403)
        monkeypatch.setattr(
            routes, "get_settings", lambda: Settings(allow_external_medical_ai=True)
        )
        post("consent=false&language=kk", status=403)
        post("consent=true&language=kk", doctor, status=403)
        assert Whisper.calls == 0
        assert post("consent=true&language=kk") == "Қан тапсыру 25 желтоқсан"
    finally:
        app.dependency_overrides.clear()
    # Расшифровка не отправлена врачу: пересказов в визите нет до «explain».
    assert support(api, VISIT)["explanations"] == []
    app.dependency_overrides[routes.voice_transcriber] = lambda: None
    try:
        assert post("consent=true&language=ru", status=503)["error"]["code"] == "ai_unavailable"
    finally:
        app.dependency_overrides.clear()
