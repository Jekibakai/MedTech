"""W01 и W04. Изолированный стенд «Арай» использует существующие операции МИС."""

import json
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from app.integrations.mydoc.client import UnavailableError
from app.integrations.mydoc.fake import FakeMyDocClient
from app.integrations.mydoc.fake.store import ALMATY
from app.integrations.mydoc.models import Booking, RequestContext, Slot
from app.services.patient import PatientService
from app.web.core import Web, require
from app.web.lab import Rule, allocate, conflicts, end, forecast, overlaps

router = APIRouter(tags=["W01 · W04"])
DAY = date(2026, 12, 22)
CONTROL = "demo-control-23"
ACTIVE = {"created", "confirmed"}


def seed(client: FakeMyDocClient):
    """Пять визитов и три окна замены в расписании демо-МИС."""
    for day, patients in [(24, ["aliya", "nurlan", "dina", "arman", "madina"]), (25, [None] * 3)]:
        for i, patient in enumerate(patients):
            slot = Slot(
                f"s-change-{day}-{i}",
                "arai",
                "arai-center",
                "dana",
                "arai-therapist",
                datetime(2026, 12, day, 9, tzinfo=ALMATY) + timedelta(minutes=30 * i),
                30,
                Decimal(12000),
            )
            client.slots.append(slot)
            if patient:
                client.bookings.append(
                    Booking("visit-" + slot.id, slot, patient, "confirmed", slot.id)
                )
                client.taken.add(slot.id)


def initial():
    requests = {}
    for i, (user, start, finish) in enumerate(
        [("nurlan", 9, 14), ("dina", 14, 16), ("aliya", 9, 16)], 1
    ):
        req = RequestData(
            start=time(start),
            finish=time(finish),
            visit_id=CONTROL if i == 3 else None,
            consent=True,
        )
        requests[str(i)] = req.model_dump(mode="json") | dict(
            id=str(i), user=user, status="open", version=1, created=f"2026-12-15T1{i}:00:00+05:00"
        )
    return dict(
        requests=requests,
        offers={},
        matches={},
        absences={},
        moves={},
        rules={"arai-lab": Rule().model_dump(mode="json")},
    )


def state(ctx):
    if "booking" not in ctx.data:
        ctx.data["booking"] = initial()
    return ctx.data["booking"]


def active(ctx):
    return [v for v in ctx.client.bookings if v.status in ACTIVE and v.slot.clinic_id == ctx.clinic]


def deadline(ctx, user, visit_id):
    if not visit_id:
        return None
    for v in active(ctx):
        if (
            v.id == visit_id
            and v.patient_id == user
            and v.slot.branch_id == ctx.branch
            and v.slot.service_id == "arai-therapist"
            and v.slot.start > ctx.now
            and not blocked(ctx, v.slot)
        ):
            return v.slot.start
    return None


def rule_for(ctx, day):
    for record in state(ctx)["rules"].values():
        rule = Rule(**record)
        if rule.valid_from <= day <= rule.valid_to:
            return rule
    return Rule(duration=None, expected_version=0)


def slot_by_id(ctx, slot_id):
    return next(
        (s for s in ctx.client.slots if s.id == slot_id and s.clinic_id == ctx.clinic), None
    )


def blocked(ctx, s):
    return any(
        a["doctor"] == s.doctor_id
        and datetime.fromisoformat(a["start"]) < end(s)
        and datetime.fromisoformat(a["finish"]) > s.start
        for a in state(ctx)["absences"].values()
    )


def expire(ctx):
    for offer in state(ctx)["offers"].values():
        if offer["status"] == "sent" and datetime.fromisoformat(offer["expires"]) <= ctx.now:
            release(ctx, offer, "expired")
    for req in state(ctx)["requests"].values():
        if req["status"] == "open" and datetime.fromisoformat(req["expires"]) <= ctx.now:
            bump(req, "expired")


