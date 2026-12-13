"""Проверка кабинетов через HTTP на общей демо-МИС."""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from starlette.datastructures import State

from app.domain.follow_up import ContactPolicy
from app.integrations.mydoc.fake import FakeMyDocClient
from app.main import app
from app.services.auth import Sessions
from tests.unit.test_clinics import ARAI, ARAI_NORTH, SAMAL, login
from tests.unit.test_uploads import PDF, PNG

VISIT = "visit-past-s-arai-1216-1030"
DRAFT = "visit-past-s-arai-1216-1500"
TASK = "task-aliya-lab"
BASE = f"patient/tasks/{TASK}"
SUBMIT = BASE + "/submissions"
CASE = {"visit_id": VISIT, "task_id": TASK, "topic": "change", "text": "Можно изменить назначение?"}


@pytest.fixture
def mis(monkeypatch):
    client = FakeMyDocClient.with_visits()
    monkeypatch.setattr(app, "state", State({"mydoc": client, "sessions": Sessions()}))
    return client


@pytest.fixture
def api(mis):
    with TestClient(app, base_url="http://testserver/api/v1/") as client:
        client.headers.update(login(client) | ARAI)
        yield client


@pytest.fixture
def doctor(api):
    return login(api, "doctor")


def key(value):
    return {"Idempotency-Key": value}


def send(api, path, body=None, headers=None, *, token=None, status=200):
    response = api.post(path, headers=key(token or str(uuid4())) | (headers or {}), json=body)
    assert response.status_code == status, response.text
    return response.json()


def upload(api, body=PDF, headers=None):
    response = api.post(
        "patient/uploads", content=body, headers=key(str(uuid4())) | (headers or {})
    )
    assert response.status_code == 200
    return response.json()["id"]


def test_source_and_completion(api, doctor):
    (task,) = api.get("patient/tasks?day=2026-12-22").json()
    assert task["visit_id"] == VISIT and task["prescription"] == "Контрольный анализ крови."
    assert task["doctor_id"] == "dana" and task["status"] == "active" and task["reviews"] == []
    assert api.get("patient/plans").json() == [{"visit_id": VISIT, "tasks": [task]}]
    assert api.get("patient/plans?visit_id=" + DRAFT).json() == []
    assert api.get("patient/tasks?day=2026-12-01").json() == []
    assert not api.get("patient/tasks", headers=ARAI_NORTH).json()[0]["can_complete"]
    assert api.get("patient/tasks", headers=SAMAL).json() == []
    result = send(api, BASE + "/completion", token="done")
    assert result["task_status"] == "awaiting_result"
    assert send(api, BASE + "/completion", token="done") == result
    (task,) = api.get("doctor/follow-ups", headers=doctor).json()
    assert task["marked_at"] and task["status"] == "awaiting_result"
    assert not api.get("doctor/reviews", headers=doctor).json()


@pytest.mark.parametrize(
    ("reason", "step"),
    [
        ("cost", "compare_prices"),
        ("distance", "branches"),
        ("time", "find_slots"),
        ("external_lab", "submit_result"),
        ("unclear", "ask_doctor"),
        ("change", "request_change"),
    ],
)
def test_barrier(api, mis, reason, step):
    path = BASE + "/barriers"
    outcome = send(api, path, {"reason": reason})
    assert outcome["next_step"] == step
    assert outcome["task_status"] == "active"
    assert api.get("patient/cases").json() == []
    if reason in {"cost", "distance", "time"}:
        (option,) = outcome["options"]
        assert option["price"] == "4500" and option["slot_ids"] == [
            "s-arai-1222-0900",
            "s-arai-1222-1400",
            "s-arai-1222-1530",
        ]
        for slot_id in option["slot_ids"]:
            mis.take(slot_id)
        assert send(api, path, {"reason": reason})["next_step"] == "contact_clinic"
    assert api.get("patient/tasks").json()[0]["barrier"] == reason


