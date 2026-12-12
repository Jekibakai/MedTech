"""Отчёт филиала. В ответ МИС выходят только агрегаты по достаточно большим группам."""

from collections import defaultdict
from datetime import date
from statistics import mean

from app.domain.clinic_care import CareReport
from app.integrations.mydoc.client import AccessDeniedError, MyDocValidationError

from .care_queries import CareQueries
from .care_store import Participants

# Порог демо, в рабочей МИС задаётся договорённостью с клиникой.
MIN_PATIENTS = 3


def visible(patients: list[str]) -> bool:
    return len(set(patients)) >= MIN_PATIENTS


def safe_count(patients: list[str]) -> int | None:
    return len(patients) if visible(patients) or not patients else None


def share(rows: list[tuple[str, bool]]) -> float | None:
    # По доле и знаменателю нельзя восстановить размер малой группы.
    success = [p for p, done in rows if done]
    other = [p for p, done in rows if not done]
    if not rows or safe_count(success) is None or safe_count(other) is None:
        return None
    return round(len(success) / len(rows), 4)


def report(cab: CareQueries, start: date, end: date) -> CareReport:
    cab.require("clinic_reports")
    if not cab.doctor:
        raise AccessDeniedError
    if start > end or (end - start).days > 365:
        raise MyDocValidationError
    visits = {
        v.id: v
        for v in cab.store.bookings
        if v.slot.clinic_id == cab.ctx.clinic_id and v.slot.branch_id == cab.ctx.branch_id
    }
    due = []
    marked = []
    accepted = []
    received = []
    reviewed = []
    waits = []
    reasons = defaultdict(list)
    proposals = []
    for t in cab.data.tasks.values():
        visit = visits.get(t.visit_id)
        if (
            not visit
            or visit.status != "completed"
            or t.participants != Participants.of(visit)
            or not cab.current(t)
        ):
            continue
        pid = t.participants.patient
        on_time = False
        for r in t.reviews:
            if start <= r.submitted_at.date() <= end:
                received.append(pid)
            if r.reviewed_at and start <= r.reviewed_at.date() <= end:
                reviewed.append(pid)
                waits.append((r.reviewed_at - r.submitted_at).total_seconds() / 60)
            # Срок пациента определяется подачей принятого документа.
            if r.decision == "accepted":
                on_time = r.submitted_at.date() <= t.prescription.due_date
        if start <= t.prescription.due_date <= end:
            if t.marked_at:
                marked.append(pid)
                if not t.prescription.requires_result:
                    on_time = t.marked_at.date() <= t.prescription.due_date
            if any(r.decision == "accepted" for r in t.reviews):
                accepted.append(pid)
            due.append((pid, on_time))
        latest = next(
            (reason for at, reason in reversed(t.barriers) if start <= at.date() <= end), None
        )
        if latest:
            reasons[latest].append(pid)
    for thread in cab.data.cases.values():
        visit = visits.get(thread.visit_id)
        if (
            not visit
            or visit.status != "completed"
            or thread.participants != Participants.of(visit)
        ):
            continue
        for msg in thread.messages:
            if msg.event != "suggest_visit" or not start <= msg.sent_at.date() <= end:
                continue
            target = cab.data.repeat_visits.get((thread.id, msg.sequence))
            linked = visits.get(target) if target else None
            matched = bool(
                linked
                and linked.status == "completed"
                and linked.patient_id == visit.patient_id
                and linked.slot.service_id == msg.service_id
                and linked.slot.start > msg.sent_at
            )
            proposals.append((visit.patient_id, matched))
    safe_reasons = {reason: len(ids) for reason, ids in reasons.items() if visible(ids)}
    has_sample = any(
        visible(ids) for ids in ([p for p, _ in due], received, reviewed, [p for p, _ in proposals])
    ) or bool(safe_reasons)
    result = CareReport(
        start=start, end=end, minimum_patients=MIN_PATIENTS, suppressed=not has_sample
    )
    if has_sample:
        result.tasks_due = safe_count([p for p, _ in due])
        result.marked_by_patient = safe_count(marked)
        result.accepted_by_doctor = safe_count(accepted)
        result.on_time_share = share(due)
        result.received = safe_count(received)
        result.reviewed = safe_count(reviewed)
        result.mean_review_minutes = round(mean(waits), 1) if visible(reviewed) else None
        result.barriers = safe_reasons
        result.repeat_suggested = safe_count([p for p, _ in proposals])
        result.repeat_completed_share = share(proposals)
    return result
