"""W07. Согласование маршрута с пациентом и последовательная запись в демо-МИС."""

from datetime import date
from hashlib import sha256
from itertools import product
from uuid import uuid4

from fastapi import APIRouter, HTTPException
from pydantic import Field

from app.domain.planner import PlannerInput
from app.integrations.mydoc.client import UnavailableError
from app.integrations.mydoc.fake import FakeMyDocClient
from app.integrations.mydoc.fake.planner import ACTIVE
from app.integrations.mydoc.models import RequestContext, Slot
from app.services.booking import BookingService
from app.web import grants
from app.web.core import Web, require
from app.web.trip import TripQuery, route, seed_trip

router = APIRouter()
router.include_router(grants.router)


def seed(client: FakeMyDocClient):
    seed_trip(client)
    grants.seed(client)


def _fixed(ctx: Web, owner: str, day: date):
    return [
        b
        for b in ctx.client.bookings
        if b.patient_id == owner
        and b.status in ACTIVE
        and b.slot.clinic_id == ctx.clinic
        and b.slot.start.date() == day
    ]


def fits_ride(ctx: Web, patient_id: str, slot: Slot, replace_id: str | None = None) -> bool:
    """Для W01/W04. Замена не должна нарушать уже подтверждённый маршрут."""
    day = slot.start.date()
    key = f"{patient_id}/{day}"
    q = ctx.data.get("rides", {}).get(key)
    if not q:
        return True
    slots = [
        b.slot for b in _fixed(ctx, patient_id, day) if b.id != replace_id and b.slot.id != slot.id
    ]
    return (
        route(TripQuery.model_validate(q), [*slots, slot], ctx.client.planner_state.rules)["reason"]
        is None
    )


def _rights(ctx: Web):
    rights = ctx.client.grants.get(ctx.user, {}).get("patient", {})
    return {
        branch: perms
        for branch, perms in rights.items()
        if "visits" in perms and "booking" in perms
    }


def _plans(ctx: Web, q: TripQuery) -> tuple[list[dict], dict]:
    from app.web.booking import CONTROL, allowed, deadline, rule_for

    rights = _rights(ctx)
    fixed = _fixed(ctx, ctx.user, q.day)
    if any(b.slot.branch_id not in rights for b in fixed):
        raise HTTPException(403, "access_denied")
    pinned = {b.slot.id: b.id for b in fixed}
    needed = [svc for svc in q.service_ids if not any(b.slot.service_id == svc for b in fixed)]
    choices = {svc: [] for svc in needed}
    for slot in ctx.client.slots:
        if (
            slot.service_id in choices
            and slot.clinic_id == ctx.clinic
            and slot.branch_id in rights
            and slot.start.date() == q.day
            and slot.start > ctx.now
            and slot.id not in ctx.client.taken
            and allowed(ctx, slot)
        ):
            choices[slot.service_id].append(slot)
    plans = []
    issue = {"reason": "no_slots"}
    branches = {b.id: b for c in ctx.client.clinics if c.id == ctx.clinic for b in c.branches}
    doctors = {doc.id: doc.name for doc in ctx.client.doctors}
    for combo in product(*choices.values()):
        plan = route(q, [*(b.slot for b in fixed), *combo], ctx.client.planner_state.rules)
        if plan["reason"]:
            if plan.get("margin_minutes", -9999) >= issue.get("margin_minutes", -9999):
                issue = {
                    k: v
                    for k, v in plan.items()
                    if k in {"reason", "margin_minutes", "at", "at_stop"}
                }
            continue
        for step in plan["steps"]:
            step["visit_id"] = pinned.get(step["slot_id"])
            step["address"] = branches[step["branch_id"]].address
            step["doctor"] = doctors.get(step["doctor_id"])
            if step["service_id"] == "arai-lab":
                step["rule_version"] = rule_for(ctx, q.day).expected_version
                due = deadline(ctx, ctx.user, CONTROL)
                step["deadline"] = due.isoformat() if due else None
        plans.append(plan)

    def order(p):
        if q.sort == "price":
            return (float(p["total"]) if p["total"] else float("inf"), p["at_stop"])
        return (p["changes"] if q.sort == "changes" else 0, p["at_stop"])

    return sorted(plans, key=order), issue