def test_result_history_and_ambiguous_network(api, doctor, mis):
    body = {"document_id": upload(api), "text": "Подойдёт ли этот результат?"}
    mis.faults["apply_care"] = "lost_response"
    first = send(api, SUBMIT, body, token="report")
    assert send(api, SUBMIT, body, token="report") == first
    mis.faults.clear()
    assert api.get("patient/operations/status", headers=key("report")).json() == first
    send(api, SUBMIT, dict(body, text="Другое"), token="report", status=422)
    send(api, SUBMIT, body, status=409)
    (queued,) = api.get("doctor/reviews", headers=doctor).json()
    assert queued["patient_id"] == "aliya" and not queued["reminders_active"]
    (review,) = queued["reviews"]
    case_id = first["case_id"]
    assert review["case_id"] == case_id and review["decision"] is None
    assert (
        api.get(
            f"doctor/patients/aliya/documents/{body['document_id']}/download", headers=doctor
        ).content
        == PDF
    )
    decision = f"doctor/reviews/{review['id']}/decision"
    send(api, decision, {"decision": "clarification"}, doctor, status=422)
    send(
        api, decision, {"decision": "clarification", "comment": "Пришлите вторую страницу"}, doctor
    )
    (task,) = api.get("patient/tasks").json()
    assert task["status"] == "clarification" and task["can_submit"]
    send(api, SUBMIT, body, status=409)
    second = send(api, SUBMIT, {"document_id": upload(api, PNG)})
    assert second["case_id"] == case_id and second["review_id"] != first["review_id"]
    send(api, decision, {"decision": "accepted"}, doctor, status=409)
    path = f"doctor/reviews/{second['review_id']}/decision"
    result = send(
        api, path, {"decision": "accepted", "comment": "Получено"}, doctor, token="verified"
    )
    assert result["task_status"] == "completed"
    assert api.get("doctor/operations/status", headers=doctor | key("verified")).json() == result
    assert api.get("doctor/reviews", headers=doctor).json() == []
    assert send(api, SUBMIT, body, token="report") == first
    (task,) = api.get("patient/tasks").json()
    assert task["queue"] == "completed" and not task["reminders_active"]
    old, new = task["reviews"]
    assert (
        old["decision"] == "clarification" and new["reviewer_id"] == "dana" and new["reviewed_at"]
    )
    messages = api.get(f"patient/cases/{case_id}/messages").json()["items"]
    assert [m["event"] for m in messages] == ["submission", "decision", "submission", "decision"]
    assert messages[-1]["text"] == "Получено"


def test_chat_status_cursor_and_unread(api, doctor, mis):
    case = send(api, "patient/cases", CASE, token="open")
    assert send(api, "patient/cases", CASE, token="open") == case
    send(api, "patient/cases", CASE, status=409)
    path = "cases/" + case["case_id"]
    actions = f"doctor/{path}/actions"
    (row,) = api.get("doctor/cases?status=new", headers=doctor).json()
    assert row["unread"] == 1 and row["can_open_chart"] and row["prescription_version"] == 1
    assert row["expected_reply_at"].startswith("2026-12-13T17:00")
    send(api, f"doctor/{path}/read", {"through": 2}, doctor, status=422)
    send(api, f"doctor/{path}/read", {"through": 1}, doctor)
    assert api.get("doctor/" + path, headers=doctor).json()["unread"] == 0
    send(api, actions, {"action": "take", "version": 1}, doctor)
    send(api, actions, {"action": "resolve", "version": 1}, doctor, status=409)
    send(
        api,
        actions,
        {"action": "request_documents", "text": "Нужен документ", "version": 2},
        doctor,
    )
    assert api.get("patient/" + path).json()["status"] == "waiting_patient"
    send(api, "patient/" + path + "/messages", {"document_ids": [upload(api)]})
    send(api, "doctor/" + path + "/messages", {"text": "Спасибо"}, doctor)
    before = list(mis.bookings)
    send(
        api,
        actions,
        {"action": "suggest_visit", "service_id": "samal-lab", "version": 5},
        doctor,
        status=422,
    )
    send(
        api,
        actions,
        {"action": "suggest_visit", "service_id": "arai-therapist", "version": 5},
        doctor,
    )
    assert mis.bookings == before and api.get("patient/tasks").json()[0]["status"] == "active"
    page = api.get(f"patient/{path}/messages?limit=3").json()
    assert page["next_after"] == 3 and len(page["items"]) == 3
    tail = api.get(f"patient/{path}/messages?after=3").json()
    assert tail["next_after"] is None and tail["items"][-1]["service_id"] == "arai-therapist"
    send(api, actions, {"action": "resolve", "version": 6}, doctor)
    send(api, f"patient/{path}/messages", {"text": "Ещё вопрос"}, status=409)
    assert not api.get("patient/" + path).json()["can_reply"]


