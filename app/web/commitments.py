"""W06. Локальная разметка разрешённых реплик, ручные поручения и журнал."""

import re
from datetime import timedelta
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, HTTPException
from pydantic import AwareDatetime, BaseModel, Field, StrictBool

from app.domain import voice
from app.domain.follow_up import Identifier, Input
from app.integrations.mydoc.client import AccessDeniedError, NotFoundError
from app.integrations.mydoc.fake import FakeMyDocClient
from app.integrations.mydoc.fake.care_store import Participants
from app.integrations.mydoc.fake.doctor import PATIENT_NAMES, templates
from app.integrations.mydoc.fake.store import ALMATY
from app.integrations.mydoc.models import Booking, RequestContext
from app.services.doctor import DoctorService
from app.services.voice import VoiceService
from app.web.core import Web, require

router = APIRouter(tags=["W06 · Поручения"])
VISIT = "demo-visit-16"
SOURCE = "demo-transcript-16"
OPEN = {"scheduled", "in_progress"}


def seed_clinical(client: FakeMyDocClient) -> None:
    """Разрешённый вымышленный пример только для изолированной демонстрации."""
    slot = next(s for s in client.slots if s.id == "s-arai-1216-1030")
    booking = Booking(VISIT, slot, "aliya", "in_progress", VISIT)
    client.bookings.append(booking)
    client.taken.add(slot.id)
    scope = VISIT, Participants.of(booking)
    client.voice.consent[scope] = voice.ConsentState(
        recording=True, store_audio=True, transcript=True, version=1, updated_at=client.now
    )
    segments = [
        voice.Segment(start=12, end=16, text="Врач: Я свяжусь с вами через неделю"),
        voice.Segment(start=32, end=36, text="Врач: Если будет результат, я напишу"),
        voice.Segment(start=45, end=47, text="Пациент: Я сам позвоню"),
        voice.Segment(start=64, end=66, text="Врач: Позвоню в пятницу…"),
        voice.Segment(start=67, end=70, text="Врач: Нет, давайте в понедельник"),
    ]
    draft = voice.make_dictation(templates()[0], segments, None, "follow_up")
    draft.id = SOURCE
    client.voice.drafts[scope] = draft


class TranscriptRef(Input):
    draft_id: Identifier


class FinishVisit(Input):
    expected_status: Literal["in_progress"]


class TaskFields(Input):
    title: str = Field(min_length=1, max_length=300)
    due: AwareDatetime
    channel: Literal["call", "message", "internal"]
    published: StrictBool


class ManualTask(TaskFields):
    visit_id: Identifier


class CommitmentReceipt(BaseModel):
    id: str
    status: str
    version: int


class TaskAction(Input):
    action: Literal["edit", "confirm", "reject", "start", "finish", "cancel", "reschedule", "link"]
    expected_version: int = Field(ge=1)
    fields: TaskFields | None = None
    reason: str = Field(default="", max_length=500)
    due: AwareDatetime | None = None
    target_id: Identifier | None = None


def _tasks(ctx: Web) -> dict:
    return ctx.data.setdefault("commitments", {})


def _visits(ctx: Web) -> dict[str, Booking]:
    rights = ctx.client.grants.get(ctx.user, {}).get(ctx.role, {}).get(ctx.branch, ())
    doctor = ctx.role == "doctor"
    needed = {"schedule", "chart", "protocols"} if doctor else {"visits"}
    if not needed.issubset(rights):
        return {}
    return {
        b.id: b
        for b in ctx.client.bookings
        if b.slot.branch_id == ctx.branch
        and b.slot.clinic_id == ctx.clinic
        and b.status not in ("cancelled", "no_show")
        and ctx.user == (b.slot.doctor_id if doctor else b.patient_id)
    }


def _episode(ctx: Web, visit_id: str) -> Booking:
    require(ctx, "doctor")
    visit = _visits(ctx).get(visit_id)
    if not visit:
        raise HTTPException(403, "access_denied")
    return visit