def _version(step: dict) -> str:
    return sha256(
        str(sorted((k, v) for k, v in step.items() if k != "visit_id")).encode()
    ).hexdigest()


@router.post("/patient/trips/preview", tags=["W07"])
async def preview(ctx: Web, body: TripQuery) -> dict:
    require(ctx, "patient")
    plans, issue = _plans(ctx, body)
    for plan in plans[:3]:
        tid = uuid4().hex
        rows = [
            {"slot_id": s["slot_id"], "version": _version(s), "visit_id": s["visit_id"]}
            for s in plan["steps"]
        ]
        record = {
            "owner": ctx.user,
            "query": body.model_dump(mode="json"),
            "steps": rows,
            "created_at": ctx.now.isoformat(),
            "source": "manual",
            "status": "preview",
            "version": 1,
        }
        ctx.data.setdefault("trips", {})[tid] = record
        plan.update(id=tid, status="preview", version=1)
    return {
        "plans": plans[:3],
        "issue": None if plans else issue,
        "fixed_count": len(_fixed(ctx, ctx.user, body.day)),
        "source": "manual",
        "estimated_at": ctx.now.isoformat(),
        "timezone": "Asia/Almaty",
    }


class ConfirmTrip(PlannerInput):
    expected_version: int = Field(ge=1)
    allow_partial: bool = Field(strict=True)


def _result(record: dict, status: str):
    record.update(status=status, version=record["version"] + 1)
    return {
        "status": status,
        "version": record["version"],
        "steps": [{"slot_id": s["slot_id"], "visit_id": s["visit_id"]} for s in record["steps"]],
    }


@router.post("/patient/trips/{id}/confirm", tags=["W07"])
async def confirm(ctx: Web, id: str, body: ConfirmTrip) -> dict:
    from app.web.booking import close_requests

    require(ctx, "patient")
    record = ctx.data.get("trips", {}).get(id)
    if not record or record["owner"] != ctx.user:
        raise HTTPException(403, "access_denied")
    if not body.allow_partial:
        raise HTTPException(422, "partial_consent")
    if record["version"] != body.expected_version or record["status"] not in {"preview", "pending"}:
        raise HTTPException(409, "changed")
    q = TripQuery.model_validate(record["query"])
    steps = record["steps"]
    rights = _rights(ctx)
    if record["status"] == "pending":
        for s in steps:
            if s.get("key") and not s["visit_id"]:
                try:
                    found = await ctx.client.find_booking(
                        patient_id=ctx.user, idempotency_key=s["key"]
                    )
                except UnavailableError:
                    return _result(record, "pending")
                if found:
                    s["visit_id"] = found.id
                    if found.slot.service_id == "arai-lab":
                        close_requests(ctx, found.id)
    plans, _ = _plans(ctx, q)
    current = next(
        (
            p
            for p in plans
            if [_version(s) for s in p["steps"]] == [s["version"] for s in steps]
            and [s["visit_id"] for s in p["steps"]] == [s["visit_id"] for s in steps]
        ),
        None,
    )
    if not current or current["total"] is None:
        if any(s.get("key") and s["visit_id"] for s in steps):
            return _result(record, "partial")
        record.update(status="changed", version=record["version"] + 1)
        raise HTTPException(409, "changed")

    for row, step in zip(steps, current["steps"], strict=True):
        if row["visit_id"]:
            continue
        branch = step["branch_id"]
        key = row.setdefault("key", f"trip-{id}-{row['slot_id']}")
        try:
            outcome = await BookingService(ctx.client).confirm(
                patient_id=ctx.user,
                slot_id=row["slot_id"],
                idempotency_key=key,
                ctx=RequestContext(ctx.user, "patient", ctx.clinic, branch, rights[branch]),
            )
        except UnavailableError:
            return _result(record, "pending")
        if outcome.status == "unavailable":
            return _result(record, "pending")
        if not outcome.booking:
            return _result(record, "partial" if any(s["visit_id"] for s in steps) else "changed")
        row["visit_id"] = outcome.booking.id
        if step["service_id"] == "arai-lab":
            close_requests(ctx, outcome.booking.id)
    ctx.data.setdefault("rides", {})[f"{ctx.user}/{q.day}"] = record["query"]
    return _result(record, "completed")
