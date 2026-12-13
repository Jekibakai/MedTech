from dataclasses import replace
from datetime import timedelta

from app.web import reuse
from app.web.commitments import SOURCE, VISIT
from tests.web_support import browser


def submission(*pairs):
    return {
        "doctor_id": "dana",
        "order_id": "task-aliya-lab",
        "order_version": 1,
        "consent": True,
        "pairs": [
            {"line_id": line, "document_id": doc, "document_version": 1, "expected_version": 0}
            for line, doc in pairs
        ],
    }


def decision(api, row, action, **kwargs):
    return api.post(
        f"/doctor/reuse/{row['id']}/decision",
        json={
            "action": action,
            "reason": "Пояснение врача",
            "expected_version": row["version"],
        },
        **kwargs,
    )


def test_price_only_after_decision_and_clarification_round_trip():
    with browser() as api:
        plan = api.post("/patient/reuse/preview", json={}).json()
        assert plan["total"] == plan["remaining"] == 25000
        assert plan["potential"] == 9500
        body = submission(("blood", "lab-1"), ("glucose", "lab-2"))
        assert api.post("/patient/reuse", json=body | {"consent": False}).status_code == 422
        assert api.post("/patient/reuse", json=body).json()["remaining"] == 25000
        assert api.post("/patient/reuse", json=body).json()["remaining"] == 25000
        api.as_user("dana")
        first, second = api.get("/doctor/reuse").json()
        key = {"Idempotency-Key": "same-decision"}
        accepted = decision(api, first, "accept", headers=key)
        assert accepted.status_code == 200
        assert accepted.json() == {
            "id": first["id"],
            "version": 2,
            "status": "accepted",
            "remaining": 20500,
        }
        assert decision(api, first, "accept", headers=key).json() == accepted.json()
        assert decision(api, first, "repeat").status_code == 409
        assert decision(api, second, "clarify").status_code == 200
        api.as_user("aliya")
        plan = api.get("/patient/reuse").json()
        assert plan["remaining"] == 20500
        answer = submission(("glucose", "lab-2"))
        answer["pairs"][0].update(expected_version=2, answer="Полный отчёт")
        assert api.post("/patient/reuse", json=answer).status_code == 200
        api.as_user("dana")
        row = api.get("/doctor/reuse").json()[1]
        assert row["id"] == second["id"] and row["version"] == 3
        assert row["answer"] == "Полный отчёт"
        assert decision(api, row, "accept").status_code == 200
        api.as_user("aliya")
        plan = api.get("/patient/reuse").json()
        assert plan["remaining"] == 15500
        assert [item["after"] for item in plan["history"]] == [20500, 20500, 15500]
        api.as_user("dina")
        assert not api.get("/patient/reuse").json()["lines"]
        assert api.get(f"/patient/reuse/{row['id']}").status_code == 403
        api.as_user("registrar")
        assert api.get("/doctor/reuse").status_code == 403


def test_method_difference_and_version_changes_require_new_decisions(monkeypatch):
    with browser() as api:
        body = submission(("glucose", "lab-3"))
        assert api.post("/patient/reuse", json=body).json()["remaining"] == 25000
        api.as_user("dana")
        (row,) = api.get("/doctor/reuse").json()
        assert row["match"] == "method"
        assert row["method"] != row["document"]["method"]
        assert decision(api, row, "accept").status_code == 200
        api.as_user("aliya")
        assert api.get("/patient/reuse").json()["remaining"] == 20000
        monkeypatch.setattr(reuse, "RESULTS", tuple(replace(d, version=2) for d in reuse.RESULTS))
        plan = api.get("/patient/reuse").json()
        assert plan["lines"][1]["status"] == "changed"
        assert plan["remaining"] == 25000
        assert api.post("/patient/reuse", json=body).status_code == 409
        body["pairs"][0].update(expected_version=2, document_version=2)
        assert api.post("/patient/reuse", json=body).status_code == 200
        api.as_user("dana")
        (updated,) = api.get("/doctor/reuse").json()
        assert updated["id"] != row["id"]
        assert updated["recheck"] == "document"
        api.client.care.tasks["task-aliya-lab"].protocol_version = 2
        assert decision(api, updated, "accept").status_code == 409


def test_results_ownership_and_pricing():
    assert reuse.quote((replace(reuse.LINES[0], price=None),), set()) is None
    assert reuse.quote((replace(reuse.LINES[0], paid=100),), {"blood"}) == 4400
    assert (
        reuse.compare(replace(reuse.LINES[0], after=reuse.CBC.collected), reuse.CBC) == "too_early"
    )
    assert reuse.compare(reuse.LINES[2], reuse.CBC) == "new_only"
    with browser() as api:
        forged = submission(("blood", "lab-2"))
        assert api.post("/patient/reuse", json=forged).status_code == 403
        assert not api.as_user("dana").get("/doctor/reuse").json()


PREVIEW = f"/doctor/visits/{VISIT}/commitments/preview"
TASKS = "/doctor/commitments"
FIELDS = {
    "title": "Позвонить лично",
    "due": "2026-12-23T10:00:00+05:00",
    "channel": "call",
    "published": True,
}


def task_action(api, task, action, **extras):
    return api.post(
        f"{TASKS}/{task['id']}/actions",
        json={
            "action": action,
            "expected_version": task["version"],
            **extras,
        },
    )