def free(ctx, s, user, ignore=None, replace_id=None):
    if s.start <= ctx.now or s.id in ctx.client.taken or blocked(ctx, s):
        return False
    if any(
        v.id != replace_id
        and (conflicts(s, v.slot) or (v.patient_id == user and overlaps(s, v.slot)))
        for v in active(ctx)
    ):
        return False
    for offer in state(ctx)["offers"].values():
        if offer["id"] == ignore or offer["status"] not in ("sent", "pending"):
            continue
        if (
            offer["status"] == "pending"
            and offer["user"] == user
            and offer["service"] == s.service_id
        ):
            return False
        other = slot_by_id(ctx, offer["slot_id"])
        if other and conflicts(s, other):
            return False
    return True


def allowed(ctx, slot: Slot) -> bool:
    """W07: прежние визиты фиксируются планировщиком, здесь проверяем новые."""
    expire(ctx)
    if not free(ctx, slot, ctx.user):
        return False
    if slot.service_id == "arai-lab" and ctx.user == "aliya":
        rule = rule_for(ctx, slot.start.date())
        return forecast(rule, slot, deadline(ctx, ctx.user, CONTROL))["state"] == "fits"
    return True


def compatible(ctx, s, user, ignore=None, replace_id=None):
    from app.web.travel import fits_ride

    return free(ctx, s, user, ignore, replace_id) and fits_ride(ctx, user, s, replace_id)


def summary(slot):
    return dict(
        slot_id=slot.id,
        start=slot.start.isoformat(),
        duration=slot.duration_minutes,
        price=int(slot.price) if slot.price is not None else None,
        doctor=slot.doctor_id,
        branch=slot.branch_id,
        service=slot.service_id,
    )


def bump(obj, status):
    obj.update(status=status, version=obj["version"] + 1)


def check(obj, version):
    if not obj:
        raise HTTPException(404, "not_found")
    if obj["version"] != version:
        raise HTTPException(409, "changed")


def restricted(ctx, obj):
    if not obj or obj["user"] != ctx.user:
        raise HTTPException(403, "denied")


@router.get("/clinic/lab-rules")
async def rules(ctx: Web):
    require(ctx, "manager")
    return state(ctx)["rules"]


@router.put("/clinic/lab-rules/{id}")
async def set_rule(ctx: Web, id: str, data: Rule):
    require(ctx, "manager")
    rules = state(ctx)["rules"]
    previous = rules.get(id)
    if data.expected_version != (previous["expected_version"] if previous else 0):
        raise HTTPException(409, "changed")
    for other_id, row in rules.items():
        other = Rule(**row)
        if (
            id != other_id
            and other.valid_from <= data.valid_to
            and data.valid_from <= other.valid_to
        ):
            raise HTTPException(409, "overlap")
    data.expected_version += 1
    rules[id] = data.model_dump(mode="json")
    for v in active(ctx):
        if v.slot.service_id != "arai-lab" or v.slot.branch_id != ctx.branch:
            continue
        if (
            previous
            and Rule(**previous).valid_from <= v.slot.start.date() <= Rule(**previous).valid_to
        ):
            ctx.notify(v.patient_id, "delay", v.id, data.expected_version, "/patient/visits")
    return rules[id]


class LabQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")
    day: date = DAY
    visit_id: str | None = CONTROL
    branch_id: Literal["arai-center"] = "arai-center"
    service_id: Literal["arai-lab"] = "arai-lab"


def lab_result(ctx, q):
    expire(ctx)
    due = deadline(ctx, ctx.user, q.visit_id)
    if q.visit_id and due is None:
        raise HTTPException(403, "denied")
    rule = rule_for(ctx, q.day)
    options = [
        forecast(rule, s, due)
        for s in ctx.client.slots
        if s.service_id == q.service_id
        and s.branch_id == ctx.branch
        and s.start.date() == q.day
        and compatible(ctx, s, ctx.user)
    ]
    return dict(
        rule_version=rule.expected_version,
        mode="demo",
        deadline=due,
        options=options,
        rule=rule.model_dump(mode="json"),
    )


