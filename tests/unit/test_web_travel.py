from dataclasses import replace
from datetime import timedelta

from app.integrations.mydoc.client import SlotTakenError
from tests.web_support import browser

TRIP = dict(
    day="2026-12-22",
    origin="Автовокзал",
    destination="Автовокзал",
    arrival="08:20",
    departure="11:40",
    reserve=20,
    transport="bus",
    to_first=25,
    between=30,
    to_stop=35,
    service_ids=["arai-lab", "arai-therapist"],
)
PREVIEW = "/patient/trips/preview"
CONFIRM = {"expected_version": 1, "allow_partial": True}
INVITE = {
    "visit_id": "demo-control-23",
    "recipient": "helper",
    "consent": True,
    "expires_at": "2026-12-24T00:00:00+05:00",
    "password": "aliya-demo",
}
GRANTS = "/patient/grants"
HELPER = "/helper/grants"


def test_trip_preserves_bookings_and_recalculates():
    with browser() as api:
        plan = api.post(PREVIEW, json=TRIP).json()["plans"][0]
        assert plan["margin_minutes"] == 15
        assert plan["at_stop"] == "11:05"
        assert plan["steps"][1]["earliest"] == "09:55"
        path = f"/patient/trips/{plan['id']}/confirm"
        first = api.post(path, json=CONFIRM, headers={"Idempotency-Key": "ride"}).json()
        assert first["status"] == "completed"
        assert api.post(path, json=CONFIRM, headers={"Idempotency-Key": "ride"}).json() == first
        assert len({s["visit_id"] for s in first["steps"]}) == 2
        issue = api.post(PREVIEW, json={**TRIP, "departure": "11:20"}).json()
        assert issue["fixed_count"] == 2 and not issue["plans"]
        assert issue["issue"]["margin_minutes"] == -5
        assert api.post(PREVIEW, json=TRIP).json()["plans"][0]["steps"][1]["visit_id"]


def test_trip_missing_transfer_or_changed_price():
    with browser() as api:
        result = api.post(PREVIEW, json={**TRIP, "between": None}).json()
        assert not result["plans"] and result["issue"]["reason"] == "missing_travel"
        plan = api.post(PREVIEW, json=TRIP).json()["plans"][0]
        path = f"/patient/trips/{plan['id']}/confirm"
        api.as_user("nurlan")
        assert api.post(path, json=CONFIRM).status_code == 403
        api.as_user("aliya")
        slots = api.client.slots
        idx = next(i for i, s in enumerate(slots) if s.id == plan["steps"][-1]["slot_id"])
        slots[idx] = replace(slots[idx], price=slots[idx].price + 1)
        assert api.post(path, json=CONFIRM).status_code == 409
        assert plan["steps"][0]["slot_id"] not in api.client.taken


def test_trip_partial_stops_before_next_step(monkeypatch):
    with browser() as api:
        plan = api.post(PREVIEW, json=TRIP).json()["plans"][0]
        path = f"/patient/trips/{plan['id']}/confirm"
        orig = api.client.create_booking

        async def lost_slot(**kw):
            if kw["slot_id"] == plan["steps"][1]["slot_id"]:
                raise SlotTakenError(kw["slot_id"])
            return await orig(**kw)

        monkeypatch.setattr(api.client, "create_booking", lost_slot)
        result = api.post(path, json=CONFIRM).json()
        assert result["status"] == "partial"
        assert result["steps"][0]["visit_id"]
        assert not result["steps"][1]["visit_id"]
        assert api.post(PREVIEW, json=TRIP).json()["fixed_count"] == 1


def test_grant_ride_only_revocable_including_replayed_requests():
    with browser() as api:
        assert api.post(GRANTS, json={**INVITE, "password": "wrong"}).status_code == 403
        assert api.post(GRANTS, json={**INVITE, "visit_id": "other"}).status_code == 403
        grant = api.post(GRANTS, json=INVITE).json()
        action = f"{HELPER}/{grant['id']}/actions"
        claim = {"code": grant["code"]}
        assert api.post(HELPER + "/claim", json=claim).status_code == 403
        api.as_user("helper")
        assert api.post(HELPER + "/claim", json=claim).status_code == 200
        assert api.post(HELPER + "/claim", json=claim).status_code == 403
        item = api.get(HELPER).json()["grants"][0]
        assert "ride" in item and "invoice" not in item
        assert set(item["ride"]) == {"time", "address", "meeting", "departure", "meet"}
        assert api.get(GRANTS).status_code == 403
        assert api.get("/patient/offers").status_code == 403
        assert api.post(action, json=dict(action="checkout", expected_version=2)).status_code == 403
        args = dict(
            json=dict(action="meet", expected_version=2), headers={"Idempotency-Key": "meet"}
        )
        assert api.post(action, **args).status_code == 200
        api.as_user("aliya")
        assert (
            api.post(f"{GRANTS}/{grant['id']}/revoke", json={"expected_version": 3}).status_code
            == 200
        )
        api.as_user("helper")
        assert api.get(HELPER).json()["grants"] == []
        assert api.post(action, **args).status_code == 403