def test_conflicting_quotes_are_one_draft_edits_survive_and_only_task_is_public():
    with browser() as api:
        api.as_user("dana")

        def preview():
            return api.post(PREVIEW, json={"draft_id": SOURCE}).json()["tasks"]

        week, condition, conflict = preview()
        assert week["suggested_day"] == "2026-12-23"
        assert condition["hint"] == "condition"
        assert conflict["hint"] == "conflict" and len(conflict["quotes"]) == 2
        assert task_action(api, conflict, "confirm").status_code == 422
        edited = task_action(api, conflict, "edit", fields=FIELDS).json()
        assert set(edited) == {"id", "status", "version"}
        assert edited["status"] == "draft"
        assert preview()[-1]["title"] == FIELDS["title"]
        assert not api.as_user("aliya").get("/patient/commitments").json()
        api.as_user("dana")
        confirmed = task_action(api, edited, "confirm", fields=FIELDS).json()
        assert task_action(api, edited, "confirm", fields=FIELDS).status_code == 409
        assert [r["id"] for r in preview() if r["status"] == "scheduled"] == [confirmed["id"]]
        assert task_action(api, week, "link", target_id=confirmed["id"]).status_code == 200
        assert task_action(api, condition, "reject").status_code == 200
        api.as_user("aliya")
        (task,) = api.get("/patient/commitments").json()
        assert task["title"] == FIELDS["title"] and "quotes" not in task and "history" not in task
        assert not api.as_user("dina").get("/patient/commitments").json()
        assert api.get(TASKS).status_code == 403


def test_consent_revocation_with_manual_fallback_and_task_lifecycle():
    with browser() as api:
        api.as_user("dana")
        body = {"draft_id": SOURCE}
        assert api.post(PREVIEW, json={"draft_id": "another"}).status_code == 403
        row = api.post(PREVIEW, json=body).json()["tasks"][0]
        api.client.voice.consent.clear()
        assert api.post(PREVIEW, json=body).status_code == 403
        assert task_action(api, row, "confirm", fields=FIELDS).status_code == 403
        assert not api.get(TASKS).json()["tasks"]
        manual = {**FIELDS, "visit_id": VISIT}
        task = api.post(TASKS, json=manual).json()
        assert set(task) == {"id", "status", "version"}
        assert api.post(TASKS, json=manual).json()["id"] == task["id"]
        api.client.now += timedelta(days=8)
        assert api.get(TASKS).json()["tasks"][0]["overdue"]
        assert task_action(api, task, "reschedule").status_code == 422
        moved = task_action(
            api, task, "reschedule", reason="Просьба пациента", due="2026-12-25T12:00:00+05:00"
        ).json()
        started = task_action(api, moved, "start").json()
        finished = task_action(api, started, "finish", reason="Позвонила").json()
        assert finished["status"] == "done"
        assert api.get(TASKS).json()["tasks"][0]["history"][-1]["author"] == "dana"
        assert task_action(api, finished, "cancel", reason="Поздно").status_code == 409


def test_invalid_second_result_does_not_submit_first_and_revoke_denies_quote_replay():
    with browser() as api:
        body = submission(("blood", "lab-1"), ("glucose", "lab-2"))
        body["pairs"][1]["document_version"] = 2
        assert api.post("/patient/reuse", json=body).status_code == 409
        api.as_user("dana")
        assert not api.get("/doctor/reuse").json()
        key = {"Idempotency-Key": "allowed-once"}
        assert api.post(PREVIEW, json={"draft_id": SOURCE}, headers=key).status_code == 200
        api.client.voice.consent.clear()
        assert api.post(PREVIEW, json={"draft_id": SOURCE}, headers=key).status_code == 403
        assert (
            api.post(
                f"/doctor/visits/{VISIT}/commitments/finish",
                json={"expected_status": "in_progress"},
            ).json()["status"]
            == "completed"
        )
        assert (
            api.post(
                f"/doctor/visits/{VISIT}/commitments/finish",
                json={"expected_status": "in_progress"},
            ).status_code
            == 409
        )


def test_patient_replaces_file_for_clarification_and_repeat_keeps_full_amount():
    with browser() as api:
        body = submission(("blood", "lab-4"))
        assert api.post("/patient/reuse", json=body).status_code == 200
        api.as_user("dana")
        (first,) = api.get("/doctor/reuse").json()
        assert first["match"] == "manual"
        decision(api, first, "clarify")
        api.as_user("aliya")
        body = submission(("blood", "lab-1"))
        body["pairs"][0]["expected_version"] = 2
        assert api.post("/patient/reuse", json=body).status_code == 200
        api.as_user("dana")
        (current,) = api.get("/doctor/reuse").json()
        assert current["document_id"] == "lab-1" and current["match"] == "candidate"
        assert decision(api, current, "repeat").status_code == 200
        api.as_user("aliya")
        assert api.get("/patient/reuse").json()["remaining"] == 25000
        assert api.get("/patient/reuse/" + first["id"]).json()["current"] is False


def test_manual_task_private_by_default_and_cancel_stops_overdue_notifications():
    with browser() as api:
        api.as_user("dana")
        manual = {**FIELDS, "visit_id": VISIT, "channel": "internal"}
        assert api.post(TASKS, json=manual).status_code == 422
        task = api.post(TASKS, json=manual | {"published": False}).json()
        assert not api.as_user("aliya").get("/patient/commitments").json()
        api.as_user("dana")
        assert task_action(api, task, "cancel", reason="Задача снята").status_code == 200
        api.client.now += timedelta(days=10)
        assert not api.get(TASKS).json()["tasks"][0]["overdue"]
        assert not any(n["kind"] == "due" for n in api.get("/web/notifications").json())