@router.post("/patient/lab-options")
async def lab_options(ctx: Web, data: LabQuery):
    require(ctx, "patient")
    return lab_result(ctx, data)


class ConfirmLab(LabQuery):
    slot_id: str
    expected_version: int
    price: int
    start: AwareDatetime
    acknowledge_late: bool = False
    expected_deadline: AwareDatetime | None = None


def service(ctx):
    features = ctx.client.grants.get(ctx.user, {}).get("patient", {}).get(ctx.branch, ())
    return PatientService(
        ctx.client, RequestContext(ctx.user, "patient", ctx.clinic, ctx.branch, features)
    )


@router.post("/patient/lab-options/confirm")
async def confirm_lab(ctx: Web, data: ConfirmLab):
    require(ctx, "patient")
    result = lab_result(ctx, data)
    option = next((s for s in result["options"] if s["slot_id"] == data.slot_id), None)
    if (
        not option
        or result["rule_version"] != data.expected_version
        or (data.expected_deadline is not None and data.expected_deadline != result["deadline"])
        or option["price"] != data.price
        or data.start != datetime.fromisoformat(option["start"])
        or not (
            option["state"] == "fits"
            or (
                option["state"] == "late" and data.acknowledge_late and result["rule"]["allow_late"]
            )
        )
    ):
        raise HTTPException(409, "changed")
    try:
        visit = await service(ctx).confirm(data.slot_id, ctx.key)
    except UnavailableError:
        slot = slot_by_id(ctx, data.slot_id)
        offer = summary(slot) | dict(
            id=uuid4().hex,
            user=ctx.user,
            request=None,
            move=None,
            original=None,
            prepaid=None,
            status="draft",
            version=1,
            expires=slot.start.isoformat(),
        )
        state(ctx)["offers"][offer["id"]] = offer
        return pending(ctx, offer, None)
    if isinstance(visit, list):
        raise HTTPException(409, "changed")
    state(ctx).setdefault("links", {})[visit.id] = data.visit_id
    close_requests(ctx, visit.id)
    return {"status": "confirmed", "visit_id": visit.id}


class RequestData(BaseModel):
    model_config = ConfigDict(extra="forbid")
    consent: bool
    day: date = DAY
    start: time = time(9)
    finish: time = time(16)
    preferred: time | None = None
    branch_id: Literal["arai-center"] = "arai-center"
    doctor_id: Literal["lab-arai"] | None = None
    max_price: int | None = Field(None, ge=0)
    expires: AwareDatetime = datetime(2026, 12, 22, 8, tzinfo=ALMATY)
    visit_id: str | None = None

    @model_validator(mode="after")
    def validate_times(self):
        if self.start.tzinfo or self.finish.tzinfo or self.finish < self.start or not self.consent:
            raise ValueError("interval or consent")
        return self


class EditRequest(BaseModel):
    expected_version: int
    data: RequestData | None = None
    withdraw: bool = False


def validate_request(ctx, data):
    if not data or data.expires <= ctx.now:
        raise HTTPException(422, "expires")
    if data.visit_id and not deadline(ctx, ctx.user, data.visit_id):
        raise HTTPException(403, "denied")


@router.post("/patient/requests")
async def create_request(ctx: Web, data: RequestData):
    require(ctx, "patient")
    expire(ctx)
    validate_request(ctx, data)
    requests = state(ctx)["requests"]
    if any(
        r["user"] == ctx.user
        and r.get("service_id", "arai-lab") == "arai-lab"
        and r["status"] in ("open", "offered", "pending")
        for r in requests.values()
    ):
        raise HTTPException(409, "changed")
    key = str(len(requests) + 1)
    requests[key] = data.model_dump(mode="json") | dict(
        id=key, user=ctx.user, version=1, created=ctx.now.isoformat(), status="open"
    )
    return requests[key]


