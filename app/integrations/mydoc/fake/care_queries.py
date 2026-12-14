"""Чтение связанных объектов и проверка прав МИС, включая повторы команд."""

from datetime import time, timedelta
from zoneinfo import ZoneInfo

from app.domain import follow_up as care
from app.integrations.mydoc.client import (
    AccessDeniedError,
    MyDocValidationError,
    NotFoundError,
    StateConflictError,
)
from app.integrations.mydoc.models import Booking, RequestContext

from . import check_ins, patient
from .care_store import Assignment, Participants, Thread
from .doctor import PATIENT_NAMES, DoctorCabinet
from .store import DemoStore


class CareQueries:
    def __init__(self, store: DemoStore, ctx: RequestContext):
        self.store = store
        self.data = store.care
        self.ctx = ctx
        self.policy = self.data.policies.get(ctx.branch_id, care.ContactPolicy())
        self.now = store.now.astimezone(ZoneInfo(self.policy.timezone))
        self.policy_version = self.data.policy_versions.get(ctx.branch_id, 1)
        self.doctor = ctx.role == "doctor"
        self.grants = store.grants.get(ctx.user_id, {}).get(ctx.role, {})
        self.features = set(ctx.features).intersection(self.grants.get(ctx.branch_id, ()))
        if not self.features or not any(
            c.id == ctx.clinic_id and any(b.id == ctx.branch_id for b in c.branches)
            for c in store.clinics
        ):
            raise AccessDeniedError

    def require(self, *features: str) -> None:
        if not self.features.issuperset(features):
            raise AccessDeniedError

    def visit(self, visit_id: str, feature: str, *, aggregate: bool = False) -> Booking:
        self.require(feature)
        for b in self.store.bookings:
            if b.id != visit_id:
                continue
            if self.doctor:
                allowed = b.slot.doctor_id == self.ctx.user_id and patient.in_branch(
                    self.ctx, b.slot
                )
            else:
                allowed = (
                    b.patient_id == self.ctx.user_id
                    and patient.in_clinic(self.store, self.ctx, b.slot, feature)
                    and (aggregate or patient.in_branch(self.ctx, b.slot))
                )
            if not allowed or b.status != "completed" or b.slot.start > self.now:
                raise AccessDeniedError
            return b
        raise NotFoundError

    def source(self, b: Booking) -> dict:
        doctor = next(
            (
                d
                for d in self.store.doctors
                if d.id == b.slot.doctor_id
                and d.clinic_id == b.slot.clinic_id
                and b.slot.branch_id in d.branch_ids
            ),
            None,
        )
        if not doctor:
            raise AccessDeniedError
        return dict(
            visit_id=b.id,
            clinic_name=next(c.name for c in self.store.clinics if c.id == b.slot.clinic_id),
            clinic_id=b.slot.clinic_id,
            branch_id=b.slot.branch_id,
            patient_id=b.patient_id,
            patient_name=PATIENT_NAMES.get(b.patient_id, "Пациент"),
            doctor_id=doctor.id,
            doctor_name=doctor.name,
        )

    def current(self, task: Assignment) -> bool:
        return (
            task.superseded_by is None
            and self.data.revisions.get(task.visit_id, 1) == task.protocol_version
        )

    def task(self, task_id: str, *, aggregate: bool = False, history: bool = False) -> Assignment:
        self.require("care")
        task = self.data.tasks.get(task_id)
        if not task:
            raise NotFoundError
        visit = self.visit(task.visit_id, "care", aggregate=aggregate)
        if task.participants != Participants.of(visit):
            raise AccessDeniedError
        protocol = self.store.protocols.get(task.visit_id)
        if not protocol:
            raise AccessDeniedError
        # Снимок уже опубликованного назначения не зависит от текста нового черновика.
        if not self.current(task):
            if history:
                return task
            raise StateConflictError
        if protocol["status"] != "published":
            raise AccessDeniedError
        return task

    def analysis(self, analysis_id: str, patient_id: str) -> None:
        if self.doctor:
            rows = DoctorCabinet(self.store, self.ctx, "chart").chart(patient_id)["analyses"]
        else:
            self.require("analyses")
            rows = patient.analyses(self.store, self.ctx)
        if not any(a["id"] == analysis_id and a["branch_id"] == self.ctx.branch_id for a in rows):
            raise AccessDeniedError

    def document(self, document_id: str, patient_id: str) -> dict:
        if self.doctor:
            rows = DoctorCabinet(self.store, self.ctx, "chart").chart(patient_id)["documents"]
        else:
            self.require("documents")
            rows = (doc for doc, _ in patient.documents(self.store, self.ctx))
        for doc in rows:
            if (
                doc["id"] == document_id
                and doc["clinic_id"] == self.ctx.clinic_id
                and doc["branch_id"] == self.ctx.branch_id
                and doc["kind"] in ("upload", "study")
            ):
                return doc
        raise AccessDeniedError

    def recipient(self, b: Booking, feature: str) -> bool:
        return feature in self.store.grants.get(b.slot.doctor_id, {}).get("doctor", {}).get(
            b.slot.branch_id, ()
        )

    def contact(self, b: Booking, *, task: bool = False, analysis: bool = False) -> care.Contact:
        expires = b.slot.start + timedelta(minutes=b.slot.duration_minutes, days=self.policy.days)
        reason = None
        if (
            not self.recipient(b, "messages")
            or (self.policy.fee != "0" and "payments" not in self.features)
            or (task and not self.recipient(b, "care"))
            or (analysis and not self.recipient(b, "chart"))
        ):
            reason = "unavailable"
        elif self.now >= expires:
            reason = "expired"
        elif not self.policy.accepting_new:
            reason = "paused"
        return care.Contact(
            **self.source(b),
            policy=self.policy,
            policy_version=self.policy_version,
            free=self.policy.fee == "0",
            expires_at=expires,
            expected_reply_at=self.policy.expected_at(self.now),
            available=reason is None,
            reason=reason,
        )

    def contacts(
        self, visit_id: str | None, task_id: str | None, analysis_id: str | None
    ) -> list[care.Contact]:
        self.require("messages")
        if self.doctor:
            raise AccessDeniedError
        if task_id:
            linked = self.task(task_id).visit_id
            if visit_id is not None and visit_id != linked:
                raise MyDocValidationError
            visit_id = linked
        if analysis_id:
            self.analysis(analysis_id, self.ctx.user_id)
        if visit_id:
            return [
                self.contact(
                    self.visit(visit_id, "messages"), task=bool(task_id), analysis=bool(analysis_id)
                )
            ]
        return [
            self.contact(b, analysis=bool(analysis_id))
            for b in patient.visits(self.store, self.ctx, "messages")
            if patient.in_branch(self.ctx, b.slot)
            and b.status == "completed"
            and b.slot.start <= self.now
        ]

    def thread(self, case_id: str) -> Thread:
        self.require("messages")
        thread = self.data.cases.get(case_id)
        if not thread:
            raise NotFoundError
        b = self.visit(thread.visit_id, "messages")
        if thread.participants != Participants.of(b):
            raise AccessDeniedError
        if thread.task_id:
            self.task(thread.task_id, history=True)
        if thread.analysis_id:
            self.analysis(thread.analysis_id, b.patient_id)
        return thread

    def can_reply(self, thread: Thread) -> bool:
        if thread.status == "resolved":
            return False
        if self.doctor:
            return True
        b = self.visit(thread.visit_id, "messages")
        return self.can_deliver(thread, b) and self.now < self.contact(b).expires_at

    def can_deliver(self, thread: Thread, b: Booking) -> bool:
        return (
            self.policy.allow_replies
            and self.recipient(b, "messages")
            and (not thread.task_id or self.recipient(b, "care"))
            and (not thread.analysis_id or self.recipient(b, "chart"))
        )

    def requested_file(self, thread: Thread) -> bool:
        return (
            not self.doctor
            and thread.status == "waiting_patient"
            and thread.messages[-1].event == "request_documents"
            and self.policy.allow_requested_files_after_expiry
            and "documents" in self.features
            and self.can_deliver(thread, b := self.visit(thread.visit_id, "messages"))
            and self.recipient(b, "chart")
            and self.now >= self.contact(b).expires_at
        )

    def case_view(self, thread: Thread) -> care.Case:
        b = self.visit(thread.visit_id, "messages")
        task = self.task(thread.task_id, history=True) if thread.task_id else None
        return care.Case(
            **self.source(b),
            id=thread.id,
            topic=thread.topic,
            task_id=thread.task_id,
            analysis_id=thread.analysis_id,
            prescription=task.prescription.prescription if task else None,
            prescription_version=task.version if task else None,
            prescription_current=self.current(task) if task else None,
            status=thread.status,
            version=len(thread.messages),
            last_message_at=thread.messages[-1].sent_at,
            unread=sum(
                m.author != self.ctx.role
                for m in thread.messages[thread.read.get(self.ctx.role, 0) :]
            ),
            expected_reply_at=thread.expected_reply_at,
            can_reply=self.can_reply(thread),
            can_send_requested_file=self.requested_file(thread),
            can_open_chart=self.doctor and "chart" in self.features,
            check_in=check_ins.view(self, task, thread) if task else None,
        )

    def cases(self, case_id: str | None) -> list[care.Case]:
        self.require("messages")
        if case_id:
            return [self.case_view(self.thread(case_id))]
        result = []
        for id_ in self.data.cases:
            try:
                result.append(self.case_view(self.thread(id_)))
            except (AccessDeniedError, StateConflictError):
                continue
        return sorted(result, key=lambda c: c.last_message_at, reverse=True)

    def messages(self, case_id: str, after: int, limit: int) -> care.Messages:
        thread = self.thread(case_id)
        b = self.visit(thread.visit_id, "messages")
        page = thread.messages[after : after + limit]
        # Записи пересчитываются на чтении и показываются только самому пациенту.
        if not self.doctor and "visits" in self.features:
            upcoming = [
                v
                for v in patient.visits(self.store, self.ctx)
                if patient.in_branch(self.ctx, v.slot)
                and v.slot.start > self.now
                and v.status in ("created", "confirmed")
            ]
            page = [
                msg.model_copy(
                    update={
                        "existing_visit_ids": tuple(
                            v.id for v in upcoming if v.slot.service_id == msg.service_id
                        )
                    }
                )
                if msg.event in ("suggest_visit", "check_in")
                else msg
                for msg in page
            ]
        for m in page:
            for doc_id in m.document_ids:
                self.document(doc_id, b.patient_id)
        return care.Messages(
            items=page, next_after=after + limit if len(thread.messages) > after + limit else None
        )

    def can_submit(self, task: Assignment) -> bool:
        b = self.visit(task.visit_id, "care", aggregate=True)
        if self.doctor or not self.current(task) or not patient.in_branch(self.ctx, b.slot):
            return False
        accepts_correction = (
            task.status == "clarification" and self.policy.allow_requested_files_after_expiry
        )
        return (
            "documents" in self.features
            and self.recipient(b, "care")
            and self.recipient(b, "chart")
            and task.prescription.requires_result
            and task.status not in ("pending_review", "completed")
            and (
                self.now.date() <= task.prescription.due_date
                or accepts_correction
                or (
                    "messages" in self.features
                    and (
                        self.contact(b).available
                        or any(
                            c.task_id == task.id and c.topic == "result" and self.requested_file(c)
                            for c in self.data.cases.values()
                        )
                    )
                )
            )
        )

    def task_view(self, task: Assignment) -> care.Task:
        b = self.visit(task.visit_id, "care", aggregate=True)
        left = (task.prescription.due_date - self.now.date()).days
        here = patient.in_branch(self.ctx, b.slot)
        current = self.current(task)
        editable = (
            current
            and not self.doctor
            and here
            and task.status not in ("completed", "pending_review")
        )
        queue = care.queue_for(task.status, left)
        if not current and task.status != "pending_review":
            queue = "archived"
        ids = []
        if here and "messages" in self.features:
            for thread in self.data.cases.values():
                if thread.task_id == task.id:
                    try:
                        ids.append(self.thread(thread.id).id)
                    except AccessDeniedError:
                        continue
        for review in task.reviews:
            if here:
                self.document(review.document_id, b.patient_id)
        reminder = self.data.reminders.get(
            task.series_id, care.ReminderPreference(enabled=True, at=time(9))
        )
        return care.Task(
            **self.source(b),
            id=task.id,
            version=task.version,
            series_id=task.series_id,
            published_at=task.published_at
            or b.slot.start + timedelta(minutes=b.slot.duration_minutes),
            occurrence=task.occurrence,
            reminder_time=reminder.at,
            reminders_enabled=reminder.enabled,
            is_current=current,
            protocol_id=self.store.protocols[b.id]["id"],
            **task.prescription.model_dump(exclude={"drug"}),
            drug=task.prescription.drug if here and "drug_scan" in self.features else None,
            days_left=left,
            queue=queue,
            status=task.status,
            marked_at=task.marked_at,
            barrier=task.barrier,
            case_ids=ids,
            check_in=check_ins.view(self, task),
            reviews=[
                r.model_copy(update={"case_id": r.case_id if r.case_id in ids else None})
                for r in task.reviews
            ]
            if here
            else [],
            can_submit=self.can_submit(task),
            can_complete=editable and task.status == "active" and task.marked_at is None,
            can_report_barrier=editable,
            reminders_active=(
                current
                and reminder.enabled
                and task.status in ("active", "awaiting_result")
                and task.id not in self.data.delivered
            ),
        )

    def tasks(self) -> list[care.Task]:
        self.require("care")
        result = []
        for task_id in self.data.tasks:
            try:
                task = self.task(task_id, aggregate=True, history=True)
                if self.current(task) or task.reviews:
                    result.append(self.task_view(task))
            except (AccessDeniedError, StateConflictError):
                continue
        return sorted(result, key=lambda t: (t.due_date, t.id))