def test_closing_does_not_accept_and_only_one_decision_wins(api, doctor):
    row = send(api, SUBMIT, {"document_id": upload(api)})
    send(api, f"doctor/cases/{row['case_id']}/actions", {"action": "resolve", "version": 1}, doctor)
    assert len(api.get("doctor/reviews", headers=doctor).json()) == 1

    def decide(i):
        return api.post(
            f"doctor/reviews/{row['review_id']}/decision",
            headers=doctor | key(str(i)),
            json={"decision": "accepted"},
        ).status_code

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(decide, [1, 2])) == [200, 409]
    (task,) = api.get("patient/tasks").json()
    assert task["status"] == "completed" and len(task["reviews"]) == 1
    assert api.get(f"patient/cases/{row['case_id']}").json()["status"] == "resolved"


def test_contact_from_analysis_and_access(api, doctor, mis):
    analysis = next(
        a for a in api.get("patient/analyses").json() if a["branch_id"] == "arai-center"
    )
    url = "patient/contact-options"
    contacts = api.get(url, params={"analysis_id": analysis["id"]}).json()
    assert VISIT in [c["visit_id"] for c in contacts] and all(
        c["doctor_id"] == "dana" for c in contacts
    )
    (contact,) = api.get(url, params={"task_id": TASK}).json()
    assert contact["warning"] and contact["free"] and contact["available"]
    assert api.get(url, params={"visit_id": DRAFT, "task_id": TASK}).status_code == 422
    assert (
        api.get(url, params={"analysis_id": analysis["id"]}, headers=ARAI_NORTH).status_code == 403
    )
    data = {"analysis_id": analysis["id"], "topic": "result", "text": "Мой вопрос"}
    send(api, "patient/cases", data, status=422)
    send(api, "patient/cases", dict(data, visit_id="visit-s-arai-1219-1000"), status=403)
    send(api, "patient/cases", dict(data, visit_id=VISIT, doctor_id="erlan"), status=422)
    record = send(api, "patient/cases", dict(data, visit_id=VISIT), token="new")
    case = "cases/" + record["case_id"]
    assert api.get("doctor/" + case, headers=doctor).json()["analysis_id"] == analysis["id"]
    for headers in (doctor, doctor | {"X-Role": "patient"}, SAMAL, ARAI_NORTH):
        assert api.get("patient/" + case, headers=headers).status_code == 403
        assert api.get("patient/" + case + "/messages", headers=headers).status_code == 403
    assert api.get("doctor/" + case).status_code == 403
    assert api.get("patient/operations/status", headers=ARAI_NORTH | key("new")).status_code == 403
    assert api.get("doctor/operations/status", headers=doctor | key("new")).status_code == 404
    mis.grants["dana"]["doctor"]["arai-center"] = ("messages", "care")
    assert api.get("doctor/" + case, headers=doctor).status_code == 403


def test_other_doctor_and_revoked_access(api, doctor, mis):
    report = send(api, SUBMIT, {"document_id": upload(api)}, token="report")
    case = "cases/" + report["case_id"]
    # Те же полномочия в филиале не дают доступа к чужому пациенту.
    mis.grants["another"] = {"doctor": mis.grants["dana"]["doctor"].copy()}
    token = app.state.sessions.issue("another").access_token
    other = doctor | {"Authorization": "Bearer " + token}
    assert api.get("doctor/reviews", headers=other).json() == []
    assert api.get("doctor/" + case, headers=other).status_code == 403
    decision = f"doctor/reviews/{report['review_id']}/decision"
    send(api, decision, {"decision": "accepted"}, other, status=403)
    mis.grants["dana"]["doctor"]["arai-center"] = ("messages", "chart")
    assert api.get("doctor/reviews", headers=doctor).status_code == 403
    send(api, decision, {"decision": "accepted"}, doctor, status=403)
    mis.grants["aliya"]["patient"]["arai-center"] = ("messages", "care")
    assert api.get("patient/operations/status", headers=key("report")).status_code == 403
    assert api.get(f"patient/{case}/messages").status_code == 403
    assert api.get("patient/tasks", headers=ARAI_NORTH).json()[0]["reviews"] == []