@router.patch("/patient/requests/{id}")
async def edit_request(ctx: Web, id: str, data: EditRequest):
    require(ctx, "patient")
    expire(ctx)
    req = state(ctx)["requests"].get(id)
    restricted(ctx, req)
    check(req, data.expected_version)
    if req.get("service_id", "arai-lab") != "arai-lab" or req["status"] not in ("open", "offered"):
        raise HTTPException(409, "changed")
    if not data.withdraw:
        validate_request(ctx, data.data)
        req.update(data.data.model_dump(mode="json"))
    for offer in state(ctx)["offers"].values():
        if offer["request"] == id and offer["status"] == "sent":
            bump(offer, "declined")
    bump(req, "withdrawn" if data.withdraw else "open")
    return req


def eligible(ctx, r, ignore=None):
    if not r["consent"] or datetime.fromisoformat(r["expires"]) <= ctx.now:
        return []
    day = date.fromisoformat(r["day"])
    rule = rule_for(ctx, day)
    due = deadline(ctx, r["user"], r["visit_id"])
    slots = [
        s
        for s in ctx.client.slots
        if s.service_id == r.get("service_id", "arai-lab")
        and s.branch_id == ctx.branch
        and s.start.date() == day
        and r["start"] <= s.start.time().isoformat() <= r["finish"]
        and (not r["doctor_id"] or s.doctor_id == r["doctor_id"])
        and s.price is not None
        and (r["max_price"] is None or s.price <= r["max_price"])
        and (s.service_id != "arai-lab" or rule.preparation_known)
        and (not r["visit_id"] or forecast(rule, s, due)["state"] == "fits")
        and compatible(ctx, s, r["user"], ignore)
    ]
    return sorted(
        slots, key=lambda s: (s.start.time().isoformat() != r["preferred"], s.start, s.id)
    )