def _doctor(ctx: Web) -> RequestContext:
    rights = ctx.client.grants[ctx.user]["doctor"][ctx.branch]
    return RequestContext(ctx.user, "doctor", ctx.clinic, ctx.branch, rights)


async def _draft(ctx: Web, visit_id: str) -> voice.Draft | None:
    service = VoiceService(ctx.client, _doctor(ctx))
    try:
        consent = await service.consent(visit_id)
        if consent.recording and consent.transcript and consent.store_audio:
            return await service.draft(visit_id)
    except (NotFoundError, AccessDeniedError):
        return None
    return None


def _segments(draft: voice.Draft) -> list[voice.Segment]:
    distinct = {(s.start, s.end, s.text): s for field in draft.fields for s in field.sources}
    return [distinct[k] for k in sorted(distinct)]


def _extract(draft: voice.Draft, visit: Booking):
    """Подсказки без модели. Реплики без автора требуют явной проверки врачом."""
    rows: list[dict] = []
    for index, segment in enumerate(_segments(draft)):
        text = segment.text.casefold()
        if text.startswith(("пациент:", "пациентка:", "науқас:")):
            continue
        if rows and re.search(r"(нет, давайте|жоқ, онда)", text):
            rows[-1].update(hint="conflict", suggested_day=None)
            rows[-1]["sources"].append(index)
            continue
        if not re.search(r"(свяжусь|позвоню|напишу|хабарласамын|жазамын)", text):
            continue
        day = None
        hint = "time"
        if not text.startswith(("врач:", "дәрігер:")):
            hint = "speaker"
        elif "если" in text or "егер" in text:
            hint = "condition"
        elif "через неделю" in text or "бір аптадан кейін" in text:
            day = (visit.slot.start.date() + timedelta(days=7)).isoformat()
        rows.append(
            {
                "sources": [index],
                "suggested_day": day,
                "hint": hint,
                "draft_id": draft.id,
                "language": "kk" if text.startswith("дәрігер:") else "ru",
                "suggestion": "write" if ("напишу" in text or "жазамын" in text) else "contact",
            }
        )
    return rows


def _new(ctx: Web, visit: Booking, **fields) -> dict:
    uid = uuid4().hex
    row = _tasks(ctx)[uid] = {
        "id": uid,
        "visit_id": visit.id,
        "patient": visit.patient_id,
        "owner": ctx.user,
        "version": 1,
        "status": "draft",
        "created_at": ctx.now.isoformat(),
        "history": [],
        "published": False,
        **fields,
    }
    return row


def _mine(ctx: Web, row: dict, visit: Booking | None) -> bool:
    return bool(visit and row["owner"] == ctx.user and row["patient"] == visit.patient_id)


def _due(row: dict, ctx: Web) -> bool:
    return row["status"] in OPEN and row["due"] <= ctx.now.isoformat()


def notify_due(ctx: Web) -> None:
    if ctx.role != "doctor":
        return
    visits = _visits(ctx)
    for row in _tasks(ctx).values():
        if _mine(ctx, row, visits.get(row["visit_id"])) and _due(row, ctx):
            ctx.notify(ctx.user, "due", row["id"], row["version"], "/doctor/tasks")


def _view(ctx: Web, visit: Booking, row: dict, draft: voice.Draft | None):
    result = {**row, "overdue": _due(row, ctx), "quotes": []}
    if "draft_id" in row:
        if draft and draft.id == row["draft_id"]:
            segments = _segments(draft)
            result["quotes"] = [
                {"id": index, "start": segments[index].start, "text": segments[index].text}
                for index in row["sources"]
            ]
        elif row["status"] == "draft":
            return None
    result["recipient"] = PATIENT_NAMES.get(visit.patient_id, visit.patient_id)
    return result