def test_file_scope_atomic_failures(api, doctor, mis):
    for headers in (SAMAL, ARAI_NORTH, doctor | {"X-Role": "patient"}):
        file_id = upload(api, headers=headers)
        send(api, SUBMIT, {"document_id": file_id}, status=403)
        send(api, "patient/cases", dict(CASE, document_ids=[file_id]), status=403)
    send(api, SUBMIT, {"document_id": "protocol-" + VISIT}, status=403)
    assert not mis.care.cases and not mis.care.tasks[TASK].reviews
    assert api.get("doctor/reviews", headers=doctor).json() == []


def test_windows_queue_and_late_review(api, doctor, mis):
    mis.now += timedelta(days=8)
    assert api.get("doctor/follow-ups?queue=due_soon", headers=doctor).json()[0]["days_left"] == 2
    mis.now += timedelta(days=2)
    (contact,) = api.get("patient/contact-options?task_id=" + TASK).json()
    assert contact["reason"] == "expired"
    send(api, "patient/cases", CASE, status=403)
    report = send(api, SUBMIT, {"document_id": upload(api)})
    assert report["case_id"] is None
    mis.now += timedelta(days=1)
    assert api.get("doctor/follow-ups?queue=overdue", headers=doctor).json() == []
    assert api.get("doctor/reviews", headers=doctor).json()[0]["days_left"] == -1
    send(api, f"doctor/reviews/{report['review_id']}/decision", {"decision": "accepted"}, doctor)
    assert api.get("patient/tasks").json()[0]["reviews"][0]["reviewer_id"] == "dana"


def test_paused_and_overdue(api, doctor, mis):
    mis.care.policies["arai-center"] = ContactPolicy(accepting_new=False)
    send(api, "patient/cases", CASE, status=403)
    result = send(api, BASE + "/barriers", {"reason": "change"})
    assert result["next_step"] == "contact_clinic"
    mis.now += timedelta(days=11)
    (task,) = api.get("doctor/follow-ups?queue=overdue", headers=doctor).json()
    assert task["days_left"] == -1
    send(api, SUBMIT, {"document_id": upload(api)}, status=403)


def test_requested_file_exception(api, doctor, mis):
    case_id = send(api, "patient/cases", CASE)["case_id"]
    send(
        api,
        f"doctor/cases/{case_id}/actions",
        {"action": "request_documents", "text": "Дополните документ", "version": 1},
        doctor,
    )
    mis.now += timedelta(days=8)
    path = f"patient/cases/{case_id}/messages"
    file = {"document_ids": [upload(api)]}
    send(api, path, file, status=403)
    mis.care.policies["arai-center"] = ContactPolicy(allow_requested_files_after_expiry=True)
    send(api, path, {"text": "Вопрос"}, status=403)
    send(api, path, file)
    send(api, path, file, status=403)


def test_track_only_published_and_revision(api, doctor, mis):
    path = f"doctor/visits/{DRAFT}"
    task = {
        "prescription": "Контрольный анализ крови.",
        "due_date": "2026-12-23",
        "requires_result": False,
    }
    send(api, path + "/tasks", task, doctor, status=409)
    send(api, path + "/protocol/publish", None, doctor)
    send(api, path + "/tasks", dict(task, prescription="Другое"), doctor, status=422)
    result = send(api, path + "/tasks", task, doctor, token="track")
    send(api, path + "/tasks", task, doctor, status=409)
    task_path = f"patient/tasks/{result['task_id']}/completion"
    assert send(api, task_path)["task_status"] == "completed"
    assert len(api.get("patient/plans").json()) == 2
    editor = {"template_id": "therapist", "fields": {"complaints": "Текст", "conclusion": "Осмотр"}}
    assert api.put(path + "/protocol", headers=doctor | key("edit"), json=editor).status_code == 200
    assert len(api.get("patient/plans").json()) == 1
    send(api, path + "/protocol/publish", None, doctor)
    assert len(api.get("patient/plans").json()) == 1
    send(api, task_path, status=409)


def test_no_write_until_status_known(api, mis):
    mis.faults["care_status"] = "timeout"
    send(api, "patient/cases", CASE, token="unknown", status=503)
    assert "apply_care" not in mis.calls
    mis.faults = {"apply_care": "timeout"}
    send(api, "patient/cases", CASE, token="unknown", status=503)
    assert api.get("patient/operations/status", headers=key("unknown")).status_code == 404
    mis.faults.clear()
    send(api, "patient/cases", CASE, token="unknown")
    assert len(mis.care.cases) == 1


