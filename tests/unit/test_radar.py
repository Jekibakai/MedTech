"""Радар на общей демо-МИС и ответах API v1.1 + Green через MockTransport."""

import json
from dataclasses import replace
from datetime import datetime, timedelta
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI

from app.core.config import Settings as Config
from app.domain.no_show import Event, History, Settings, Visit, analyze, score
from app.domain.waitlist import Entry
from app.integrations.mydoc.fake.store import ALMATY
from app.integrations.mydoc.live import LiveAccount, LiveMyDocClient, MyDocHttp
from app.integrations.notifications import Delivery
from app.services.waitlist import WaitlistStore
from app.web.api import install_web
from tests.unit.test_live_mydoc import DAY, DAY_TS, PATIENT, FakeMyDocServer, ok
from tests.web_support import ORIGIN, browser

RADAR = "/clinic/radar"
CONFIRM = RADAR + "/confirm"
RESPOND = RADAR + "/demo-reply"
SETTINGS = RADAR + "/settings"
HOOK = "/api/v1/integrations/green/webhook"
AT = datetime(2026, 12, 17, 8, 30, tzinfo=ALMATY)


def test_control_smoothing_factors_and_backtest():
    visit = Visit(AT, 15000, 21)
    result = score(visit, History(5, 2), 0.12, Settings())
    assert result.probability == pytest.approx(0.38, abs=0.01)
    assert result.expected_loss == pytest.approx(5700, abs=100)
    assert result.color == "red" and len(result.reasons) == 3
    plain = Visit(AT.replace(hour=10), 15000)
    assert score(plain, History(), 0.12, Settings()).probability == pytest.approx(0.12)
    assert History(29, 12).base_rate == 0.1 and History(30, 12).base_rate == 0.4
    modified = replace(plain, prepaid=True, confirmed=True, lead_days=900, primary=True)
    expected = 1.11 * 1.8 * 0.5 * 0.3 * 1.3
    risk = score(modified, History(recent_change=True), 0.5, Settings())
    assert risk.probability == pytest.approx(expected / (1 + expected))
    events = [Event("a", plain, "no_show"), Event("a", plain, "arrived")]
    first = analyze(events, AT + timedelta(days=1), AT, Settings())
    assert first.forecast == 0.2 and first.green == 50 and first.red is None
    events.append(Event("a", replace(plain, start=AT + timedelta(days=2)), "no_show"))
    assert first == analyze(events, AT + timedelta(days=1), AT, Settings())


def test_staff_rights_scores_delivery_and_settings():
    with browser() as api:
        assert api.get(RADAR).status_code == 403
        assert api.as_user("registrar").get(SETTINGS).status_code == 403
        assert api.post(SETTINGS, json={}).status_code == 403
        board = api.get(RADAR).json()
        assert {r["color"] for r in board["visits"]} == {"red", "yellow", "green"}
        assert board["delivery"] == "demo" and board["history"]["red"] > board["history"]["green"]
        losses = [r["expected_loss"] for r in board["visits"]]
        assert losses == sorted(losses, reverse=True)
        assert abs(sum(losses) - board["expected_loss"]) < 3
        assert api.post(CONFIRM, json={"visit_ids": ["radar-0", "not-here"]}).status_code == 403
        headers = {"Idempotency-Key": "first"}
        body = {"visit_ids": ["radar-0"]}
        assert api.post(CONFIRM, json=body, headers=headers).json()["queued"] == 1
        assert api.post(CONFIRM, json=body, headers=headers).json()["queued"] == 1
        assert api.post(CONFIRM, json=body).json()["skipped"] == 1
        assert api.as_user("manager").post(CONFIRM, json=body).json()["skipped"] == 1
        assert api.post(SETTINGS, json={"yellow": 40}).status_code == 422
        assert api.post(SETTINGS, json={"yellow": 10}).json()["yellow"] == 10
        assert api.get(SETTINGS).json()["yellow"] == 10
        assert (
            api.post(RESPOND, json={"visit_id": "radar-0", "answer": "1"}).json()["status"]
            == "confirmed"
        )
        assert api.get(RADAR).json()["expected_loss"] < board["expected_loss"]
        assert (
            api.get(RADAR + "?language=kk").json()["visits"][0]["reasons"]
            != board["visits"][0]["reasons"]
        )
        api.workspace.radar.config = Config(_env_file=None, radar_branches=[])
        assert api.get(RADAR).status_code == 403