@router.get("/clinic/requests")
async def queue(ctx: Web):
    require(ctx, "registrar")
    expire(ctx)
    rows = []
    for r in state(ctx)["requests"].values():
        rows.append(
            dict(
                id=r["id"],
                state=r["status"],
                service=r.get("service_id", "arai-lab"),
                version=r["version"],
                day=r["day"],
                start=r["start"],
                finish=r["finish"],
                created=r["created"],
                waiting=int((ctx.now - datetime.fromisoformat(r["created"])).total_seconds() // 60),
                options=[summary(s) for s in eligible(ctx, r)] if r["status"] == "open" else [],
            )
        )
    return rows


class MatchFilter(BaseModel):
    ids: list[str] | None = None


def compute(ctx, ids):
    requests = state(ctx)["requests"]
    candidates = {
        r["id"]: eligible(ctx, r)
        for r in sorted(requests.values(), key=lambda r: (r["created"], r["id"]))
        if r["status"] == "open" and (ids is None or r["id"] in ids)
    }

    def pairs(greedy):
        return {
            key: summary(slot)
            | dict(
                request_version=requests[key]["version"],
                rule_version=rule_for(ctx, slot.start.date()).expected_version,
            )
            for key, slot in allocate(candidates, greedy).items()
        }

    best = pairs(False)
    return {
        "queue": pairs(True),
        "best": best,
        "unresolved": [k for k in candidates if k not in best],
    }


@router.post("/clinic/matches/preview")
async def preview(ctx: Web, data: MatchFilter):
    require(ctx, "registrar")
    expire(ctx)
    matches = state(ctx)["matches"]
    key = uuid4().hex
    matches[key] = compute(ctx, data.ids) | dict(id=key, ids=data.ids, status="draft", version=1)
    return matches[key]


class Send(BaseModel):
    expected_version: int
    strategy: Literal["queue", "best"] = "best"
    selected: list[str] | None = None


def issue(ctx, user, slot, req=None, move=None):
    key = uuid4().hex
    expires = min(ctx.now + timedelta(hours=24), slot.start)
    if req:
        expires = min(expires, datetime.fromisoformat(req["expires"]))
    offer = summary(slot) | dict(
        id=key,
        user=user,
        status="sent",
        version=2,
        expires=expires.isoformat(),
        request=req["id"] if req else None,
        move=move["id"] if move else None,
        original=move["original"] if move else None,
        prepaid=move["prepaid"] if move else None,
        rule_version=rule_for(ctx, slot.start.date()).expected_version if req else None,
    )
    state(ctx)["offers"][key] = offer
    bump(req or move, "offered")
    ctx.notify(user, "offer", key, 2, "/patient/visits")
    return offer


@router.post("/clinic/matches/{id}/send")
async def send(ctx: Web, id: str, data: Send):
    require(ctx, "registrar")
    expire(ctx)
    match = state(ctx)["matches"].get(id)
    check(match, data.expected_version)
    pairs = match[data.strategy]
    selected = data.selected if data.selected is not None else list(pairs)
    if (
        match["status"] != "draft"
        or not selected
        or len(set(selected)) != len(selected)
        or not set(selected) <= set(pairs)
        or pairs != compute(ctx, match["ids"])[data.strategy]
    ):
        raise HTTPException(409, "changed")
    for key in selected:
        req = state(ctx)["requests"][key]
        issue(ctx, req["user"], slot_by_id(ctx, pairs[key]["slot_id"]), req=req)
    bump(match, "sent")
    return {"sent": len(selected)}


@router.get("/patient/offers")
async def offers(ctx: Web):
    require(ctx, "patient")
    expire(ctx)
    st = state(ctx)
    visits = []
    for v in sorted(active(ctx), key=lambda v: v.slot.start):
        if v.patient_id == ctx.user and v.slot.branch_id == ctx.branch and v.slot.start > ctx.now:
            item = summary(v.slot) | dict(id=v.id, blocked=blocked(ctx, v.slot))
            if v.slot.service_id == "arai-lab":
                linked = st.get("links", {}).get(v.id, CONTROL)
                item["forecast"] = forecast(
                    rule_for(ctx, v.slot.start.date()), v.slot, deadline(ctx, ctx.user, linked)
                )
            visits.append(item)
    lab = lab_result(ctx, LabQuery(visit_id=CONTROL if deadline(ctx, ctx.user, CONTROL) else None))
    return dict(
        lab=lab,
        contact=any(
            c["user"] == ctx.user and c["status"] == "open" for c in st.get("contacts", {}).values()
        ),
        offers=[
            o
            for o in st["offers"].values()
            if o["user"] == ctx.user and o["status"] in ("sent", "pending")
        ],
        visits=visits,
        request=next(
            (
                r
                for r in st["requests"].values()
                if r["user"] == ctx.user
                and r.get("service_id", "arai-lab") == "arai-lab"
                and r["status"] in ("open", "offered", "pending")
            ),
            None,
        ),
    )


def close_requests(ctx, visit_id):
    from app.web.demand import booked

    service_id = next(
        v.slot.service_id for v in active(ctx) if v.id == visit_id and v.patient_id == ctx.user
    )
    booked(ctx, service_id, visit_id)
    for req in state(ctx)["requests"].values():
        if (
            req["user"] == ctx.user
            and req.get("service_id", "arai-lab") == service_id
            and req["status"] in ("open", "offered", "pending")
        ):
            if service_id == "arai-lab":
                state(ctx).setdefault("links", {}).setdefault(visit_id, req["visit_id"])
            bump(req, "confirmed")
            req["visit_id_result"] = visit_id
            for offer in state(ctx)["offers"].values():
                if offer["request"] == req["id"] and offer["status"] == "sent":
                    bump(offer, "changed")


def release(ctx, offer, status):
    bump(offer, status)
    if offer["move"]:
        bump(state(ctx)["moves"][offer["move"]], "manual")
    else:
        bump(state(ctx)["requests"][offer["request"]], "open")
    ctx.notify(
        "registrar",
        status,
        offer["id"],
        offer["version"],
        "/clinic/changes" if offer["move"] else "/clinic/queue",
    )


class Respond(BaseModel):
    action: Literal["accept", "decline", "contact"]
    expected_version: int


@router.post("/patient/offers/{id}/respond")
async def respond(ctx: Web, id: str, data: Respond):
    require(ctx, "patient")
    expire(ctx)
    st = state(ctx)
    offer = st["offers"].get(id)
    restricted(ctx, offer)
    check(offer, data.expected_version)
    if offer["status"] != "sent":
        raise HTTPException(409, "changed")
    if data.action != "accept":
        release(ctx, offer, "declined")
        return {"status": "declined"}
    s = slot_by_id(ctx, offer["slot_id"])
    move = st["moves"].get(offer["move"])
    req = st["requests"].get(offer["request"])
    valid = s and all(offer[k] == v for k, v in summary(s).items())
    if move:
        valid = valid and s in replacements(ctx, move, id)
    else:
        valid = (
            valid
            and (
                s.service_id != "arai-lab"
                or offer["rule_version"] == rule_for(ctx, s.start.date()).expected_version
            )
            and s in eligible(ctx, req, id)
        )

    def changed():
        release(ctx, offer, "changed")
        return JSONResponse(
            status_code=409,
            content={"detail": "changed", "previous": offer, "current": summary(s) if s else None},
        )

    if not valid:
        return changed()
    client = service(ctx)
    try:
        if move:
            visit = await client.reschedule(move["visit_id"], s.id, ctx.key)
        else:
            visit = await client.confirm(s.id, ctx.key)
    except UnavailableError:
        return pending(ctx, offer, move or req)
    if isinstance(visit, list):
        return changed()
    return confirmed(ctx, offer, move, visit)


def pending(ctx, offer, target):
    bump(offer, "pending")
    if target:
        bump(target, "pending")
    offer["operation_id"] = ctx.key
    return JSONResponse({"status": "pending", "operation_id": ctx.key}, status_code=202)


async def reconcile(ctx, key):
    """Проверка результата штатной операции без повторной записи в МИС."""
    require(ctx, "patient")
    st = state(ctx)
    offer = next(
        (
            o
            for o in st["offers"].values()
            if o["user"] == ctx.user and o["status"] == "pending" and o["operation_id"] == key
        ),
        None,
    )
    if not offer:
        return
    move = st["moves"].get(offer["move"])
    try:
        if move:
            visit = await ctx.client.find_visit_operation(
                service(ctx).ctx, move["visit_id"], offer["slot_id"], key
            )
        else:
            visit = await ctx.client.find_booking(patient_id=ctx.user, idempotency_key=key)
    except UnavailableError:
        return
    if (
        not visit
        or visit.status not in ACTIVE
        or visit.patient_id != ctx.user
        or visit.slot.id != offer["slot_id"]
    ):
        if move or offer["request"]:
            release(ctx, offer, "changed")
        else:
            bump(offer, "changed")
        status, result = 409, {"detail": "changed", "status": "changed"}
    else:
        status, result = 200, confirmed(ctx, offer, move, visit)
    ctx.workspace.db.execute(
        "UPDATE operation SET result=?,status=? WHERE actor=? AND role=? AND clinic=? "
        "AND branch=? AND key=? AND status=202",
        (json.dumps(result).encode(), status, ctx.user, ctx.role, ctx.clinic, ctx.branch, key),
    )


def confirmed(ctx, offer, move, visit):
    bump(offer, "confirmed")
    offer["visit_id"] = visit.id
    if move:
        bump(move, "moved")
        move.update(target=summary(visit.slot), result_visit=visit.id)
        ctx.client.taken.add(move["original"]["slot_id"])
    else:
        close_requests(ctx, visit.id)
    ctx.notify(
        "registrar",
        "moved" if move else "confirmed",
        offer["id"],
        offer["version"],
        "/clinic/changes" if move else "/clinic/queue",
    )
    return {"status": "confirmed", "visit_id": visit.id}


class Absence(BaseModel):
    doctor: Literal["dana"] = "dana"
    start: AwareDatetime
    finish: AwareDatetime

    @model_validator(mode="after")
    def validate_times(self):
        if self.start >= self.finish:
            raise ValueError("interval")
        return self


def replacements(ctx, move, ignore=None):
    visit = next(
        (
            v
            for v in active(ctx)
            if v.id == move["visit_id"]
            and v.patient_id == move["user"]
            and summary(v.slot) == move["original"]
        ),
        None,
    )
    if not visit or visit.slot.start <= ctx.now + timedelta(hours=4):
        return []
    # Демо-матрица замен разрешает только того же врача, до двух дней после визита.
    return sorted(
        [
            s
            for s in ctx.client.slots
            if s.doctor_id == visit.slot.doctor_id
            and s.branch_id == ctx.branch
            and s.service_id == visit.slot.service_id
            and s.price is not None
            and visit.slot.start < s.start <= visit.slot.start + timedelta(days=2)
            and compatible(ctx, s, visit.patient_id, ignore, visit.id)
        ],
        key=lambda s: s.start,
    )


def affected(ctx, data):
    def hit(s):
        return (
            s
            and s.doctor_id == data.doctor
            and s.branch_id == ctx.branch
            and s.start < data.finish
            and end(s) > data.start
        )

    visits = {}
    for visit in active(ctx):
        if not hit(visit.slot):
            continue
        paid = sum(
            int(Decimal(p["prepaid"]))
            for p in ctx.client.payments.values()
            if p["visit_id"] == visit.id and p["status"] == "paid"
        )
        item = dict(
            visit_id=visit.id, user=visit.patient_id, original=summary(visit.slot), prepaid=paid
        )
        item["options"] = [summary(s) for s in replacements(ctx, item) if not hit(s)]
        visits[visit.id] = item
    offers = [
        o["id"]
        for o in state(ctx)["offers"].values()
        if o["status"] == "sent" and hit(slot_by_id(ctx, o["slot_id"]))
    ]
    return {"visits": visits, "offers": offers}


def public_move(m):
    return {key: value for key, value in m.items() if key != "user"}


@router.post("/clinic/absences/preview")
async def preview_absence(ctx: Web, data: Absence):
    require(ctx, "registrar")
    expire(ctx)
    preview = affected(ctx, data)
    key = uuid4().hex
    state(ctx)["absence_preview"] = {
        "id": key,
        "window": data.model_dump(mode="json"),
        "data": preview,
    }
    return {
        "id": key,
        "visits": [public_move(m) for m in preview["visits"].values()],
        "offers": preview["offers"],
    }


class AbsenceConfirm(BaseModel):
    id: str


def cases(ctx):
    return [public_move(m) for m in state(ctx)["moves"].values()]


@router.post("/clinic/absences")
async def confirm_absence(ctx: Web, data: AbsenceConfirm):
    require(ctx, "registrar")
    expire(ctx)
    st = state(ctx)
    preview = st.get("absence_preview")
    if (
        not preview
        or data.id != preview["id"]
        or preview["data"] != affected(ctx, Absence(**preview["window"]))
    ):
        raise HTTPException(409, "changed")
    rows = preview["data"]
    if not rows["visits"] and not rows["offers"]:
        raise HTTPException(422, "empty")
    if any(
        m["visit_id"] in rows["visits"] and m["status"] not in ("resolved", "moved")
        for m in st["moves"].values()
    ):
        raise HTTPException(409, "changed")
    st.pop("absence_preview")
    st["absences"][data.id] = preview["window"]
    ctx.client.taken.update(s.id for s in ctx.client.slots if blocked(ctx, s))
    for key in rows["offers"]:
        release(ctx, st["offers"][key], "changed")
    for row in rows["visits"].values():
        key = uuid4().hex
        move = {
            **row,
            "id": key,
            "absence": data.id,
            "version": 1,
            "status": "open",
            "owner": ctx.user,
            "due": (ctx.now + timedelta(hours=24)).isoformat(),
            "contact": None,
        }
        st["moves"][key] = move
    assign(ctx, [m for m in st["moves"].values() if m["absence"] == data.id])
    return {"id": data.id, "moves": cases(ctx)}


def assign(ctx, moves):
    taken = {
        m["target"]["slot_id"]
        for m in state(ctx)["moves"].values()
        if m["status"] == "open" and m not in moves and m.get("target")
    }
    options = {m["id"]: [s for s in replacements(ctx, m) if s.id not in taken] for m in moves}
    pairs = allocate(options)
    for m in moves:
        slot = pairs.get(m["id"])
        m.update(
            target=summary(slot) if slot else None, options=[summary(s) for s in options[m["id"]]]
        )
        bump(m, "open" if slot else "manual")
        if not slot:
            ctx.notify("registrar", "manual", m["id"], m["version"], "/clinic/changes")


@router.get("/clinic/absences")
async def absences(ctx: Web):
    require(ctx, "registrar")
    expire(ctx)
    return cases(ctx)


@router.get("/clinic/absences/{id}")
async def absence_detail(ctx: Web, id: str):
    require(ctx, "registrar")
    expire(ctx)
    if id not in state(ctx)["absences"]:
        raise HTTPException(404, "not_found")
    return [m for m in cases(ctx) if m["absence"] == id]


class MoveAction(BaseModel):
    action: Literal["match", "send", "contact", "resolve"]
    expected_version: int
    reason: str = Field("", max_length=250)


@router.post("/clinic/moves/{id}/actions")
async def move_action(ctx: Web, id: str, data: MoveAction):
    require(ctx, "registrar")
    expire(ctx)
    m = state(ctx)["moves"].get(id)
    check(m, data.expected_version)
    if m["status"] not in ("open", "manual"):
        raise HTTPException(409, "changed")
    if data.action == "send":
        slot = next((s for s in replacements(ctx, m) if summary(s) == m["target"]), None)
        if m["status"] != "open" or slot is None:
            raise HTTPException(409, "changed")
        issue(ctx, m["user"], slot, move=m)
    elif data.action == "match":
        assign(ctx, [m])
    else:
        if not data.reason.strip():
            raise HTTPException(422, "reason")
        m["contact"] = {"time": ctx.now.isoformat(), "by": ctx.user, "reason": data.reason}
        bump(m, "resolved" if data.action == "resolve" else "manual")
    return public_move(m)


class ContactRequest(BaseModel):
    consent: Literal[True]


@router.post("/patient/lab-contact")
async def call_back(ctx: Web, data: ContactRequest):
    """Запрос обратной связи без текста о здоровье и без смены записи."""
    require(ctx, "patient")
    contacts = state(ctx).setdefault("contacts", {})
    for row in contacts.values():
        if row["status"] == "open" and row["user"] == ctx.user:
            return {"id": row["id"]}
    key = str(len(contacts) + 1)
    contacts[key] = dict(
        id=key, user=ctx.user, created=ctx.now.isoformat(), version=1, status="open"
    )
    ctx.notify("registrar", "manual", "contact-" + key, 1, "/clinic/queue")
    return {"id": key}


@router.get("/clinic/lab-contact")
async def call_queue(ctx: Web):
    require(ctx, "registrar")
    return [row for row in state(ctx).get("contacts", {}).values() if row["status"] == "open"]


class ContactDone(BaseModel):
    expected_version: int


@router.post("/clinic/lab-contact/{id}")
async def contacted(ctx: Web, id: str, data: ContactDone):
    require(ctx, "registrar")
    row = state(ctx).get("contacts", {}).get(id)
    check(row, data.expected_version)
    if row["status"] != "open":
        raise HTTPException(409, "changed")
    bump(row, "resolved")
    row.update(completed=ctx.now.isoformat(), by=ctx.user)
    return {"status": "resolved"}
