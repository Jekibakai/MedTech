"""Проверяем путь от мобильного API до SDK без сети и настоящих ключей."""

import json

import httpx2
import pytest
from fastapi.testclient import TestClient
from starlette.datastructures import State

from app.ai.factory import build_provider
from app.ai.providers.fake import Call, Fail, Say, ScriptedProvider, last_tool_output
from app.api.routes.ai import chat_provider
from app.core.config import Settings
from app.integrations.mydoc.fake import FakeMyDocClient
from app.main import app
from app.services.auth import Sessions
from tests.unit.ai.test_agent import KK, RU, SEARCH
from tests.unit.test_clinics import ARAI, SLOT, login


def ask(text=RU, language="ru"):
    return {"language": language, "messages": [{"sender_type": "patient", "text": text}]}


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


@pytest.mark.parametrize(("lang", "text"), [("ru", RU), ("kk", KK)])
def test_prepare_offer_no_booking(api, provider, mis, lang, text):
    provider.steps = [
        Call("find_free_slots", SEARCH),
        Call("prepare_booking", {"slot_id": SLOT}),
        Say("«Арай», 10:30, 12 000 ₸. Дана Омарова."),
    ]
    before = list(mis.bookings)
    result = api.post("chat", json=ask(text, lang))
    assert result.status_code == 200, result.text
    (offer,) = result.json()["offers"]
    assert (offer["slot_id"], offer["clinic_id"], offer["branch_id"]) == (
        SLOT,
        "arai",
        "arai-center",
    )
    assert offer["price"] == "12000" and offer["time"] == "10:30"
    assert mis.bookings == before
    assert f'"reply_language": "{lang}"' in provider.requests[0]["input"][1]["content"]
    assert "model" not in result.json() and "tool_calls" not in result.json()


def test_no_mis_data_crosses_from_medical_thread(api, provider, mis):
    private_text = "Текст только для лечащего врача"
    assert (
        api.post(
            "patient/cases",
            headers={"Idempotency-Key": "private"},
            json={
                "visit_id": "visit-past-s-arai-1216-1030",
                "topic": "recommendation",
                "text": private_text,
            },
        ).status_code
        == 200
    )
    mis.grants["aliya"]["patient"]["samal-main"] = ("visits",)
    mis.grants["aliya"]["patient"]["arai-north"] = ("booking",)
    provider.steps = [
        Call("find_free_slots", SEARCH),
        Call("get_my_bookings", {}),
        Call("prepare_booking", {"slot_id": "s-samal-1216-1130"}),
        Say("Какое время вам удобно?"),
    ]
    result = api.post("chat", json=ask()).json()
    assert not result["offers"]
    data = provider.requests
    assert private_text not in str(data)
    assert "Самал" not in data[0]["input"][0]["content"]
    assert "Северный" not in data[0]["input"][0]["content"]
    assert len(last_tool_output(data[1]["input"])["data"]["slots"]) == 1
    (booking,) = last_tool_output(data[2]["input"])["data"]["bookings"]
    assert booking["date"] == "2026-12-19"
    assert last_tool_output(data[3]["input"])["error"]["code"] == "access_denied"


def test_chat_validation_and_access(api, provider, mis):
    assert api.post("chat", headers=login(api, "doctor"), json=ask()).status_code == 403
    for bad in (
        dict(ask(), patient_id="dana"),
        ask("  "),
        ask("a" * 1001),
        dict(ask(), messages=[{"sender_type": "admin", "text": "Ответ"}]),
    ):
        assert api.post("chat", json=bad).status_code == 422
    mis.grants["aliya"]["patient"]["arai-center"] = ("booking",)
    assert api.post("chat", json=ask()).status_code == 403
    assert not provider.requests


def test_ai_unavailable_and_handoff(api, provider, monkeypatch):
    provider.steps = [Fail()]
    r = api.post("chat", json=ask())
    assert r.status_code == 503 and r.json()["error"]["code"] == "ai_unavailable"
    monkeypatch.setitem(app.dependency_overrides, chat_provider, lambda: None)
    assert api.post("chat", json=ask()).status_code == 503
    handoff = api.post("chat", json=ask("Позовите администратора")).json()
    assert handoff["handoff_reason"] == "patient_request" and handoff["offers"] == []


def test_luna_responses_sdk(api, monkeypatch):
    provider = build_provider(
        Settings(_env_file=None, llm_api_key="local-placeholder", llm_base_url="")
    )
    assert provider.model == "gpt-6-luna"
    monkeypatch.setitem(app.dependency_overrides, chat_provider, lambda: provider)
    sent = []

    async def capture(request, **kwargs):
        assert str(request.url) == "https://api.openai.com/v1/responses"
        sent.append(json.loads(request.content))
        if len(sent) == 1:
            output = {
                "type": "function_call",
                "id": "fc_1",
                "call_id": "call_1",
                "name": "prepare_booking",
                "arguments": json.dumps({"slot_id": SLOT}),
            }
        else:
            output = {
                "type": "message",
                "id": "msg_1",
                "role": "assistant",
                "status": "completed",
                "content": [
                    {"type": "output_text", "text": "Арай, 10:30, 12 000 ₸.", "annotations": []}
                ],
            }
        return httpx2.Response(
            200,
            request=request,
            json={
                "id": "resp_1",
                "object": "response",
                "created_at": 1,
                "model": "gpt-6-luna",
                "status": "completed",
                "output": [output],
            },
        )

    monkeypatch.setattr(provider._client._client, "send", capture)
    result = api.post("chat", json=ask())
    assert result.status_code == 200, result.text
    assert result.json()["offers"][0]["slot_id"] == SLOT
    first, second = sent
    assert first["model"] == "gpt-6-luna" and first["store"] is False
    assert first["reasoning"]["effort"] == "low" and not first["parallel_tool_calls"]
    assert all(t["strict"] for t in first["tools"])
    assert "create_booking" not in {t["name"] for t in first["tools"]}
    assert second["input"][-1]["type"] == "function_call_output"


def test_booking_history_is_scoped_and_masks_identifiers(api, provider):
    provider.steps = [Call("get_my_bookings", {}), Say("Какой день вам удобен?")]
    sensitive = "Нужен врач. Мой номер +77001111111"
    assert api.post("chat", json=ask(sensitive)).status_code == 200
    assert "77001111111" not in str(provider.requests)
    (booking,) = last_tool_output(provider.requests[-1]["input"])["data"]["bookings"]
    assert booking["clinic_id"] == "arai"
