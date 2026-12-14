from dataclasses import replace
from datetime import timedelta

import httpx
import pytest

from app.core.config import Settings
from app.integrations.mydoc.fake import FakeMyDocClient
from app.integrations.notifications import Delivery
from app.services.auth import Sessions, select_context
from app.services.notifications import Alerts, Preference


@pytest.mark.asyncio
async def test_single_channel_events_and_logout():
    delivered = []

    def send(req):
        delivered.append(req)
        return httpx.Response(200, json={"data": {"status": "ok", "id": "ticket"}})

    client = FakeMyDocClient.with_visits()
    sender = Delivery(Settings(_env_file=None, push_enabled=True), httpx.MockTransport(send))
    sessions = Sessions()
    alerts = Alerts(sender, sessions)
    tok = sessions.issue("aliya")
    ctx = select_context(await client.access("aliya"), "patient", "arai", "arai-center")
    pref = Preference(channel="push", push_token="ExpoPushToken[abcdefghijklmnop]", language="kk")
    await alerts.subscribe(client, ctx, tok.access_token, pref)
    assert not delivered
    visit = next(v for v in client.bookings if v.id == "visit-s-arai-1219-1000")
    index = client.bookings.index(visit)
    client.bookings[index] = replace(
        visit, slot=replace(visit.slot, start=client.now + timedelta(hours=49))
    )
    await alerts.flush(client)
    await alerts.flush(client)
    assert len(delivered) == 1 and b"aliya" not in delivered[0].content
    client.now += timedelta(hours=1)
    await alerts.flush(client)
    assert len(delivered) == 2
    tok = sessions.refresh(tok.refresh_token)
    client.now += timedelta(hours=46)
    await alerts.flush(client)
    await alerts.flush(client)
    assert len(delivered) == 3
    sessions.logout(tok.access_token)
    client.bookings[index] = replace(visit, status="cancelled")
    await alerts.flush(client)
    assert len(delivered) == 3 and not alerts.subscribers


@pytest.mark.asyncio
async def test_green_transport_accepted_once():
    messages = []

    def send(req):
        messages.append(req)
        return httpx.Response(200, json={"idMessage": "accepted"})

    sender = Delivery(
        Settings(
            _env_file=None,
            green_api_url="https://example.test",
            green_api_instance_id="100",
            green_api_token="test-token",
            whatsapp_enabled=True,
        ),
        httpx.MockTransport(send),
    )
    await sender.whatsapp("+77000000000", "Test")
    assert len(messages) == 1 and messages[0].url.path == "/waInstance100/sendMessage/test-token"
    assert b"77000000000@c.us" in messages[0].content


@pytest.mark.asyncio
async def test_push_refused_after_revocation():
    sent = []
    alerts = Alerts(
        Delivery(
            Settings(_env_file=None, push_enabled=True),
            httpx.MockTransport(lambda r: sent.append(r)),
        ),
        Sessions(),
    )
    client = FakeMyDocClient.with_visits()
    ctx = select_context(await client.access("aliya"), "patient", "arai", "arai-center")
    token = alerts.sessions.issue("aliya").access_token
    await alerts.subscribe(
        client, ctx, token, Preference(channel="push", push_token="ExpoPushToken[abcdefghijklmnop]")
    )
    client.grants["aliya"]["patient"].pop("arai-center")
    await alerts.flush(client)
    assert not sent and not alerts.subscribers


@pytest.mark.asyncio
@pytest.mark.parametrize("later", [True, False])
async def test_push_token_revoked_at_ticket_or_receipt(later, monkeypatch):
    from app.services import notifications

    now = 0
    monkeypatch.setattr(notifications, "monotonic", lambda: now)
    invalid = {"status": "error", "details": {"error": "DeviceNotRegistered"}}

    def send(req):
        if req.url.path.endswith("getReceipts"):
            assert b"ticket" in req.content and b"PushToken" not in req.content
            return httpx.Response(200, json={"data": {"ticket": invalid}})
        ticket = {"status": "ok", "id": "ticket"} if later else invalid
        return httpx.Response(200, json={"data": ticket})

    alerts = Alerts(
        Delivery(Settings(_env_file=None, push_enabled=True), httpx.MockTransport(send)), Sessions()
    )
    client = FakeMyDocClient.with_visits()
    ctx = select_context(await client.access("aliya"), "patient", "arai", "arai-center")
    token = alerts.sessions.issue("aliya").access_token
    await alerts.subscribe(
        client, ctx, token, Preference(channel="push", push_token="ExpoPushToken[abcdefghijklmnop]")
    )
    visit = next(v for v in client.bookings if v.id == "visit-s-arai-1219-1000")
    client.bookings[client.bookings.index(visit)] = replace(visit, status="cancelled")
    await alerts.flush(client)
    assert bool(alerts.subscribers) == later
    now += 901
    await alerts.flush(client)
    assert not alerts.subscribers and not alerts.pending