def test_repeat_visit_is_a_live_patient_hint(api, doctor, mis):
    case_id = send(api, "patient/cases", CASE)["case_id"]
    send(
        api,
        f"doctor/cases/{case_id}/actions",
        {"action": "suggest_visit", "version": 1, "service_id": "arai-therapist"},
        doctor,
    )
    path = f"cases/{case_id}/messages"

    def linked():
        return api.get("patient/" + path).json()["items"][-1]["existing_visit_ids"]

    assert linked() == ["visit-s-arai-1219-1000"]
    assert api.get("doctor/" + path, headers=doctor).json()["items"][-1]["existing_visit_ids"] == []
    send(api, "patient/visits/visit-s-arai-1219-1000/reschedule", {"slot_id": "s-arai-1216-1030"})
    assert linked() == ["visit-s-arai-1219-1000"]
    send(api, "patient/visits/visit-s-arai-1219-1000/cancel")
    assert linked() == []


def test_reassignment_does_not_transfer_private_thread(api, doctor, mis):
    from dataclasses import replace

    case_id = send(api, "patient/cases", CASE)["case_id"]
    mis.bookings = [replace(v, patient_id="dana") if v.id == VISIT else v for v in mis.bookings]
    assert api.get("patient/tasks", headers=doctor | {"X-Role": "patient"}).json() == []
    assert (
        api.get(f"patient/cases/{case_id}", headers=doctor | {"X-Role": "patient"}).status_code
        == 403
    )
    assert api.get("doctor/follow-ups", headers=doctor).json() == []
    assert api.get(f"doctor/cases/{case_id}", headers=doctor).status_code == 403


def test_clarification_exception_for_expired_task(api, doctor, mis):
    report = send(api, SUBMIT, {"document_id": upload(api)})
    mis.now += timedelta(days=12)
    send(
        api,
        f"doctor/reviews/{report['review_id']}/decision",
        {"decision": "clarification", "comment": "Не хватает страницы"},
        doctor,
    )
    assert not api.get("patient/tasks").json()[0]["can_submit"]
    mis.care.policies["arai-center"] = ContactPolicy(allow_requested_files_after_expiry=True)
    assert api.get("patient/tasks").json()[0]["can_submit"]
    correction = send(api, SUBMIT, {"document_id": upload(api, PNG)})
    assert correction["case_id"] == report["case_id"]
    assert not api.get("patient/tasks").json()[0]["can_submit"]


def test_clarification_after_expiry_requires_submission_not_chat_attachment(api, doctor, mis):
    report = send(api, SUBMIT, {"document_id": upload(api)})
    mis.now += timedelta(days=12)
    mis.care.policies["arai-center"] = ContactPolicy(allow_requested_files_after_expiry=True)
    send(
        api,
        f"doctor/reviews/{report['review_id']}/decision",
        {"decision": "clarification", "comment": "Нужен полный отчёт"},
        doctor,
    )
    path = "patient/cases/" + report["case_id"]
    case = api.get(path).json()
    assert not case["can_send_requested_file"] and not case["can_reply"]
    doc_id = upload(api, PNG)
    send(api, path + "/messages", {"document_ids": [doc_id]}, status=403)
    assert api.get("patient/tasks").json()[0]["can_submit"]
    corrected = send(api, SUBMIT, {"document_id": doc_id})
    (pending,) = api.get("doctor/reviews", headers=doctor).json()
    assert pending["reviews"][-1]["id"] == corrected["review_id"]
    assert corrected["case_id"] == report["case_id"]


