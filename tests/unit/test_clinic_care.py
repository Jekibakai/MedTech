"""Этап 3. Редакции назначений, календарь, напоминания, условия клиники и отчёт."""

from tests.unit import test_follow_up as follow_up
from tests.unit.test_follow_up import TASK, VISIT, send

# Общие фикстуры сопровождения: отдельная демо-МИС и сессии пациента и врача.
api, doctor, mis = follow_up.api, follow_up.doctor, follow_up.mis

REVISION = {
    "prescription": "Контрольный анализ крови.",
    "due_date": "2026-12-24",
    "requires_result": True,
    "repeat_count": 3,
    "interval_days": 7,
}
CASE = {"visit_id": VISIT, "topic": "result", "text": "Подойдёт ли этот результат?"}


def confirmed(api, doctor, task_id=TASK, body=REVISION, *, version=1):
    preview = send(api, f"doctor/tasks/{task_id}/revisions/preview", body, doctor)
    return (
        body
        | {"expected_version": version, "confirmed": True}
        | {"preview_id": preview["preview_id"]}
    )


def publish(api, doctor, data, task_id=TASK, *, token=None, status=200):
    path = f"doctor/tasks/{task_id}/revisions/publish"
    return send(api, path, data, doctor, token=token, status=status)


def test_revision_preview_changes_nothing_and_publish_recalculates_future(api, doctor):
    preview = send(api, f"doctor/tasks/{TASK}/revisions/preview", REVISION, doctor)
    assert preview["scheduled_dates"] == ["2026-12-24", "2026-12-31", "2027-01-07"]
    assert preview["replaced_task_ids"] == [TASK] and preview["expected_version"] == 1
    ((task,),) = [p["tasks"] for p in api.get("patient/plans").json()]
    assert task["id"] == TASK and task["version"] == 1

    unconfirmed = REVISION | {"expected_version": 1, "confirmed": False}
    unconfirmed["preview_id"] = preview["preview_id"]
    send(api, f"doctor/tasks/{TASK}/revisions/publish", unconfirmed, doctor, status=422)
    publish(api, doctor, confirmed(api, doctor, version=2), status=409)

    data = confirmed(api, doctor)
    receipt = publish(api, doctor, data, token="revision")
    assert receipt["version"] == 2 and len(receipt["task_ids"]) == 3
    assert publish(api, doctor, data, token="revision") == receipt
    publish(api, doctor, data | {"due_date": "2026-12-25"}, token="revision", status=422)
    # Старая проверка редакции 1 после публикации устарела.
    publish(api, doctor, data, status=409)
    tasks = [t for p in api.get("patient/plans").json() for t in p["tasks"]]
    assert [(t["due_date"], t["occurrence"], t["version"]) for t in tasks] == [
        ("2026-12-24", 1, 2),
        ("2026-12-31", 2, 2),
        ("2027-01-07", 3, 2),
    ]
    history = api.get(f"doctor/tasks/{tasks[0]['id']}/history", headers=doctor).json()
    assert [(t["id"], t["version"], t["is_current"]) for t in history] == [
        *((t["id"], 2, True) for t in tasks),
        (TASK, 1, False),
    ]
    patient = api.get(f"patient/tasks/{TASK}/history").json()
    assert [t["id"] for t in patient] == [t["id"] for t in history]


def test_revision_is_doctor_only(api, doctor):
    assert api.post(f"doctor/tasks/{TASK}/revisions/preview", json=REVISION).status_code == 403
    send(api, f"patient/tasks/{TASK}/reminders", {"enabled": True, "at": "08:30"})
    assert api.get(f"doctor/tasks/{TASK}/history", headers=doctor).status_code == 200


def test_reminder_time_and_neutral_text(api, doctor):
    (before,) = api.get("patient/reminders").json()
    assert before["scheduled_at"] == "2026-12-22T09:00:00+05:00"
    send(api, f"patient/tasks/{TASK}/reminders", {"enabled": True, "at": "08:30"})
    (after,) = api.get("patient/reminders").json()
    assert after["scheduled_at"] == "2026-12-22T08:30:00+05:00"
    assert after["text"] == "У вас есть задача в MyDoc." and "анализ" not in str(after).lower()
    send(api, f"patient/tasks/{TASK}/reminders", {"enabled": True, "at": "08:30:15"}, status=422)
    # Напоминание ещё не наступило — показать его нельзя.
    send(api, f"patient/reminders/{TASK}/claim", {"event_id": after["event_id"]}, status=409)
    send(api, f"patient/tasks/{TASK}/reminders", {"enabled": False, "at": "08:30"})
    assert not api.get("patient/reminders").json()


def test_policy_version_conflict_and_pause_for_new_cases(api, doctor):
    view = api.get("doctor/contact-policy", headers=doctor).json()
    assert view["version"] == 1 and view["policy"]["days"] == 14
    paused = view["policy"] | {"accepting_new": False}
    send(
        api, "doctor/contact-policy", {"expected_version": 9, "policy": paused}, doctor, status=409
    )
    send(api, "doctor/contact-policy", {"expected_version": 1, "policy": paused}, doctor)
    assert api.get("doctor/contact-policy", headers=doctor).json()["version"] == 2
    (option,) = api.get("patient/contact-options", params={"visit_id": VISIT}).json()
    assert not option["available"]
    assert api.get("doctor/contact-policy").status_code == 403


def test_paid_consultation_needs_consent_and_is_charged_once(api, doctor, mis):
    view = api.get("doctor/contact-policy", headers=doctor).json()
    send(
        api,
        "doctor/contact-policy",
        {"expected_version": 1, "policy": view["policy"] | {"fee": "2000"}},
        doctor,
    )
    send(api, "patient/cases", CASE, status=422)
    consent = {"confirmed": True, "amount": "2000", "policy_version": 2}
    send(api, "patient/cases", CASE | {"payment": consent | {"amount": "1000"}}, status=409)
    mis.faults["apply_care"] = "lost_response"
    first = send(api, "patient/cases", CASE | {"payment": consent}, token="paid")
    mis.faults.clear()
    assert first["payment_status"] == "paid"
    assert send(api, "patient/cases", CASE | {"payment": consent}, token="paid") == first
    (payment,) = api.get("patient/consultation-payments").json()
    assert payment["id"] == first["payment_id"] and payment["amount"] == "2000"
    assert payment["case_id"] == first["case_id"] and payment["demo"] is True


def test_report_hides_small_samples(api, doctor):
    report = api.get(
        "doctor/care-report", params={"start": "2026-12-01", "end": "2026-12-31"}, headers=doctor
    ).json()
    assert report["suppressed"] and report["minimum_patients"] >= 3
    assert report["tasks_due"] is None and report["barriers"] is None
    assert "Алия" not in str(report) and "aliya" not in str(report)
    assert api.get("doctor/care-report?start=2026-12-01&end=2026-12-31").status_code == 403