def test_move_cancel_waitlist_and_handoff():
    with browser() as api:
        api.as_user("manager")
        state = api.workspace.gateway.state
        candidate = Entry(
            "1",
            1,
            "aliya",
            "arai",
            "arai-center",
            "demo-control-23",
            "arai-therapist",
            "dana",
            False,
            AT + timedelta(days=6),
            api.client.now,
        )
        state.waitlist = WaitlistStore(clock=lambda: api.client.now, entries={"1": candidate})
        assert (
            api.post(CONFIRM, json={"visit_ids": ["radar-0", "radar-1", "radar-3"]}).json()[
                "queued"
            ]
            == 3
        )
        assert (
            api.post(RESPOND, json={"visit_id": "radar-0", "answer": "3"}).json()["status"]
            == "cancelled"
        )
        assert candidate.offer.slot_id == "s-radar-0"
        body = {"visit_id": "radar-1", "answer": "2"}
        response = api.post(RESPOND, json=body).json()
        assert response["status"] == "select" and len(response["slots"]) == 3
        assert api.post(RESPOND, json=body).json()["status"] == "moved"
        assert api.post(RESPOND, json=body).status_code == 409
        assert len([b for b in api.client.bookings if b.id == "radar-1"]) == 1
        report = api.get(RADAR + "/report?from=2026-12-01&to=2026-12-17").json()
        assert report["cancelled"] == report["moved"] == 1 and report["saved"] > 0
        api.post("/web/demo/advance?minutes=440", json={})
        assert any(row["status"] == "call" for row in api.get(RADAR).json()["visits"])
        tasks = api.as_user("registrar").get("/clinic/angime/dialogs").json()
        assert any(d["handoff_reason"] == "radar_call" for d in tasks)


class Server(FakeMyDocServer):
    def route(self, method, path, q, body):
        if path == "journalpayments":
            return ok(
                [
                    {
                        "record_id": 123,
                        "branch_id": 2,
                        "status": 1,
                        "client_id": 777,
                        "money": 4000,
                        "operation_type": "income",
                    }
                ]
            )
        return super().route(method, path, q, body)


