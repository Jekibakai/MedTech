from dataclasses import replace
from datetime import date, time, timedelta

from app.integrations.mydoc.fake.store import demo_slots
from app.web.lab import Rule, allocate, forecast
from tests.web_support import browser

CONTROL = {
    "branch_id": "arai-center",
    "service_id": "arai-lab",
    "day": "2026-12-22",
    "visit_id": "demo-control-23",
}
RULE_URL = "/clinic/lab-rules/arai-lab"
ABSENCE = {"start": "2026-12-24T09:00+05:00", "finish": "2026-12-24T11:30+05:00"}


def test_lab_deadlines_and_version_guard():
    with browser() as api:
        assert api.put(RULE_URL, json={"duration": 18}).status_code == 403
        options = api.post("/patient/lab-options", json=CONTROL).json()["options"]
        assert [o["margin_minutes"] for o in options] == [45, -255, -345]
        assert options[0]["ready_at"] == "2026-12-23T09:15:00+05:00"
        confirm = CONTROL | dict(
            slot_id=options[0]["slot_id"], expected_version=3, price=4500, start=options[0]["start"]
        )
        assert api.post("/patient/lab-options", json=CONTROL | {"duration": 10}).status_code == 422
        assert api.as_user("dina").post("/patient/lab-options", json=CONTROL).status_code == 403
        for version, (duration, count) in enumerate([(24, 1), (18, 3), (30, 0), (None, 0)], 3):
            changed = api.as_user("manager").put(
                RULE_URL, json={"duration": duration, "expected_version": version}
            )
            assert changed.status_code == 200, changed.text
            opts = api.as_user("aliya").post("/patient/lab-options", json=CONTROL).json()["options"]
            assert sum(o["state"] == "fits" for o in opts) == count
        assert all(o["state"] == "unknown" and o["ready_at"] is None for o in opts)
        assert api.post("/patient/lab-options/confirm", json=confirm).status_code == 409
        assert confirm["slot_id"] not in api.client.taken
        assert (
            api.as_user("manager")
            .put("/clinic/lab-rules/second", json={"expected_version": 0})
            .status_code
            == 409
        )


def test_booking_and_rule_change_notification():
    with browser() as api:
        o = api.post("/patient/lab-options", json=CONTROL).json()["options"][0]
        confirm = CONTROL | dict(
            slot_id=o["slot_id"], expected_version=3, price=4500, start=o["start"]
        )
        result = api.post("/patient/lab-options/confirm", json=confirm)
        assert result.status_code == 200, result.text
        assert api.as_user("manager").put(RULE_URL, json={"duration": 30}).status_code == 200
        events = api.as_user("aliya").get("/web/notifications").json()
        assert [e["kind"] for e in events].count("delay") == 1
        visits = api.get("/patient/offers").json()["visits"]
        assert {CONTROL["visit_id"], result.json()["visit_id"]} <= {v["id"] for v in visits}


def test_business_day_calendar_deadline_and_ambiguous_range():
    slot = next(s for s in demo_slots() if s.id == "s-arai-1222-0900")
    friday = replace(slot, start=slot.start.replace(day=18))
    due = slot.start.replace(hour=16)
    rule = Rule(unit="working_days", duration=1, publication=time(16))
    assert forecast(rule, friday, due)["state"] == "unknown"
    rule.closed = [date(2026, 12, 21)]
    outcome = forecast(rule, friday, due)
    assert outcome["ready_at"] == due.isoformat() and outcome["margin_minutes"] == 0
    rule.upper = 2
    assert forecast(rule, friday, due)["state"] == "unknown"
    rule.unit = "calendar_days"
    assert forecast(rule, friday, due)["state"] == "fits"
    rule.buffer_minutes = 1
    rule.upper = rule.duration = 4
    assert forecast(rule, friday, due)["state"] == "late"


def test_matching_resource_collision_and_fairness():
    first = demo_slots()[0]
    second = replace(first, id="s2", start=first.start + timedelta(minutes=5))
    third = replace(first, id="s3", start=first.start + timedelta(minutes=30))
    choices = {"1": [first, third], "2": [second], "3": [third]}
    assert allocate(choices) == {"1": first, "3": third}
    assert allocate({"1": [first, third], "2": [first]}) == {"1": third, "2": first}


def send_queue(api):
    api.as_user("registrar")
    match = api.post("/clinic/matches/preview", json={}).json()
    assert len(match["queue"]) == 2 and len(match["best"]) == 3
    assert match["best"]["3"]["start"][11:16] == "09:00"
    result = api.post("/clinic/matches/" + match["id"] + "/send", json={"expected_version": 1})
    assert result.json() == {"sent": 3}, result.text
    assert not api.post("/clinic/matches/preview", json={}).json()["best"]


def test_idempotent_accept_and_decline():
    with browser() as api:
        send_queue(api)
        offer = api.as_user("aliya").get("/patient/offers").json()["offers"][0]
        path = "/patient/offers/" + offer["id"] + "/respond"
        body = {"action": "accept", "expected_version": 2}
        headers = {"Idempotency-Key": "same"}
        assert api.as_user("nurlan").post(path, json=body).status_code == 403
        result = api.as_user("aliya").post(path, json=body, headers=headers)
        assert result.status_code == 200, result.text
        assert api.post(path, json=body, headers=headers).json() == result.json()
        assert api.post(path, json=body).status_code == 409
        assert api.post(path, json=body | {"action": "decline"}, headers=headers).status_code == 422
        assert len([v for v in api.client.bookings if v.slot.id == offer["slot_id"]]) == 1
        other = api.as_user("dina").get("/patient/offers").json()["offers"][0]
        assert (
            api.post(
                "/patient/offers/" + other["id"] + "/respond", json=body | {"action": "decline"}
            ).status_code
            == 200
        )
        assert list(
            api.as_user("registrar").post("/clinic/matches/preview", json={}).json()["best"]
        ) == ["2"]


