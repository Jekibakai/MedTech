"""W02. Пациент разрешает сверку конкретной версии, решение принимает врач."""

from dataclasses import asdict
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, StrictBool

from app.domain.follow_up import Identifier, Input
from app.web import reuse
from app.web.commitments import router as commitments_router
from app.web.commitments import seed_clinical as seed_clinical
from app.web.core import Web, require

router = APIRouter(tags=["W02 · Проверка результатов"])
router.include_router(commitments_router)
ORDER = "task-aliya-lab"


class ReusePair(Input):
    line_id: Identifier
    document_id: Identifier
    document_version: int = Field(ge=1)
    expected_version: int = Field(ge=0)
    answer: str = Field(default="", max_length=500)


class ReuseRequest(Input):
    consent: StrictBool
    doctor_id: Identifier
    order_id: Identifier
    order_version: int = Field(ge=1)
    pairs: list[ReusePair] = Field(min_length=1, max_length=10)


class ReuseDecision(Input):
    action: Literal["accept", "repeat", "clarify"]
    expected_version: int = Field(ge=1)
    reason: str = Field(min_length=1, max_length=500)


class ReviewReceipt(BaseModel):
    id: str
    status: str
    version: int


class ReuseReceipt(BaseModel):
    remaining: int | None
    reviews: list[ReviewReceipt]


class DecisionReceipt(ReviewReceipt):
    remaining: int | None


def _order(ctx: Web):
    order = ctx.client.care.tasks.get(ORDER)
    if not order:
        return None
    p = order.participants
    user = p.doctor if ctx.role == "doctor" else p.patient
    feature = "chart" if ctx.role == "doctor" else "documents"
    permissions = ctx.client.grants.get(ctx.user, {}).get(ctx.role, {}).get(ctx.branch, ())
    if (
        ctx.user != user
        or feature not in permissions
        or p.clinic != ctx.clinic
        or p.branch != ctx.branch
        or order.superseded_by
        or not any(
            b.id == order.visit_id
            and b.patient_id == p.patient
            and b.slot.doctor_id == p.doctor
            and b.slot.clinic_id == p.clinic
            and b.slot.branch_id == p.branch
            and b.status == "completed"
            for b in ctx.client.bookings
        )
        or (p.patient, p.doctor) != ("aliya", "dana")
    ):
        return None
    return order


def _reviews(ctx: Web):
    return ctx.data.setdefault("reuse", {})


def _documents(ctx: Web):
    perms = ctx.client.grants.get("aliya", {}).get("patient", {}).get(ctx.branch, ())
    return {
        doc.id: doc
        for doc in reuse.RESULTS
        if doc.published
        and doc.owner == "aliya"
        and doc.branch == ctx.branch
        and "documents" in perms
    }


def _current(ctx: Web, row: dict) -> bool:
    order = _order(ctx)
    doc = _documents(ctx).get(row["document_id"])
    return bool(
        order
        and order.protocol_version == row["order_version"]
        and order.id == row["order_id"]
        and order.participants.doctor == row["doctor_id"]
        and not row.get("superseded_by")
        and doc
        and doc.version == row["document_version"]
    )


def _plan(ctx: Web):
    require(ctx, "patient")
    order = _order(ctx)
    if not order:
        return {"lines": [], "history": []}
    rows = list(_reviews(ctx).values())
    lines = []
    accepted = set()
    possible = set()
    for line in reuse.LINES:
        last = next((r for r in reversed(rows) if r["line_id"] == line.id), None)
        current = last and _current(ctx, last)
        status = (last["status"] if current else "changed") if last else "open"
        choices = [
            {**asdict(doc), "match": reuse.compare(line, doc)}
            for doc in _documents(ctx).values()
            if not line.new_only
            and (doc.code == line.code or (not doc.code and line.id == "blood"))
        ]
        if status == "accepted":
            accepted.add(line.id)
        elif status != "repeat" and any(c["match"] == "candidate" for c in choices):
            possible.add(line.id)
        lines.append({**asdict(line), "documents": choices, "status": status, "review": last})
    total = reuse.quote(reuse.LINES, set())
    remaining = reuse.quote(reuse.LINES, accepted)
    best = reuse.quote(reuse.LINES, possible | accepted)
    return {
        "order_id": order.id,
        "order_version": order.protocol_version,
        "doctor_id": order.participants.doctor,
        "lines": lines,
        "total": total,
        "remaining": remaining,
        "potential": remaining - best if remaining is not None and best is not None else None,
        "history": sorted(
            (event for r in rows for event in r["history"]), key=lambda event: event["at"]
        ),
    }


@router.get("/patient/reuse")
@router.post("/patient/reuse/preview")
async def reuse_preview(ctx: Web) -> dict:
    return _plan(ctx)