def _messages(ctx: Web, visit: Booking) -> list[dict]:
    """Связать только ещё не отправленный вопрос из того же эпизода."""
    if "messages" not in _doctor(ctx).features:
        return []
    messages = []
    for task in ctx.client.care.tasks.values():
        check = task.check_in
        if (
            task.visit_id != visit.id
            or task.participants != Participants.of(visit)
            or not check
            or check.case_id
            or check.cancelled
        ):
            continue
        if task.superseded_by or task.status not in ("active", "awaiting_result"):
            check.cancelled = True
            continue
        messages.append(
            {
                "id": "message-" + task.id,
                "due": check.scheduled_at.isoformat(),
                "title": check.text,
            }
        )
    return messages


@router.post("/doctor/visits/{visit_id}/commitments/finish")
async def finish_visit(ctx: Web, visit_id: str, body: FinishVisit) -> dict:
    visit = _episode(ctx, visit_id)
    if visit.status != body.expected_status:
        raise HTTPException(409, "visit_changed")
    result = await DoctorService(ctx.client, _doctor(ctx)).set_status(
        visit_id, "completed", ctx.key
    )
    return {"visit_id": visit.id, "status": result["status"]}


@router.get("/doctor/commitments")
async def commitments(ctx: Web, visit_id: str | None = None) -> dict:
    require(ctx, "doctor")
    visits = {visit_id: _episode(ctx, visit_id)} if visit_id else _visits(ctx)
    tasks, episodes = [], []
    for visit in visits.values():
        scoped = [
            r for r in _tasks(ctx).values() if r["visit_id"] == visit.id and _mine(ctx, r, visit)
        ]
        draft = await _draft(ctx, visit.id) if scoped or visit_id else None
        if visit_id or visit.slot.start.date() == ctx.now.date():
            episodes.append(
                {
                    "id": visit.id,
                    "start": visit.slot.start.isoformat(),
                    "now": ctx.now.isoformat(),
                    "name": PATIENT_NAMES.get(visit.patient_id, visit.patient_id),
                    "draft_id": draft.id if draft else None,
                    "status": visit.status,
                    "messages": _messages(ctx, visit) if visit_id else [],
                    "protocol": [
                        {"label": field.label, "value": field.value}
                        for field in draft.fields
                        if field.value
                    ]
                    if visit_id and draft
                    else [],
                }
            )
        for row in scoped:
            item = _view(ctx, visit, row, draft)
            if item:
                tasks.append(item)
    notify_due(ctx)
    return {"tasks": sorted(tasks, key=lambda r: r.get("due", "")), "visits": episodes}


@router.post("/doctor/visits/{visit_id}/commitments/preview")
async def preview_commitments(ctx: Web, visit_id: str, body: TranscriptRef) -> dict:
    visit = _episode(ctx, visit_id)
    draft = await _draft(ctx, visit_id)
    if not draft or draft.id != body.draft_id:
        raise HTTPException(403, "access_denied")
    for item in _extract(draft, visit):
        if not any(
            _mine(ctx, r, visit)
            and r["visit_id"] == visit_id
            and r.get("draft_id") == draft.id
            and r["sources"] == item["sources"]
            for r in _tasks(ctx).values()
        ):
            _new(ctx, visit, **item)
    return await commitments(ctx, visit_id)


def _fields(ctx: Web, body: TaskFields) -> dict:
    if body.due <= ctx.now or (body.channel == "internal" and body.published):
        raise HTTPException(422, "invalid_task")
    return {**body.model_dump(), "due": body.due.astimezone(ALMATY).isoformat()}


def _duplicate(ctx: Web, visit: Booking, fields: dict) -> dict | None:
    for existing in _tasks(ctx).values():
        if (
            _mine(ctx, existing, visit)
            and existing["visit_id"] == visit.id
            and existing["status"] in OPEN | {"done"}
            and existing["title"].casefold() == fields["title"].casefold()
            and existing["due"] == fields["due"]
            and existing["channel"] == fields["channel"]
        ):
            return existing
    return None