def test_changed_offer_and_expiry():
    with browser() as api:
        send_queue(api)
        api.as_user("manager").put(RULE_URL, json={"duration": 30})
        offer = api.as_user("aliya").get("/patient/offers").json()["offers"][0]
        result = api.post(
            "/patient/offers/" + offer["id"] + "/respond",
            json={"action": "accept", "expected_version": 2},
        )
        assert result.status_code == 409
        assert offer["slot_id"] not in api.client.taken
        assert not api.get("/patient/offers").json()["offers"]
        api.client.now += timedelta(hours=25)
        assert not api.as_user("dina").get("/patient/offers").json()["offers"]
        assert any(
            n["kind"] == "expired"
            for n in api.as_user("registrar").get("/web/notifications").json()
        )


def test_absence_reassignments_and_manual_contacts():
    with browser() as api:
        url = "/clinic/absences"
        api.as_user("registrar")
        clipped = api.post(
            url + "/preview", json=ABSENCE | {"start": "2026-12-24T09:30+05:00"}
        ).json()
        assert len(clipped["visits"]) == 4
        preview = api.post(url + "/preview", json=ABSENCE).json()
        assert len(preview["visits"]) == 5
        count = len(api.client.bookings)
        cases = api.post(url, json={"id": preview["id"]}).json()["moves"]
        assert [m["status"] for m in cases] == ["open"] * 3 + ["manual"] * 2
        for move in cases[:3]:
            response = api.post(
                "/clinic/moves/" + move["id"] + "/actions",
                json={"action": "send", "expected_version": move["version"]},
            )
            assert response.status_code == 200, response.text
        for user in ("aliya", "nurlan", "dina"):
            offer = api.as_user(user).get("/patient/offers").json()["offers"][0]
            result = api.post(
                "/patient/offers/" + offer["id"] + "/respond",
                json={"action": "decline" if user == "dina" else "accept", "expected_version": 2},
            )
            assert result.status_code == 200, result.text
        moves = api.as_user("registrar").get(url + "/" + preview["id"]).json()
        assert [m["status"] for m in moves] == ["moved"] * 2 + ["manual"] * 3
        assert all(m["owner"] for m in moves)
        assert len(api.client.bookings) == count
        m = moves[-1]
        path = "/clinic/moves/" + m["id"] + "/actions"
        action = {"action": "resolve", "expected_version": m["version"]}
        assert api.post(path, json=action).status_code == 422
        assert (
            api.post(path, json=action | {"reason": "Перезвонили"}).json()["status"] == "resolved"
        )


def test_constraints_optimistic_lock_and_withdrawal():
    with browser() as api:
        url = "/patient/requests/3"
        body = {"expected_version": 1, "data": {"consent": True, "max_price": 4400}}
        assert api.as_user("nurlan").patch(url, json=body).status_code == 403
        assert api.as_user("aliya").patch(url, json=body).status_code == 200
        assert api.patch(url, json=body).status_code == 409
        queue = api.as_user("registrar").get("/clinic/requests").json()
        assert not queue[2]["options"]
        assert "user" not in queue[2] and "visit_id" not in queue[2]
        withdrawn = api.as_user("aliya").patch(url, json={"expected_version": 2, "withdraw": True})
        assert withdrawn.json()["status"] == "withdrawn"
        assert api.post("/patient/requests", json={"consent": False}).status_code == 422
        response = api.post("/patient/requests", json={"consent": True, "preferred": "14:00"})
        assert response.status_code == 200
        queue = api.as_user("registrar").get("/clinic/requests").json()
        assert queue[-1]["options"][0]["start"][11:16] == "14:00"


def test_lost_confirmation_reconciles_without_second_write():
    with browser() as api:
        send_queue(api)
        offer = api.as_user("aliya").get("/patient/offers").json()["offers"][0]
        path = "/patient/offers/" + offer["id"] + "/respond"
        body = {"action": "accept", "expected_version": 2}
        headers = {"Idempotency-Key": "lookup"}
        # МИС создала запись, затем не ответила на запрос её организационных данных.
        api.client.faults["visit_options"] = "timeout"
        res = api.post(path, json=body, headers=headers)
        assert res.status_code == 202, res.text
        assert api.post(path, json=body).status_code == 409
        api.client.faults.clear()
        assert api.as_user("dina").get("/web/operations/lookup").status_code == 404
        result = api.as_user("aliya").get("/web/operations/lookup").json()
        assert result["status"] == 200
        assert api.post(path, json=body, headers=headers).json() == result["result"]
        assert api.client.calls.count("create_booking") == 1


def test_clinic_contact_has_consent_and_one_active_request():
    with browser() as api:
        assert api.post("/patient/lab-contact", json={"consent": False}).status_code == 422
        first = api.post("/patient/lab-contact", json={"consent": True}).json()
        assert api.post("/patient/lab-contact", json={"consent": True}).json() == first
        assert api.get("/clinic/lab-contact").status_code == 403
        url = "/clinic/lab-contact"
        rows = api.as_user("registrar").get(url).json()
        assert len(rows) == 1
        result = api.post(url + "/" + first["id"], json={"expected_version": 1})
        assert result.json()["status"] == "resolved"
        assert not api.as_user("aliya").get("/patient/offers").json()["contact"]