@pytest.mark.parametrize("action", ["1", "2", "3", "?"])
async def test_live_with_mock_transports_and_verified_whatsapp(monkeypatch, action):
    cfg = Config(
        _env_file=None,
        radar_branches=["md-2", "md-19"],
        radar_accounts=[
            dict(login="frontdesk", password="fixture", role="registrar", branches=[2, 19])
        ],
        whatsapp_enabled=True,
        green_api_url="https://green.test",
        green_api_token="test",
        green_api_instance_id="123",
        green_webhook_secret="sample",
    )
    monkeypatch.setattr("app.web.core.get_settings", lambda: cfg)
    server = Server()
    server.journal = [
        {
            "id": 123,
            "patient_id": 777,
            "day": DAY_TS,
            "timefrom": 32400,
            "timeto": 33600,
            "master_id": 435,
            "status": 1,
            "rec_status": 1,
            "branch_id": 2,
            "details": [{"service_id": 9369, "cost": 8000}],
        },
        {
            "id": 999,
            "patient_id": 777,
            "day": DAY_TS,
            "timefrom": 32400,
            "master_id": 435,
            "status": 1,
            "rec_status": 1,
            "branch_id": 42,
        },
    ]
    gateway = FastAPI()
    http = MyDocHttp(
        "https://mydoc.test/api/",
        "token-123",
        min_interval=0,
        transport=httpx.MockTransport(server),
    )
    gateway.state.mydoc = LiveMyDocClient.connect(
        http, accounts=[LiveAccount("patient", PATIENT["phone"], PATIENT["password"])]
    )
    workspace = install_web(gateway, False)
    sent = []

    def green(req):
        sent.append((req.url.path.split("/")[-2], json.loads(req.content)))
        return httpx.Response(200, json={"idMessage": "outgoing"})

    radar = workspace.radar
    radar.channel = Delivery(cfg, httpx.MockTransport(green))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=gateway), base_url=ORIGIN
    ) as api:
        access = await api.post(
            "/api/v1/web/staff-session",
            json={"login": "frontdesk", "password": "fixture", "role": "registrar"},
        )
        auth = access.json()
        assert auth["branch"] == "md-2" and auth["clinic"] == "md"
        headers = {
            "Authorization": "Bearer " + auth["access_token"],
            "X-Role": "registrar",
            "X-Clinic-Id": "md",
            "X-Branch-Id": "md-2",
            "Idempotency-Key": "send",
        }
        path = "/api/v1/clinic/radar"
        query = f"?day={DAY}"
        assert (await api.get(path, headers={**headers, "X-Branch-Id": "md-42"})).status_code == 403
        other = await api.get(path + query, headers={**headers, "X-Branch-Id": "md-19"})
        assert other.json()["visits"] == []
        data = (await api.get(path + query, headers=headers)).json()
        assert data["delivery"] == "whatsapp" and len(data["visits"]) == 1
        row = data["visits"][0]
        assert row["can_send"] and row["risk"] == 5.3 and row["price"] == 8000
        body = {"visit_ids": [row["id"]]}
        assert (await api.post(path + "/confirm" + query, headers=headers, json=body)).json()[
            "queued"
        ] == 1
        item = radar.queue.get_nowait()
        await radar.send(item)
        assert sent[0][0] == "sendInteractiveButtons"
        assert all(
            s not in sent[0][1]["body"] for s in (row["patient"], row["doctor"], row["service"])
        )
        assert "1, 2" in sent[0][1]["body"]
        sender = sent[0][1]["chatId"]

        def message(answer, address=sender):
            return dict(
                typeWebhook="incomingMessageReceived",
                instanceData={"idInstance": 123},
                senderData={"sender": address, "chatId": address},
                idMessage=uuid4().hex,
                messageData={"textMessageData": {"textMessage": answer}},
            )

        assert (await api.post(HOOK, json=message("3"))).status_code == 403
        assert (await api.post(HOOK + "?secret=sample", json=message("3"))).status_code == 403
        api.headers["Authorization"] = "Bearer other"
        assert (await api.post(HOOK, json=message("3"))).status_code == 403
        api.headers["Authorization"] = "Bearer sample"
        assert (
            await api.post(HOOK, json={**message("3"), "instanceData": {"idInstance": 1}})
        ).status_code == 403
        await api.post(HOOK, json=message("3", "77000000000@c.us"))
        assert item.status == "sent"
        payload = message(action)
        if action == "2":
            payload["messageData"] = {
                "templateButtonReplyMessage": {"selectedId": "2", "stanzaId": "outgoing"}
            }
        assert (await api.post(HOOK, json=payload)).status_code == 200
        await api.post(HOOK, json=payload)
        if action == "2":
            assert item.status == "select" and len(item.choices) == 3
            payload = message("2")
            await api.post(HOOK, json=payload)
            await api.post(HOOK, json=payload)
            assert item.status == "moved" and server.journal[0]["timefrom"] == 37200
            assert sum(m == "PATCH" for m, _, _ in server.requests) == 1
        elif action == "3":
            assert item.status == "cancelled" and server.journal[0]["rec_status"] == 0
            assert sum(m == "DELETE" for m, _, _ in server.requests) == 1
        elif action == "?":
            assert item.repeated and len(sent) == 2
            await api.post(HOOK, json=message("?"))
            assert item.status == "call" and len(sent) == 2
        else:
            assert item.status == "confirmed"
            updated = (await api.get(path + query, headers=headers)).json()
            assert updated["expected_loss"] < data["expected_loss"]
    await http.aclose()