@router.post("/patient/reuse")
async def reuse_submit(ctx: Web, body: ReuseRequest) -> ReuseReceipt:
    plan = _plan(ctx)
    if not body.consent:
        raise HTTPException(422, "consent_required")
    if not plan["lines"] or body.doctor_id != plan["doctor_id"] or body.order_id != ORDER:
        raise HTTPException(403, "access_denied")
    if body.order_version != plan["order_version"]:
        raise HTTPException(409, "order_changed")
    if len({p.line_id for p in body.pairs}) != len(body.pairs):
        raise HTTPException(422, "duplicate_line")
    # Сначала проверяем весь пакет. Ошибка второй строки не отправит первую.
    changes = []
    for pair in body.pairs:
        line = next((item for item in plan["lines"] if item["id"] == pair.line_id), None)
        if not line:
            raise HTTPException(422, "invalid_line")
        doc = next((d for d in line["documents"] if d["id"] == pair.document_id), None)
        if not doc:
            raise HTTPException(403, "access_denied")
        if doc["version"] != pair.document_version:
            raise HTTPException(409, "document_changed")
        if doc["match"] not in {"manual", "method", "candidate"}:
            raise HTTPException(422, "ineligible")
        row = line["review"]
        if line["status"] in {"submitted", "accepted", "repeat"}:
            if row["document_id"] == doc["id"]:
                continue
            raise HTTPException(409, "review_changed")
        if pair.expected_version != (row["version"] if row else 0):
            raise HTTPException(409, "review_changed")
        follow_up = line["status"] == "clarification" and row["document_id"] == doc["id"]
        if follow_up and not pair.answer:
            raise HTTPException(422, "answer_required")
        changes.append((pair, line, doc, follow_up))
    for pair, line, doc, follow_up in changes:
        row = line["review"]
        if not follow_up:
            uid = uuid4().hex
            recheck = None
            if row:
                recheck = "order" if row["order_version"] != body.order_version else "document"
                row["superseded_by"] = uid
            row = _reviews(ctx)[uid] = {
                "id": uid,
                "doctor_id": body.doctor_id,
                "order_id": ORDER,
                "order_version": body.order_version,
                "line_id": line["id"],
                "document_id": doc["id"],
                "document_version": doc["version"],
                "recheck": recheck,
                "version": 0,
                "history": [],
            }
        row.update(
            status="submitted",
            answer=pair.answer,
            version=row["version"] + 1,
            consent_at=ctx.now.isoformat(),
        )
        ctx.notify("dana", "reuse", row["id"], row["version"], "/doctor/tasks")
    refreshed = _plan(ctx)
    return ReuseReceipt(
        remaining=refreshed["remaining"],
        reviews=[
            ReviewReceipt.model_validate(line["review"])
            for line in refreshed["lines"]
            if line["review"]
        ],
    )


@router.get("/patient/reuse/{review_id}")
async def reuse_detail(ctx: Web, review_id: str) -> dict:
    require(ctx, "patient")
    row = _reviews(ctx).get(review_id)
    if not _order(ctx) or not row:
        raise HTTPException(403, "access_denied")
    return {**row, "current": _current(ctx, row)}


@router.get("/doctor/reuse")
async def reuse_queue(ctx: Web) -> list[dict]:
    require(ctx, "doctor")
    items = []
    if _order(ctx):
        for row in _reviews(ctx).values():
            if not _current(ctx, row):
                continue
            doc = _documents(ctx)[row["document_id"]]
            line = next(item for item in reuse.LINES if item.id == row["line_id"])
            items.append(
                {
                    **row,
                    "match": reuse.compare(line, doc),
                    "document": asdict(doc),
                    "method": line.method,
                    "price": line.price,
                }
            )
    return items


@router.post("/doctor/reuse/{review_id}/decision")
async def decide_reuse(ctx: Web, review_id: str, body: ReuseDecision) -> DecisionReceipt:
    require(ctx, "doctor")
    row = _reviews(ctx).get(review_id)
    if not row or not _order(ctx):
        raise HTTPException(403, "access_denied")
    if (
        not _current(ctx, row)
        or row["version"] != body.expected_version
        or row["status"] != "submitted"
    ):
        raise HTTPException(409, "review_changed")
    status = {"accept": "accepted", "clarify": "clarification", "repeat": "repeat"}[body.action]
    accepted = {
        r["line_id"]
        for r in _reviews(ctx).values()
        if _current(ctx, r) and r["status"] == "accepted"
    }
    before = reuse.quote(reuse.LINES, accepted)
    if status == "accepted":
        accepted.add(row["line_id"])
    row.update(status=status, reason=body.reason, version=row["version"] + 1)
    row["history"].append(
        {
            "status": status,
            "author": ctx.user,
            "at": ctx.now.isoformat(),
            "reason": body.reason,
            "line_id": row["line_id"],
            "document_id": row["document_id"],
            "document_version": row["document_version"],
            "order_version": row["order_version"],
            "before": before,
            "after": reuse.quote(reuse.LINES, accepted),
        }
    )
    ctx.notify("aliya", "decision", row["id"], row["version"], "/patient/plan")
    return DecisionReceipt.model_validate({**row, "remaining": row["history"][-1]["after"]})