def test_old_review_and_case_survive_republication_but_do_not_complete_new_task(api, doctor):
    report = send(api, SUBMIT, {"document_id": upload(api)}, token="original")
    path = f"doctor/visits/{VISIT}"
    private = "Неопубликованный текст"
    data = {
        "template_id": "therapist",
        "fields": {
            "complaints": private,
            "conclusion": "Осмотр",
            "prescriptions": "Контрольный анализ крови.",
        },
    }
    assert api.put(path + "/protocol", headers=doctor | key("edit"), json=data).status_code == 200
    assert not api.get("patient/plans").json()
    case = api.get("patient/cases/" + report["case_id"]).json()
    assert case["prescription_current"] is False
    (pending,) = api.get("doctor/reviews", headers=doctor).json()
    assert not pending["is_current"] and pending["version"] == 1
    assert private not in str(pending) and private not in str(case)
    assert api.get("patient/operations/status", headers=key("original")).json() == report
    send(api, path + "/protocol/publish", None, doctor)
    new = send(
        api,
        path + "/tasks",
        {
            "prescription": "Контрольный анализ крови.",
            "due_date": "2026-12-24",
            "requires_result": True,
        },
        doctor,
    )
    send(
        api,
        f"doctor/reviews/{report['review_id']}/decision",
        {"decision": "accepted", "comment": "Проверено"},
        doctor,
    )
    assert not api.get("doctor/reviews", headers=doctor).json()
    (old,) = api.get("doctor/follow-ups?queue=archived", headers=doctor).json()
    assert old["id"] == TASK and old["status"] == "completed"
    (plan,) = api.get("patient/plans").json()
    (current,) = plan["tasks"]
    assert current["version"] == 2 and current["id"] == new["task_id"]
    assert current["status"] == "active" and not current["reviews"]
    assert (
        api.get("patient/cases/" + report["case_id"] + "/messages").json()["items"][-1]["text"]
        == "Проверено"
    )


def test_contact_options_respect_recipient_features(api, mis):
    mis.grants["dana"]["doctor"]["arai-center"] = ("messages",)
    assert api.get("patient/contact-options?visit_id=" + VISIT).json()[0]["available"]
    for params in ({"task_id": TASK}, {"analysis_id": "analysis-" + VISIT}):
        options = api.get("patient/contact-options", params=params).json()
        assert options and all(o["reason"] == "unavailable" for o in options)
    send(api, "patient/cases", CASE, status=403)
    result = send(api, BASE + "/barriers", {"reason": "change"})
    assert result["next_step"] == "contact_clinic"


SCHEDULE = f"doctor/tasks/{TASK}/check-in"
PROMPT = {"text": "Алия, удалось ли записаться на контрольный анализ?"}
PRIVATE_REPLY = {
    "text": "Утром работаю. Могу после обеда. И хочу уточнить у врача, "
    "до какого дня нужно сдать анализ."
}


def test_angime_delivers_once_and_prepares_two_independent_actions(api, doctor, mis):
    from app.integrations.mydoc.fake.check_ins import dispatch_due

    body = dict(PROMPT, day="2026-12-15", at="10:15")
    receipt = send(api, SCHEDULE, body, doctor, token="schedule")
    assert receipt == send(api, SCHEDULE, body, doctor, token="schedule")
    assert receipt["task_id"] == TASK and not receipt["case_id"]
    assert not api.get("patient/tasks").json()[0]["check_in"]
    assert not api.get("patient/cases").json()
    scheduled = api.get("doctor/follow-ups", headers=doctor).json()[0]["check_in"]
    assert scheduled["scheduled_at"] == "2026-12-15T10:15:00+05:00"
    mis.now = (mis.now + timedelta(days=3)).replace(hour=10, minute=14)
    dispatch_due(mis)
    assert not mis.care.cases
    mis.now += timedelta(minutes=1)
    dispatch_due(mis)
    dispatch_due(mis)
    assert len(mis.care.cases) == 1
    (case,) = api.get("patient/cases").json()
    case_id = case["id"]
    path = "patient/cases/" + case_id
    assert case["unread"] == 1 and case["task_id"] == TASK
    assert not api.get("doctor/cases", headers=doctor).json()[0]["unread"]
    (message,) = api.get(path + "/messages").json()["items"]
    assert message["author"] == "angime" and message["text"] == PROMPT["text"]
    before = list(mis.bookings)
    send(api, path + "/check-in", PRIVATE_REPLY, SAMAL, status=403)
    send(api, path + "/check-in", PRIVATE_REPLY, ARAI_NORTH, status=403)
    send(api, path + "/check-in", PRIVATE_REPLY, token="answer")
    send(api, path + "/check-in", PRIVATE_REPLY, token="answer")
    send(api, path + "/check-in", PRIVATE_REPLY, status=409)
    prepared = api.get(path).json()["check_in"]
    assert prepared["preference"] == "afternoon"
    assert prepared["draft"] == "До какого дня нужно сдать анализ?"
    assert prepared["reply"] == PRIVATE_REPLY["text"]
    assert mis.bookings == before
    assert "работаю" not in api.get("doctor/cases", headers=doctor).text
    assert "работаю" not in api.get("doctor/follow-ups", headers=doctor).text
    assert len(api.get(f"doctor/cases/{case_id}/messages", headers=doctor).json()["items"]) == 1
    afternoon = [s for s in prepared["slots"] if s["start"][11:16] >= "12:00"]
    assert len(afternoon) == 2
    mis.take(afternoon[0]["id"])
    assert afternoon[0] not in api.get(path).json()["check_in"]["slots"]
    slot_id = afternoon[1]["id"]
    assert api.get(f"patient/slots/{slot_id}").status_code == 200
    visit = send(api, "patient/bookings/confirm", {"slot_id": slot_id}, token="confirm")
    assert visit["slot"]["id"] == slot_id
    link = {"sequence": 1, "visit_id": visit["id"]}
    send(api, path + "/repeat-visits", dict(link, visit_id="visit-s-arai-1219-1000"), status=422)
    send(api, path + "/repeat-visits", link, token="link")
    send(api, path + "/repeat-visits", link, token="link")
    assert api.get(path).json()["check_in"]["draft"] == prepared["draft"]
    send(api, path + "/messages", {"text": prepared["draft"]}, token="ask")
    send(api, path + "/messages", {"text": prepared["draft"]}, token="ask")
    (task,) = api.get("doctor/follow-ups", headers=doctor).json()
    detail = task["check_in"]
    assert detail["booking_id"] == visit["id"] and detail["booking_at"] == afternoon[1]["start"]
    assert detail["question"] == prepared["draft"] and not detail["reply"]
    assert task["prescription"] == "Контрольный анализ крови." and task["case_ids"] == [case_id]
    assert task["status"] == "active"
    (doctor_case,) = api.get("doctor/cases?status=new", headers=doctor).json()
    assert doctor_case["unread"] == 1 and doctor_case["id"] == case_id
    send(api, f"patient/visits/{visit['id']}/cancel")
    updated = api.get("doctor/follow-ups", headers=doctor).json()[0]
    assert updated["check_in"]["booking_status"] == "cancelled"