def test_pay_only_and_expiry():
    with browser() as api:
        bill = next(iter(api.get(GRANTS).json()["bills"]))
        grant = api.post(GRANTS, json={**INVITE, "visit_id": None, "invoice_id": bill}).json()
        action = f"{HELPER}/{grant['id']}/actions"
        api.as_user("helper")
        assert api.post(HELPER + "/claim", json={"code": grant["code"]}).status_code == 200
        assert "ride" not in api.get(HELPER).json()["grants"][0]
        assert api.post(action, json=dict(action="meet", expected_version=2)).status_code == 403
        assert api.post(action, json=dict(action="checkout", expected_version=2)).status_code == 200
        assert api.post(action, json=dict(action="pay", expected_version=3)).status_code == 200
        assert api.client.payments[bill]["status"] == "paid"
        assert api.post(action, json=dict(action="pay", expected_version=4)).status_code == 409
        api.client.now += timedelta(days=10)
        assert api.get(HELPER).json()["grants"] == []


def test_rule_change_invalidates_preview_even_if_deadline_still_fits():
    with browser() as api:
        plan = api.post(PREVIEW, json=TRIP).json()["plans"][0]
        api.as_user("manager")
        assert (
            api.put(
                "/clinic/lab-rules/arai-lab", json={"duration": 18, "expected_version": 3}
            ).status_code
            == 200
        )
        api.as_user("aliya")
        path = f"/patient/trips/{plan['id']}/confirm"
        assert api.post(path, json=CONFIRM).status_code == 409
        assert not {s["slot_id"] for s in plan["steps"]}.intersection(api.client.taken)


def test_pending_lookup_and_lost_response_do_not_duplicate_visits():
    with browser() as api:
        plan = api.post(PREVIEW, json=TRIP).json()["plans"][0]
        path = f"/patient/trips/{plan['id']}/confirm"
        api.client.faults["find_booking"] = "timeout"
        pending = api.post(path, json=CONFIRM).json()
        assert pending["status"] == "pending"
        assert not {s["slot_id"] for s in plan["steps"]}.intersection(api.client.taken)
        api.client.faults.clear()
        api.client.faults["create_booking"] = "lost_response"
        done = api.post(path, json={**CONFIRM, "expected_version": pending["version"]}).json()
        assert done["status"] == "completed"
        assert api.client.calls.count("create_booking") == 2


def test_invitation_is_one_time_and_decline_cannot_be_undone():
    with browser() as api:
        headers = {"Idempotency-Key": "invite"}
        grant = api.post(GRANTS, json=INVITE, headers=headers).json()
        assert api.post(GRANTS, json=INVITE, headers=headers).json() == grant
        assert api.get("/web/operations/invite").status_code == 404
        assert grant["code"] not in api.get(GRANTS).text
        api.as_user("helper")
        claim = {"code": grant["code"]}
        assert api.post(HELPER + "/claim", json={**claim, "invoice_id": "1"}).status_code == 422
        assert api.post(HELPER + "/claim", json=claim).status_code == 200
        action = f"{HELPER}/{grant['id']}/actions"
        assert api.post(action, json=dict(action="decline", expected_version=2)).status_code == 200
        assert api.post(HELPER + "/claim", json=claim).status_code == 403
        assert not api.get(HELPER).json()["grants"]


def test_revoked_after_checkout_blocks_stale_tab():
    with browser() as api:
        bill = next(iter(api.get(GRANTS).json()["bills"]))
        grant = api.post(GRANTS, json={**INVITE, "invoice_id": bill}).json()
        action = f"{HELPER}/{grant['id']}/actions"
        api.as_user("helper")
        assert api.post(HELPER + "/claim", json={"code": grant["code"]}).status_code == 200
        assert api.post(action, json=dict(action="checkout", expected_version=2)).status_code == 200
        api.as_user("aliya")
        assert "quote_hash" not in api.get(GRANTS).text
        assert (
            api.post(f"{GRANTS}/{grant['id']}/revoke", json={"expected_version": 3}).status_code
            == 200
        )
        api.as_user("helper")
        assert api.post(action, json=dict(action="pay", expected_version=3)).status_code == 403
        assert api.client.payments[bill]["status"] == "pending"


def test_trip_confirmation_revalidates_right_to_other_branch():
    with browser() as api:
        plan = api.post(PREVIEW, json=TRIP).json()["plans"][0]
        del api.client.grants["aliya"]["patient"]["arai-north"]
        path = f"/patient/trips/{plan['id']}/confirm"
        assert api.post(path, json=CONFIRM).status_code == 409
        assert not {s["slot_id"] for s in plan["steps"]}.intersection(api.client.taken)


def test_visit_order_and_preparation_are_read_from_the_branch():
    with browser() as api:
        rules = api.client.planner_state.rules["arai-center"]
        rules.must_precede.add(("arai-therapist", "arai-lab"))
        assert api.post(PREVIEW, json=TRIP).json()["issue"]["reason"] == "order"
        rules.must_precede.clear()
        rules.blocked_slots.add("s-arai-1222-0900")
        assert not api.post(PREVIEW, json=TRIP).json()["plans"]