def _publish(ctx: Web, row: dict):
    if row["published"] and row["status"] in OPEN | {"done", "cancelled"}:
        ctx.notify(row["patient"], "commitment", row["id"], row["version"], "/patient/plan")


@router.post("/doctor/commitments")
async def manual_task(ctx: Web, body: ManualTask) -> CommitmentReceipt:
    visit = _episode(ctx, body.visit_id)
    fields = _fields(ctx, body)
    fields.pop("visit_id")
    if existing := _duplicate(ctx, visit, fields):
        return CommitmentReceipt.model_validate(existing)
    row = _new(ctx, visit, status="scheduled", **fields)
    _publish(ctx, row)
    return CommitmentReceipt.model_validate(row)


@router.post("/doctor/commitments/{task_id}/actions")
async def act(ctx: Web, task_id: str, body: TaskAction) -> CommitmentReceipt:
    require(ctx, "doctor")
    row = _tasks(ctx).get(task_id)
    if not row or not _mine(ctx, row, _visits(ctx).get(row["visit_id"])):
        raise HTTPException(403, "access_denied")
    visit = _episode(ctx, row["visit_id"])
    state, action = row["status"], body.action
    if row["version"] != body.expected_version:
        raise HTTPException(409, "task_changed")
    if state == "draft":
        draft = await _draft(ctx, visit.id)
        if not draft or draft.id != row["draft_id"]:
            raise HTTPException(403, "access_denied")
        if action == "reject":
            row["status"] = "rejected"
        elif action == "link" and any(m["id"] == body.target_id for m in _messages(ctx, visit)):
            row.update(status="linked", linked_to=body.target_id)
        elif action == "link":
            other = _tasks(ctx).get(body.target_id)
            if not other or other["visit_id"] != visit.id or not _mine(ctx, other, visit):
                raise HTTPException(403, "access_denied")
            if other["status"] not in OPEN:
                raise HTTPException(409, "task_changed")
            row.update(status="linked", linked_to=other["id"])
        elif action in {"edit", "confirm"} and body.fields:
            fields = _fields(ctx, body.fields)
            row.update(fields)
            if action == "confirm":
                if existing := _duplicate(ctx, visit, fields):
                    row.update(status="linked", linked_to=existing["id"])
                else:
                    row["status"] = "scheduled"
        else:
            raise HTTPException(422, "invalid_action")
    elif state == "scheduled" and action == "start":
        row["status"] = "in_progress"
    elif state in OPEN and action in {"finish", "cancel", "reschedule"}:
        if not body.reason:
            raise HTTPException(422, "reason_required")
        if action == "reschedule":
            if not body.due or body.due <= ctx.now:
                raise HTTPException(422, "invalid_due")
            row.update(status="scheduled", due=body.due.astimezone(ALMATY).isoformat())
        else:
            row["status"] = "done" if action == "finish" else "cancelled"
    else:
        raise HTTPException(409, "task_changed")
    row["version"] += 1
    row["history"].append(
        {
            "action": action,
            "at": ctx.now.isoformat(),
            "author": ctx.user,
            "reason": body.reason,
            "due": row.get("due"),
        }
    )
    _publish(ctx, row)
    return CommitmentReceipt.model_validate(row)


@router.get("/patient/commitments")
async def published_commitments(ctx: Web) -> list[dict]:
    require(ctx, "patient")
    visits = _visits(ctx)
    return [
        {key: row[key] for key in ("id", "status", "title", "due", "channel")}
        for row in _tasks(ctx).values()
        if row["published"]
        and row["patient"] == ctx.user
        and row["visit_id"] in visits
        and visits[row["visit_id"]].slot.doctor_id == row["owner"]
        and row["status"] in OPEN | {"done", "cancelled"}
    ]
