"""W03. Обезличенный отчёт, согласование и публикация в изолированной МИС."""

import hashlib
import secrets
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.integrations.mydoc.fake.store import ALMATY
from app.integrations.mydoc.models import Slot
from app.web import booking
from app.web.core import Web, require
from app.web.lab import allocate, end

router = APIRouter(tags=["W03 · Спрос и смены"])
_SALT = secrets.token_bytes(32)
Reason = Literal["evening", "saturday", "price", "specialist"]
REASONS = ("evening", "saturday", "price", "specialist")
LIMIT = 3


def pseudonym(ctx, user):
    return hashlib.blake2b(f"{ctx.clinic}/{user}".encode(), key=_SALT, digest_size=16).hexdigest()


def booked(ctx, service_id, visit_id):
    """Only close the open intent for this service and owner."""
    for row in ctx.data.get("intents", {}).values():
        if (
            row["person"] == pseudonym(ctx, ctx.user)
            and row["service"] == service_id
            and not row.get("visit")
        ):
            row["visit"] = visit_id


class Intent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    intent_id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,80}$")
    reason: Reason
    consent: bool = False
    service: Literal["arai-therapist", "arai-lab"] = "arai-lab"
    source: Literal["web", "chat"] = "web"
    start: time = time(18)
    finish: time = time(21)


@router.post("/patient/demand-events")
async def record(ctx: Web, body: Intent):
    require(ctx, "patient")
    if body.start.tzinfo or body.finish.tzinfo or body.start >= body.finish:
        raise HTTPException(422, "interval")
    who = pseudonym(ctx, ctx.user)
    key = who + "/" + body.intent_id
    intents = ctx.data.setdefault("intents", {})
    previous = intents.get(key)
    if previous and (previous["service"] != body.service or previous.get("visit")):
        raise HTTPException(409, "closed")
    intents[key] = dict(
        person=who,
        reason=body.reason,
        source=body.source,
        service=body.service,
        day=ctx.now.date().isoformat(),
        start=body.start.isoformat(),
        finish=body.finish.isoformat(),
    )
    contacts = ctx.data.setdefault("subscribers", {})
    contacts.pop(key, None)
    if body.consent:
        contacts[key] = ctx.user
    return {"status": "updated" if previous else "created", "subscribed": body.consent}


def sample():
    for group, count in enumerate([23, 17, 12, 8]):
        for i in range(count):
            yield (
                f"sample-{group}-{i}",
                dict(
                    person=f"sample-{group}-{i}",
                    reason=REASONS[group],
                    day=f"2026-12-{7 + i % 7:02}",
                    start="18:00:00" if not group else "09:00:00",
                    finish="21:00:00" if not group else "18:00:00",
                    service="arai-therapist",
                    source="chat" if i < 8 else "web",
                ),
            )


class Filters(BaseModel):
    model_config = ConfigDict(extra="forbid")
    period: Literal["sample", "current"] = "sample"
    source: Literal["all", "web", "chat"] = "all"
    service: Literal["all", "arai-therapist", "arai-lab"] = "all"
    weekday: int = Field(default=-1, ge=-1, le=6)
    after: time = time(0)
    until: time = time(23, 59)

    @model_validator(mode="after")
    def interval(self):
        if self.after.tzinfo or self.until.tzinfo or self.after >= self.until:
            raise ValueError("interval")
        return self


def rows(ctx, filters):
    data = sample() if filters.period == "sample" else ctx.data.get("intents", {}).items()
    for key, r in data:
        day = date.fromisoformat(r["day"])
        if filters.period == "current" and (ctx.now.date() - day).days >= 7:
            continue
        if filters.weekday >= 0 and day.weekday() != filters.weekday:
            continue
        if filters.source not in ("all", r["source"]) or filters.service not in (
            "all",
            r["service"],
        ):
            continue
        if r["start"] < filters.until.isoformat() and r["finish"] > filters.after.isoformat():
            yield key, r


def visible(count):
    return count if count == 0 or count >= LIMIT else None


def shifts(ctx):
    return ctx.data.setdefault("shifts", {})


@router.get("/clinic/demand")
async def demand(ctx: Web, filters: Annotated[Filters, Query()]):
    require(ctx, "manager")
    selected = list(rows(ctx, filters))
    open_rows = [r for _, r in selected if not r.get("visit")]
    people = {r["person"]: r["reason"] for r in open_rows}
    visits = {r["visit"] for _, r in selected if r.get("visit")}
    return dict(
        people=visible(len(people)),
        requests=visible(len(open_rows)),
        threshold=LIMIT,
        reasons={name: visible(list(people.values()).count(name)) for name in REASONS},
        offered=visible(sum(bool(r.get("offered")) for _, r in selected)),
        booked=visible(len(visits)),
        completed=visible(
            sum(v.id in visits and v.status == "completed" for v in ctx.client.bookings)
        ),
        updated=ctx.now,
        shifts=list(shifts(ctx).values()),
    )


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid")
    filters: Filters = Filters()
    reason: Reason = "evening"
    doctor: Literal["dana"] = "dana"
    room: Literal["101", "102"] = "101"
    day: date = date(2026, 12, 21)
    start: time = time(18)
    finish: time = time(21)
    minutes: int = Field(default=15, ge=10, le=120)
    pause: int = Field(default=0, ge=0, le=120)
    price: int | None = Field(default=8000, ge=0, le=1000000)
    id: str | None = None
    expected_version: int | None = None


