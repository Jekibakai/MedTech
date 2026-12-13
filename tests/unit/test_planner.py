"""Этап 4. «За один приезд» и предупреждение о похожей записи на демо-МИС."""

import asyncio

from fastapi.testclient import TestClient

from app.main import app
from tests.unit import test_follow_up as follow_up
from tests.unit.test_clinics import ARAI, SAMAL
from tests.unit.test_follow_up import key

# Общие фикстуры сопровождения: отдельная демо-МИС и сессии пациента и врача.
api, doctor, mis = follow_up.api, follow_up.doctor, follow_up.mis

LAB_VISIT = "visit-s-samal-1222-1000"
QUERY = {
    "service_ids": ["samal-lab", "samal-ecg"],
    "date_from": "2026-12-20",
    "date_to": "2026-12-23",
    "morning_only": True,
    "latest_end": "11:00",
}


def search(api, query=QUERY):
    response = api.post("patient/planner/search", headers=SAMAL, json=query)
    assert response.status_code == 200, response.text
    return response.json()


def test_route_reuses_existing_visit_and_respects_limits(api):
    result = search(api)
    (plan,) = result["plans"]
    lab, ecg = plan["steps"]
    assert (lab["slot_id"], lab["visit_id"]) == ("s-samal-1222-1000", LAB_VISIT)
    assert ecg["slot_id"] == "s-samal-1222-1030" and ecg["visit_id"] is None
    assert ecg["transfer_minutes"] == 15 and ecg["room"] == "ЭКГ"
    assert plan["total_price"] == "8400" and plan["new_price"] == "3200"
    assert plan["duration_minutes"] == 45 and plan["meets_preference"]
    assert (
        search(api, QUERY | {"latest_end": "10:30"}) == search(api, QUERY | {"latest_end": "10:30"})
        and not search(api, QUERY | {"latest_end": "10:30"})["plans"]
    )
    tight = search(api, QUERY | {"date_from": "2026-12-14", "date_to": "2026-12-20"})
    assert tight["plans"] == [] and tight["reason"] == "no_combination"


def test_validation(api):
    for bad in (
        QUERY | {"service_ids": ["samal-lab"]},
        QUERY | {"service_ids": ["samal-lab", "samal-lab"]},
        QUERY | {"date_to": "2027-02-01"},
        QUERY | {"earliest_start": "11:00", "latest_end": "10:00"},
    ):
        assert api.post("patient/planner/search", headers=SAMAL, json=bad).status_code == 422


def test_duplicate_warning_before_confirm(api):
    check = api.post(
        "patient/planner/check", headers=SAMAL, json={"slot_id": "s-samal-1222-1000"}
    ).json()
    (warning,) = check["warnings"]
    assert check["scope"] == "clinic"
    assert warning["visit_id"] == LAB_VISIT and warning["match"] == "code" and warning["overlap"]
    # Другая клиника видна только по явному согласию и в пределах прав.
    wide = api.post(
        "patient/planner/check",
        headers=SAMAL,
        json={"slot_id": "s-samal-1222-1030", "cross_clinic": True},
    ).json()
    assert wide["scope"] == "authorized"
    assert all(w["clinic_id"] in {"arai", "samal"} for w in wide["warnings"])


def test_confirm_needs_explicit_reuse_and_survives_lost_response(api, mis):
    (plan,) = search(api)["plans"]
    body = {"plan_id": plan["plan_id"]}
    headers = SAMAL | key("plan")
    assert api.post("patient/planner/confirm", headers=headers, json=body).status_code == 422

    body["reuse_visit_ids"] = [LAB_VISIT]
    mis.faults["create_booking"] = "lost_response"
    first = api.post("patient/planner/confirm", headers=SAMAL | key("plan-2"), json=body)
    mis.faults.clear()
    assert first.status_code == 200, first.text
    outcome = first.json()
    assert outcome["status"] == "completed" and outcome["visit_ids"][0] == LAB_VISIT
    (created,) = outcome["created_visit_ids"]
    status = api.get("patient/planner/status", headers=SAMAL | key("plan-2"))
    assert status.json() == outcome
    again = api.post("patient/planner/confirm", headers=SAMAL | key("plan-2"), json=body)
    assert again.json() == outcome
    upcoming = api.get("patient/visits?status=upcoming", headers=SAMAL).json()
    assert sorted(v["id"] for v in upcoming) == sorted([LAB_VISIT, created])
    other = SAMAL | key("plan-2") | {"X-Branch-Id": "samal-main"}
    changed = body | {"allow_partial": True}
    assert api.post("patient/planner/confirm", headers=other, json=changed).status_code == 422
    assert api.get("patient/planner/status", headers=ARAI | key("plan-2")).status_code == 403


def test_taken_slot_returns_alternatives_without_booking(api, mis):
    (plan,) = search(api)["plans"]
    asyncio.run(
        mis.create_booking(patient_id="dana", slot_id="s-samal-1222-1030", idempotency_key="x")
    )
    response = api.post(
        "patient/planner/confirm",
        headers=SAMAL | key("taken"),
        json={"plan_id": plan["plan_id"], "reuse_visit_ids": [LAB_VISIT]},
    )
    outcome = response.json()
    assert response.status_code == 200 and outcome["status"] == "changed"
    assert (
        outcome["created_visit_ids"] == [] and "s-samal-1222-1030" in outcome["remaining_slot_ids"]
    )
    upcoming = api.get("patient/visits?status=upcoming", headers=SAMAL).json()
    assert [v["id"] for v in upcoming] == [LAB_VISIT]


def test_planner_is_patient_only(api, doctor):
    assert api.post("patient/planner/search", headers=doctor, json=QUERY).status_code == 403


def test_angime_offers_plan_without_llm(mis):
    from tests.unit.test_clinics import login

    with TestClient(app, base_url="http://testserver/api/v1/") as api:
        api.headers.update(login(api) | SAMAL)
        text = (
            "Мне нужно сдать анализ крови и пройти ЭКГ 22 декабря. "
            "Могу приехать только утром, желательно закончить до 11."
        )
        response = api.post(
            "chat",
            json={"language": "ru", "messages": [{"sender_type": "patient", "text": text}]},
        )
    assert response.status_code == 200, response.text
    reply = response.json()
    assert reply["offers"] == [] and reply["planner"]["plans"]
    (plan,) = reply["planner"]["plans"]
    assert [s["service_id"] for s in plan["steps"]] == ["samal-lab", "samal-ecg"]


def test_budget_break_and_deadline(api):
    assert search(api, QUERY | {"max_total": 8400, "max_break": 15})["plans"]
    for more in ({"max_total": 8399}, {"max_break": 14}, {"latest_end": "10:40"}):
        assert not search(api, QUERY | more)["plans"]
