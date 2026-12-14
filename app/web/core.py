"""Общая демонстрационная МИС и транзакция веб-кабинета."""

import asyncio
import json
import secrets
import sqlite3
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from pathlib import Path
from typing import Annotated
from uuid import uuid4

from fastapi import Depends, HTTPException, Request

from app.core.config import get_settings
from app.integrations.mydoc.client import InvalidCredentialsError
from app.integrations.mydoc.fake import FakeMyDocClient
from app.integrations.mydoc.fake.care_store import seed_drug
from app.integrations.mydoc.fake.patient import PATIENT_FEATURES
from app.integrations.mydoc.fake.store import ALMATY
from app.integrations.mydoc.models import Booking, Slot
from app.integrations.mydoc.radar import seed as seed_radar
from app.services.auth import Sessions
from app.services.radar import Radar

EXTRA = ("nurlan", "dina", "arman", "madina")
STAFF = {"registrar", "manager", "helper"}
PHONES = {
    "aliya": "+77000000001",
    "dana": "+77000000002",
    **{u: f"+770000000{i}" for i, u in enumerate(EXTRA, 71)},
}
FEATURES = {
    "patient": {
        "W01": "booking",
        "W02": "documents",
        "W03": "booking",
        "W04": "visits",
        "W05": "visits",
        "W06": "care",
        "W07": "booking",
    },
    "doctor": {"W02": "chart", "W03": "schedule", "W06": "care"},
    "registrar": {"W01": "requests", "W04": "moves", "A01": "angime"},
    "manager": {"W01": "rules", "W03": "demand", "A01": "angime"},
    "helper": {"W05": "grants"},
}


def fixtures(client=None) -> FakeMyDocClient:
    from app.web import booking, clinical, travel

    client = client or FakeMyDocClient.with_visits()
    client.now = datetime(2026, 12, 16, 10, 40, tzinfo=ALMATY)
    for user in EXTRA:
        client.accounts[PHONES[user]] = (user, f"{user}-demo")
        client.grants[user] = {"patient": {"arai-center": PATIENT_FEATURES}}
    slot = Slot(
        "s-arai-1223-1000",
        "arai",
        "arai-center",
        "dana",
        "arai-therapist",
        client.now.replace(day=23, minute=0),
        30,
        next(s.price for s in client.services if s.id == "arai-therapist"),
    )
    client.slots.append(slot)
    # Свободные окна для запроса «ертең таңертең» на часах демо-МИС.
    for hour, minute in ((10, 30), (11, 0)):
        start = (client.now + timedelta(days=1)).replace(hour=hour, minute=minute)
        client.slots.append(replace(slot, id=f"s-arai-{start:%m%d-%H%M}", start=start))
    client.taken.add(slot.id)
    client.bookings.append(Booking("demo-control-23", slot, "aliya", "confirmed", "control"))
    clinical.seed_clinical(client)
    seed_drug(client)
    booking.seed(client)
    travel.seed(client)
    if "arai-center" in get_settings().radar_branches:
        seed_radar(client)
    return client


class Workspace:
    """One worker. Reset SQLite and the fake data source together."""

    def __init__(self, gateway, demo: bool):
        self.gateway = gateway
        self.demo = demo
        # Extra HTTPS origin allowed to change state (PANEL_ORIGIN), empty - only the gateway.
        self.panel_origin = ""
        self.sessions = getattr(gateway.state, "sessions", None) or Sessions(
            access_ttl=3600, refresh_ttl=3600
        )
        self.profiles = {}
        self.lock = asyncio.Lock()
        self.secret = secrets.token_bytes(32)
        self.db = sqlite3.connect(":memory:", check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript((Path(__file__).parent / "migrations/001_up.sql").read_text())
        # MyDoc of the gateway: real clinic accounts (clinic md) sign in here even in demo mode.
        self.live = getattr(gateway.state, "mydoc", None)
        # Standalone cabinet tests may supply only a minimal MyDoc adapter.
        self.shared = (
            demo and isinstance(self.live, FakeMyDocClient) and hasattr(gateway.state, "sessions")
        )
        self.staff = Sessions(access_ttl=3600, refresh_ttl=3600)
        if self.shared:
            previous = self.live.now
            self.client = fixtures(self.live)
            self.demo_now = self.client.now
            if type(self.live) is not FakeMyDocClient:
                self.live.now = previous  # never advance the clock of the live clinic
        else:
            self.client = fixtures() if demo else self.live
            self.demo_now = None
        self.radar = Radar(self, get_settings())

    @property
    def clock(self):
        if self.shared and type(self.client) is not FakeMyDocClient:
            return self.demo_now
        return self.client.now

    def mis(self, live: bool):
        return self.live if live else self.client

    def reset(self):
        from app.services import angime

        if self.shared:
            if type(self.client) is not FakeMyDocClient:
                raise HTTPException(403, "live_reset_disabled")
            fresh = fixtures()
            fresh.faults.update(self.client.faults)
            fresh.show_codes = self.client.show_codes
            fresh.drug_scan_branches = self.client.drug_scan_branches
            fresh.voice_angime_branches = self.client.voice_angime_branches
            fresh.care.policies.update(self.client.care.policies)
            self.client.__dict__.update(vars(fresh))
        else:
            self.client = fixtures()
        self.client.on_booking = self.radar.refresh
        self.radar.attempts.clear()
        self.radar.settings.clear()
        self.radar.history.clear()
        box = angime.inbox_of(self.gateway.state)
        box.reset()
        if isinstance(getattr(self.gateway.state, "mydoc", None), FakeMyDocClient):
            angime.seed(box)
        self.db.execute("DELETE FROM workflow")
        self.db.execute("DELETE FROM event")
        self.db.execute("DELETE FROM operation")


@dataclass
class Context:
    workspace: Workspace
    user: str
    role: str
    clinic: str
    branch: str
    key: str
    data: dict
    features: list[str]
    live: bool = False

    @property
    def client(self) -> FakeMyDocClient:
        return self.workspace.mis(self.live)

    @property
    def now(self) -> datetime:
        return self.client.now if self.live else self.workspace.clock

    async def verify(self, password: str) -> None:
        try:
            if (
                await self.client.authenticate("patient", PHONES.get(self.user, ""), password)
                == self.user
            ):
                return
        except InvalidCredentialsError:
            pass
        raise HTTPException(403, "reauth")

    def notify(self, user: str, kind: str, object_id: str, version: int, path: str):
        self.workspace.db.execute(
            "INSERT OR IGNORE INTO event"
            "(id,clinic,branch,recipient,kind,object,version,path,created)"
            " VALUES (?,?,?,?,?,?,?,?,?)",
            (
                uuid4().hex,
                self.clinic,
                self.branch,
                user,
                kind,
                object_id,
                version,
                path,
                self.now.isoformat(),
            ),
        )

    def save(self):
        for module, state in self.data.items():
            self.workspace.db.execute(
                """INSERT INTO workflow(clinic,branch,module,payload,author,updated)
                   VALUES (?,?,?,?,?,?) ON CONFLICT(clinic,branch,module) DO UPDATE SET
                   payload=excluded.payload,version=version+1,author=excluded.author,
                   updated=excluded.updated WHERE payload!=excluded.payload""",
                (
                    self.clinic,
                    self.branch,
                    module,
                    json.dumps(state, ensure_ascii=False),
                    self.user,
                    self.now.isoformat(),
                ),
            )


def require(ctx: Context, *roles: str):
    if ctx.role not in roles:
        raise HTTPException(403, "forbidden")


async def current(request: Request) -> Context:
    return request.state.ctx


Web = Annotated[Context, Depends(current)]