def test_check_in_validates_policy_dates_and_rechecks_permissions(api, doctor, mis):
    send(api, SCHEDULE, PROMPT, status=403)
    send(api, SCHEDULE, dict(PROMPT, day="2026-12-11"), doctor, status=422)
    send(api, SCHEDULE, dict(PROMPT, day="2026-12-21"), doctor, status=422)
    send(api, SCHEDULE, dict(PROMPT, at="11:00"), doctor, status=422)
    send(api, SCHEDULE, dict(PROMPT, day="2026-12-13", at="11:00+03:00"), doctor, status=422)
    mis.care.policies["arai-center"] = ContactPolicy(fee="200")
    send(api, SCHEDULE, PROMPT, doctor, status=403)
    mis.care.policies.clear()
    send(api, SCHEDULE, dict(PROMPT, day="2026-12-13"), doctor)
    send(api, SCHEDULE, PROMPT, doctor, status=409)
    mis.grants["aliya"]["patient"]["arai-center"] = ("care",)
    mis.now += timedelta(days=1)
    record = api.get("doctor/follow-ups", headers=doctor).json()[0]["check_in"]
    assert record["cancelled"] and not mis.care.cases


def test_check_in_immediate_and_slot_access(api, doctor, mis):
    mis.faults["apply_care"] = "lost_response"
    receipt = send(api, SCHEDULE, PROMPT, doctor, token="now")
    mis.faults.clear()
    assert receipt == send(api, SCHEDULE, PROMPT, doctor, token="now")
    path = "patient/cases/" + receipt["case_id"]
    send(api, path + "/check-in", {"text": "Түстен кейін. Қай күнге дейін тапсыру керек?"})
    info = api.get(path).json()["check_in"]
    assert info["preference"] == "afternoon" and info["draft"] == "Қай күнге дейін тапсыру керек?"
    mis.grants["aliya"]["patient"]["arai-center"] = ("care", "messages")
    assert api.get(path).json()["check_in"]["slots"] == []
    mis.grants["dana"]["doctor"]["arai-center"] = ("care",)
    assert not api.get("doctor/follow-ups", headers=doctor).json()[0]["check_in"]
    assert api.get("doctor/operations/status", headers=doctor | key("now")).status_code == 403