def compute(ctx, m, ident):
    if m.start.tzinfo or m.finish.tzinfo or m.finish <= m.start:
        raise HTTPException(422, "interval")
    first = datetime.combine(m.day, m.start, ALMATY)
    finish = datetime.combine(m.day, m.finish, ALMATY)
    if first <= ctx.now:
        raise HTTPException(422, "past")
    cursor = first
    options = []
    while cursor + timedelta(minutes=m.minutes) <= finish:
        slot = Slot(
            f"shift-{ident}-{cursor:%H%M}",
            ctx.clinic,
            ctx.branch,
            m.doctor,
            "arai-therapist",
            cursor,
            m.minutes,
            Decimal(m.price) if m.price is not None else None,
        )
        if not booking.blocked(ctx, slot) and not any(
            s.doctor_id == m.doctor and s.start < end(slot) and end(s) > cursor
            for s in ctx.client.slots
        ):
            options.append(slot)
        cursor = end(slot) + timedelta(minutes=m.pause)
    candidates = {}
    contacts = ctx.data.get("subscribers", {})
    for key, row in rows(ctx, m.filters):
        if row.get("visit") or row["reason"] != m.reason or row["service"] != "arai-therapist":
            continue
        if row["reason"] == "saturday" and m.day.weekday() != 5:
            continue
        who = contacts.get(key)
        candidates[row["person"]] = [
            s
            for s in options
            if row["start"] <= s.start.time().isoformat()
            and end(s).time().isoformat() <= row["finish"]
            and booking.compatible(ctx, s, who or row["person"])
        ]
    matched = allocate(candidates)
    fits = visible(len(matched))
    estimate = fits * m.price if fits is not None and m.price is not None else None
    return (
        dict(
            available=len(options),
            fits=fits,
            estimate=estimate,
            times=[s.start.isoformat() for s in options],
        ),
        options,
        matched,
    )


@router.post("/clinic/shifts/preview")
async def preview(ctx: Web, data: Model):
    require(ctx, "manager")
    ident = data.id or uuid4().hex
    version = 1
    if data.id:
        previous = shifts(ctx).get(ident)
        booking.check(previous, data.expected_version)
        if previous["status"] == "published":
            raise HTTPException(409, "published")
        version = previous["version"] + 1
    result, _, _ = compute(ctx, data, ident)
    row = dict(
        id=ident,
        status="draft",
        version=version,
        model=data.model_dump(mode="json", exclude={"id", "expected_version"}),
        **result,
    )
    shifts(ctx)[ident] = row
    return row


@router.get("/doctor/shifts")
async def requests(ctx: Web):
    require(ctx, "doctor")
    return [
        dict(
            id=r["id"],
            version=r["version"],
            model={
                k: r["model"][k] for k in ("room", "day", "start", "finish", "pause", "minutes")
            },
        )
        for r in shifts(ctx).values()
        if r["model"]["doctor"] == ctx.user and r["status"] == "awaiting_doctor"
    ]


class Action(BaseModel):
    action: Literal["submit", "approve", "reject", "publish", "reconcile"]
    expected_version: int


@router.post("/clinic/shifts/{id}/actions")
async def act(ctx: Web, id: str, data: Action):
    decision = data.action in ("approve", "reject")
    require(ctx, "doctor" if decision else "manager")
    row = shifts(ctx).get(id)
    booking.check(row, data.expected_version)
    model = Model(**row["model"])
    if decision and model.doctor != ctx.user:
        raise HTTPException(403, "doctor")
    old, new = {
        "submit": ("draft", "awaiting_doctor"),
        "approve": ("awaiting_doctor", "approved"),
        "reject": ("awaiting_doctor", "draft"),
        "publish": ("approved", "published"),
        "reconcile": ("published", "published"),
    }[data.action]
    if old != row["status"] or not row["available"]:
        raise HTTPException(409, "state")
    if data.action == "reconcile":
        return {"verified": all(any(s.id == sid for s in ctx.client.slots) for sid in row["slots"])}
    if data.action == "publish":
        result, slots, matching = compute(ctx, model, id)
        if result["times"] != row["times"]:
            raise HTTPException(409, "changed")
        ctx.client.slots.extend(slots)
        row["slots"] = [s.id for s in slots]
        if model.filters.period == "current" and model.price is not None:
            queue = booking.state(ctx)["requests"]
            for key, intent in rows(ctx, model.filters):
                user = ctx.data.get("subscribers", {}).get(key)
                slot = matching.get(intent["person"])
                if (
                    not user
                    or not slot
                    or intent["reason"] != model.reason
                    or intent.get("offered")
                    or intent.get("visit")
                ):
                    continue
                req_id = uuid4().hex
                req = booking.RequestData(
                    consent=True,
                    day=model.day,
                    expires=slot.start,
                    start=time.fromisoformat(intent["start"]),
                    finish=time.fromisoformat(intent["finish"]),
                )
                queue[req_id] = req.model_dump(mode="json") | dict(
                    user=user,
                    doctor_id=model.doctor,
                    id=req_id,
                    created=ctx.now.isoformat(),
                    status="open",
                    version=1,
                    service_id=slot.service_id,
                )
                booking.issue(ctx, user, slot, req=queue[req_id])
                intent["offered"] = True
                matching.pop(intent["person"])
    booking.bump(row, new)
    if decision:
        ctx.notify("manager", new, id, row["version"], "/clinic/demand")
    elif data.action == "submit":
        ctx.notify(model.doctor, "shift", id, row["version"], "/doctor/tasks")
    return {"status": new, "version": row["version"]}
