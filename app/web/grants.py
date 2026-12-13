"""W05. Срочные разрешения на выбранный визит и/или счёт демо-МИС."""

import hashlib
import hmac
import secrets
from datetime import datetime, time
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, HTTPException
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, SecretStr

from app.domain.planner import ALMATY, Identifier
from app.integrations.mydoc.fake import FakeMyDocClient, finance
from app.integrations.mydoc.fake.planner import ACTIVE
from app.integrations.mydoc.models import RequestContext
from app.web.core import Web, require

router = APIRouter(tags=["W05"])
# Ключ процесса живёт столько же, сколько изолированная демо-МИС.
_SECRET = secrets.token_bytes(32)


class GrantInput(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Invite(GrantInput):
    recipient: Literal["helper"]
    visit_id: Identifier | None = None
    invoice_id: Identifier | None = None
    meeting: str = Field(default="", max_length=100)
    expires_at: AwareDatetime
    password: SecretStr = Field(min_length=1, max_length=256)
    consent: Literal[True]


class Claim(GrantInput):
    code: str = Field(pattern="^[a-f0-9]{64}$", repr=False)


class GrantVersion(GrantInput):
    expected_version: int = Field(ge=1)


class HelperAction(GrantVersion):
    action: Literal["decline", "depart", "meet", "checkout", "pay", "status"]
    departure: time | None = None


def seed(client: FakeMyDocClient):
    for visit in client.bookings:
        if visit.id in {"visit-s-arai-1219-1000", "demo-control-23"}:
            owner = RequestContext("aliya", "patient", "arai", "arai-center", ("payments",))
            finance.create(client, owner, visit.id, f"bill-{visit.id}")


def _digest(value: str) -> str:
    return hmac.new(_SECRET, value.encode(), hashlib.sha256).hexdigest()


def _operation(ctx: Web, command: str, body: GrantInput) -> dict:
    # Никогда не возвращаем сохранённый ответ с адресом/счётом после отзыва.
    # Даже на повторе сверяем актуальное право и отдаём только квитанцию.
    key = _digest(f"{ctx.user}/{ctx.role}/{ctx.key}")
    fingerprint = _digest(command + body.model_dump_json())
    op = ctx.data.setdefault("grant_ops", {}).setdefault(key, {"fingerprint": fingerprint})
    if op["fingerprint"] != fingerprint:
        raise HTTPException(409, "key_conflict")
    return op


def _events(ctx: Web, grant: dict, action: str):
    grant["version"] += 1
    grant["updated_at"] = ctx.now.isoformat()
    grant["history"].append(
        {
            "action": action,
            "at": ctx.now.isoformat(),
            "actor": "system" if action == "expired" else ctx.user,
            "departure": grant.get("departure") if action == "depart" else None,
        }
    )
    if ctx.role == "helper" and action != "expired":
        ctx.notify(grant["owner"], "helper", grant["id"], grant["version"], "/patient/helpers")


def _grants(ctx: Web) -> dict:
    rows = ctx.data.setdefault("grants", {})
    for item in rows.values():
        if (
            item["status"] in {"invited", "active"}
            and datetime.fromisoformat(item["expires_at"]) <= ctx.now
        ):
            item["status"] = "expired"
            _events(ctx, item, "expired")
    return rows


def _resources(ctx: Web, owner: str):
    rights = ctx.client.grants.get(owner, {}).get("patient", {})
    visits = {}
    for b in ctx.client.bookings:
        slot = b.slot
        if (
            b.patient_id != owner
            or slot.clinic_id != ctx.clinic
            or b.status not in ACTIVE
            or slot.start <= ctx.now
            or "visits" not in rights.get(slot.branch_id, ())
        ):
            continue
        branch = next(
            br
            for cl in ctx.client.clinics
            if cl.id == ctx.clinic
            for br in cl.branches
            if br.id == slot.branch_id
        )
        visits[b.id] = {"time": slot.start.isoformat(), "address": branch.address}
    bills = {}
    for row in ctx.client.payments.values():
        if (
            row["visit_id"] in visits
            and row["clinic_id"] == ctx.clinic
            and "payments" in rights.get(row["branch_id"], ())
        ):
            bills[row["id"]] = {
                "payee": "Арай",
                "amount": row["amount"],
                "currency": "KZT",
                "due": visits[row["visit_id"]]["time"],
                "status": row["status"],
            }
    return visits, bills


def _adult(ctx: Web):
    card = next((c for c in ctx.client.identity.cards.values() if c.user_id == ctx.user), None)
    today = ctx.now.date()
    if not card or not card.birth_date:
        return False
    born = card.birth_date
    return today.year - born.year - ((today.month, today.day) < (born.month, born.day)) >= 18


@router.get("/patient/grants")
async def permissions(ctx: Web) -> dict:
    require(ctx, "patient")
    visits, bills = _resources(ctx, ctx.user)
    return {
        "visits": visits,
        "bills": bills,
        "adult": _adult(ctx),
        "now": ctx.now.isoformat(),
        "grants": [
            {k: v for k, v in row.items() if k not in {"code_hash", "quote_hash"}}
            for row in _grants(ctx).values()
            if row["owner"] == ctx.user
        ],
    }


@router.post("/patient/grants")
async def invite(ctx: Web, body: Invite) -> dict:
    require(ctx, "patient")
    await ctx.verify(body.password.get_secret_value())
    if not _adult(ctx):
        raise HTTPException(403, "identity")
    op = _operation(ctx, "invite", body)
    rows = _grants(ctx)
    if "id" in op:
        previous = rows[op["id"]]
        if previous["status"] != "invited":
            raise HTTPException(409, "changed")
        return {"id": op["id"], "code": _digest(op["id"])}
    if body.expires_at <= ctx.now or not (body.visit_id or body.invoice_id):
        raise HTTPException(422, "grant_limits")
    visits, bills = _resources(ctx, ctx.user)
    if body.visit_id and body.visit_id not in visits:
        raise HTTPException(403, "access_denied")
    if body.invoice_id and bills.get(body.invoice_id, {}).get("status") != "pending":
        raise HTTPException(403, "access_denied")
    gid = uuid4().hex
    code = _digest(gid)
    rows[gid] = {
        "id": gid,
        "owner": ctx.user,
        "recipient": body.recipient,
        "code_hash": _digest(code),
        "status": "invited",
        "visit_id": body.visit_id,
        "invoice_id": body.invoice_id,
        "meeting": body.meeting if body.visit_id else "",
        "version": 0,
        "history": [],
        "expires_at": body.expires_at.astimezone(ALMATY).isoformat(),
        "created_at": ctx.now.isoformat(),
    }
    _events(ctx, rows[gid], "invited")
    op["id"] = gid
    return {"id": gid, "code": code}


@router.post("/patient/grants/{id}/revoke")
async def revoke(ctx: Web, id: str, body: GrantVersion) -> dict:
    require(ctx, "patient")
    grant = _grants(ctx).get(id)
    if not grant or grant["owner"] != ctx.user:
        raise HTTPException(403, "access_denied")
    op = _operation(ctx, "revoke/" + id, body)
    if "result" not in op:
        if (
            grant["status"] not in {"active", "invited"}
            or body.expected_version != grant["version"]
        ):
            raise HTTPException(409, "changed")
        grant["status"] = "revoked"
        _events(ctx, grant, "revoked")
        op["result"] = {"status": "revoked"}
    return op["result"]


@router.post("/helper/grants/claim")
async def claim(ctx: Web, body: Claim) -> dict:
    require(ctx, "helper")
    digest = _digest(body.code)
    grant = next(
        (g for g in _grants(ctx).values() if hmac.compare_digest(g["code_hash"], digest)), None
    )
    if not grant or grant["recipient"] != ctx.user:
        raise HTTPException(403, "access_denied")
    op = _operation(ctx, "claim", body)
    if grant["status"] == "invited":
        view = _projection(ctx, grant)
        if (grant["visit_id"] and "ride" not in view) or (
            grant["invoice_id"] and "invoice" not in view
        ):
            raise HTTPException(403, "access_denied")
        grant["status"] = "active"
        _events(ctx, grant, "active")
        op["result"] = {"id": grant["id"], "status": "active"}
    if grant["status"] != "active" or "result" not in op:
        raise HTTPException(403, "access_denied")
    return op["result"]


def _projection(ctx: Web, grant: dict) -> dict:
    visits, bills = _resources(ctx, grant["owner"])
    owner = next(
        (
            c.full_name.split()[0]
            for c in ctx.client.identity.cards.values()
            if c.user_id == grant["owner"]
        ),
        "",
    )
    result = {
        "id": grant["id"],
        "owner": owner,
        "version": grant["version"],
        "expires_at": grant["expires_at"],
    }
    if grant["visit_id"] in visits:
        result["ride"] = visits[grant["visit_id"]] | {
            "meeting": grant["meeting"],
            "departure": grant.get("departure"),
            "meet": grant.get("meet", False),
        }
    if grant["invoice_id"] in bills:
        result["invoice"] = bills[grant["invoice_id"]]
    return result


@router.get("/helper/grants")
async def helper(ctx: Web) -> dict:
    require(ctx, "helper")
    return {
        "grants": [
            _projection(ctx, row)
            for row in _grants(ctx).values()
            if row["recipient"] == ctx.user and row["status"] == "active"
        ]
    }


@router.post("/helper/grants/{id}/actions")
async def assist(ctx: Web, id: str, body: HelperAction) -> dict:
    require(ctx, "helper")
    grant = _grants(ctx).get(id)
    if not grant or grant["recipient"] != ctx.user:
        raise HTTPException(403, "access_denied")
    op = _operation(ctx, "assist/" + id, body)
    if grant["status"] != "active":
        if grant["status"] == "declined" and body.action == "decline" and "result" in op:
            return op["result"]
        raise HTTPException(403, "access_denied")
    action = body.action
    view = _projection(ctx, grant)
    if (action in {"depart", "meet"} and "ride" not in view) or (
        action in {"checkout", "pay", "status"} and "invoice" not in view
    ):
        raise HTTPException(403, "access_denied")
    if "result" in op:
        return op["result"]
    if body.expected_version != grant["version"]:
        raise HTTPException(409, "changed")
    if action == "decline":
        grant["status"] = "declined"
    elif action == "depart":
        departure = body.departure
        if not departure or departure.tzinfo or departure.second or departure.microsecond:
            raise HTTPException(422, "departure")
        visit = datetime.fromisoformat(view["ride"]["time"])
        if not ctx.now < datetime.combine(visit.date(), departure, ALMATY) < visit:
            raise HTTPException(422, "departure")
        grant["departure"] = departure.strftime("%H:%M")
    elif action == "meet":
        grant["meet"] = True
    elif action in {"checkout", "pay"}:
        invoice = view["invoice"]
        if invoice["status"] != "pending":
            raise HTTPException(409, "changed")
        if action == "checkout":
            grant["quote_hash"] = _digest(str(invoice))
        else:
            if grant.get("quote_hash") != _digest(str(invoice)):
                raise HTTPException(409, "changed")
            # Демо-провайдер. Нет внешнего списания и ссылки с реквизитами.
            ctx.client.payments[grant["invoice_id"]].update(status="paid", checkout_url=None)
    _events(ctx, grant, action)
    op["result"] = {"action": action, "version": grant["version"]}
    return op["result"]
