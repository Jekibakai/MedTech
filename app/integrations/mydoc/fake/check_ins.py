"""Отложенные сообщения в демо-МИС. Каждая отправка повторно проверяет обе стороны."""

import asyncio
from datetime import datetime, timedelta
from time import monotonic
from typing import TYPE_CHECKING
from uuid import uuid4

from app.domain import follow_up as care
from app.domain.check_in import preferred_time, question_draft
from app.integrations.mydoc.client import (
    AccessDeniedError,
    MyDocValidationError,
    NotFoundError,
    StateConflictError,
)
from app.integrations.mydoc.models import RequestContext

from . import patient
from .care_store import Assignment, CheckIn, Thread
from .store import DemoStore

if TYPE_CHECKING:
    from .care_queries import CareQueries


def validate(cab: "CareQueries", task: Assignment, at: datetime) -> None:
    cab.require("care", "messages")
    if not cab.doctor:
        raise AccessDeniedError
    if task.status not in ("active", "awaiting_result"):
        raise StateConflictError
    visit = cab.visit(task.visit_id, "messages")
    grants = cab.store.grants.get(visit.patient_id, {}).get("patient", {})
    if not {"care", "messages"}.issubset(grants.get(cab.ctx.branch_id, ())):
        raise AccessDeniedError
    contact = cab.contact(visit, task=True)
    if not contact.free or not contact.available or not cab.policy.allow_replies:
        raise AccessDeniedError
    if at < cab.now or at >= contact.expires_at:
        raise MyDocValidationError
    if any(
        thread.task_id == task.id and thread.topic == "prescription" and thread.status != "resolved"
        for thread in cab.data.cases.values()
    ):
        raise StateConflictError


def deliver(cab: "CareQueries", task: Assignment, item: CheckIn) -> str:
    thread = Thread(
        str(uuid4()),
        task.visit_id,
        task.participants,
        "prescription",
        task.id,
        status="waiting_patient",
    )
    thread.messages.append(
        care.Message(
            sequence=1,
            author="angime",
            event="check_in",
            sent_at=cab.now,
            text=item.text,
            service_id=task.prescription.service_id,
        )
    )
    thread.read["doctor"] = 1
    cab.data.cases[thread.id] = thread
    item.case_id = thread.id
    return thread.id


def schedule(cab: "CareQueries", task_id: str, cmd: care.ScheduleCheckIn) -> care.Receipt:
    task = cab.task(task_id)
    if task.check_in and not task.check_in.cancelled:
        raise StateConflictError
    at = datetime.combine(cmd.day, cmd.at, cab.now.tzinfo) if cmd.day else cab.now
    validate(cab, task, at)
    item = CheckIn(at, cmd.text)
    task.check_in = item
    case_id = deliver(cab, task, item) if at == cab.now else None
    return care.Receipt(task_id=task_id, case_id=case_id)


def dispatch_due(store: DemoStore) -> None:
    from .care_queries import CareQueries

    for task in store.care.tasks.values():
        item = task.check_in
        if not item or item.case_id or item.cancelled or item.scheduled_at > store.now:
            continue
        p = task.participants
        features = store.grants.get(p.doctor, {}).get("doctor", {}).get(p.branch, ())
        ctx = RequestContext(p.doctor, "doctor", p.clinic, p.branch, features)
        try:
            cab = CareQueries(store, ctx)
            validate(cab, cab.task(task.id), cab.now)
        except (AccessDeniedError, NotFoundError, StateConflictError, MyDocValidationError):
            item.cancelled = True
            continue
        deliver(cab, task, item)


async def tick(store: DemoStore) -> None:
    """Время сценария идёт от стартовой даты демо с точностью до минуты."""
    start = monotonic()
    while True:
        await asyncio.sleep(60)
        minutes = int((monotonic() - start) // 60)
        start += minutes * 60
        store.now += timedelta(minutes=minutes)
        dispatch_due(store)


def reply(cab: "CareQueries", case_id: str, cmd: care.ReplyCheckIn) -> care.Receipt:
    thread = cab.thread(case_id)
    if not thread.task_id or cab.doctor or not cab.can_reply(thread):
        raise AccessDeniedError
    task = cab.task(thread.task_id)
    item = task.check_in
    if not item or item.case_id != case_id or item.private_reply or task.status == "completed":
        raise StateConflictError
    item.private_reply = cmd.text
    thread.read["patient"] = max(1, thread.read.get("patient", 0))
    return care.Receipt(task_id=task.id, case_id=case_id)


def view(cab: "CareQueries", task: Assignment, thread: Thread | None = None) -> care.CheckIn | None:
    item = task.check_in
    if not item or "messages" not in cab.features:
        return None
    if thread is None:
        if not cab.doctor:
            return None
        if item.case_id:
            thread = cab.thread(item.case_id)
    elif thread.id != item.case_id:
        return None
    result = care.CheckIn(
        scheduled_at=item.scheduled_at,
        text=item.text,
        case_id=item.case_id,
        cancelled=item.cancelled,
        service_id=task.prescription.service_id,
    )
    if thread is None:
        return result
    result.question = next(
        (m.text for m in thread.messages if m.author == "patient" and m.text), None
    )
    linked = cab.data.repeat_visits.get((thread.id, 1))
    if linked and ("chart" if cab.doctor else "visits") in cab.features:
        for visit in cab.store.bookings:
            if (
                visit.id == linked
                and visit.patient_id == task.participants.patient
                and patient.in_branch(cab.ctx, visit.slot)
                and visit.slot.service_id == result.service_id
            ):
                result.booking_id = visit.id
                result.booking_at = visit.slot.start
                result.booking_status = visit.status
                break
    if cab.doctor or not item.private_reply:
        return result
    result.reply = item.private_reply
    result.preference = preferred_time(item.private_reply)
    if not result.question:
        result.draft = question_draft(item.private_reply)
    if (
        result.service_id
        and {"visits", "booking"}.issubset(cab.features)
        and not linked
        and cab.current(task)
        and task.status in ("active", "awaiting_result")
    ):
        for slot in sorted(cab.store.slots, key=lambda s: s.start):
            if (
                slot.id not in cab.store.taken
                and patient.in_branch(cab.ctx, slot)
                and slot.service_id == result.service_id
                and slot.start > cab.now
            ):
                result.slots.append(
                    care.CheckInSlot(
                        id=slot.id,
                        start=slot.start.astimezone(cab.now.tzinfo),
                        price=str(slot.price) if slot.price is not None else None,
                    )
                )
    return result
