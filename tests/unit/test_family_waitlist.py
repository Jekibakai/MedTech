from dataclasses import replace
from datetime import timedelta

from app.main import app
from tests.unit import test_follow_up as follow_up
from tests.unit.test_clinics import SAMAL
from tests.unit.test_follow_up import key
from tests.unit.test_visit_support import UPCOMING

api, mis = follow_up.api, follow_up.mis
FAMILY = "patient/family"
CHILD = FAMILY + "/amina"
WAIT = f"patient/visits/{UPCOMING}/waitlist"
JOIN = {"join": True, "original_slot_id": "s-arai-1219-1000"}


def test_guardian_access_and_booking(api, mis):
    assert [p["verified"] for p in api.get(FAMILY).json()] == [True, False]
    assert api.get(FAMILY + "/arman").status_code == 403
    assert api.get(CHILD, headers=SAMAL).status_code == 403
    summary = api.get(CHILD).json()
    assert [d["id"] for d in summary["documents"]] == ["child-note"]
    assert api.get(CHILD + "/documents/child-note").status_code == 200
    assert api.get(CHILD + "/documents/certificate-visit-past-s-arai-1216-1030").status_code == 403
    path = CHILD + "/booking"
    slot = summary["slots"][0]["slot"]
    params = {"headers": key("family-1"), "json": {"slot_id": slot["id"]}}
    assert api.get(path, headers=params["headers"]).status_code == 404
    booked = api.post(path, **params)
    assert booked.status_code == 200, booked.text
    assert (
        api.post(path, **params).json()
        == booked.json()
        == api.get(path, headers=params["headers"]).json()
    )
    assert api.get(CHILD).json()["appointments"] == [booked.json()]
    assert booked.json() not in api.get("patient/visits").json()
    assert (
        len([b for b in mis.bookings if b.slot.id == slot["id"] and b.patient_id == "amina"]) == 1
    )
    mis.representatives.clear()
    for url in [CHILD, CHILD + "/documents/child-note", path]:
        assert api.get(url, headers=params["headers"]).status_code == 403
    assert api.post(path, **params).status_code == 403


def test_queue_expiration_hands_slot_to_next_patient(api, mis):
    first = next(b for b in mis.bookings if b.id == UPCOMING)
    second = replace(
        first,
        id="other",
        patient_id="dana",
        slot=replace(first.slot, id="later", start=first.slot.start + timedelta(days=1)),
    )
    mis.bookings.append(second)
    other = {"Authorization": "Bearer " + app.state.sessions.issue("dana").access_token}
    path = "patient/visits/other/waitlist"
    mis.take("s-arai-1216-1500")
    assert not api.get(WAIT).json()["joined"]
    proposal = api.put(WAIT, json=JOIN).json()
    assert proposal["slot_id"] == "s-arai-1216-1030"
    assert (
        api.put(path, json={"join": True, "original_slot_id": "later"}, headers=other).json()[
            "slot_id"
        ]
        is None
    )
    queue = app.state.alerts.waitlist
    next(iter(queue.entries.values())).expires = 0
    assert api.get(WAIT).json()["slot_id"] is None
    assert api.get(path, headers=other).json()["slot_id"] == proposal["slot_id"]
    assert not api.put(WAIT, json=JOIN | {"join": False}).json()["joined"]
    assert first in mis.bookings and second in mis.bookings


def test_waitlist_keeps_old_visit_and_rechecks_rights(api, mis):
    assert api.put(WAIT, json=JOIN, headers=SAMAL).status_code == 403
    assert api.put(WAIT, json=JOIN | {"original_slot_id": "wrong"}).status_code == 409
    for uid in ("s-arai-1216-1030", "s-arai-1216-1500"):
        mis.take(uid)
    assert api.put(WAIT, json=JOIN).json()["slot_id"] is None
    mis.taken.remove("s-arai-1216-1030")
    assert api.get(WAIT).json()["slot_id"] == "s-arai-1216-1030"
    assert api.get("patient/visits/" + UPCOMING).json()["slot"]["id"] == JOIN["original_slot_id"]
    mis.grants["aliya"]["patient"]["arai-center"] = ("visits",)
    assert api.get(WAIT).status_code == 403
