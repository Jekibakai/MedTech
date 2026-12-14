"""Редакции назначения сохраняются в демо-МИС отдельно от подписанного протокола."""

from datetime import datetime, timedelta
from hashlib import sha256
from uuid import uuid4

from app.domain import clinic_care as clinic
from app.domain import follow_up as care
from app.integrations.mydoc.client import (
    AccessDeniedError,
    MyDocValidationError,
    StateConflictError,
)
from app.integrations.mydoc.models import Booking

from . import patient
from .care_queries import CareQueries
from .care_store import Assignment, Participants, Thread


class CareRevisions(CareQueries):
    def validate_service(self, service_id: str) -> None:
        if not any(
            s.service_id == service_id and patient.in_branch(self.ctx, s) for s in self.store.slots
        ):
            raise MyDocValidationError

    def edition(
        self,
        b: Booking,
        proposal: care.TrackPrescription,
        version: int,
        series_id: str | None = None,
    ) -> list[Assignment]:
        self.require("protocols")
        if proposal.drug:
            self.require("drug_scan")
        if proposal.service_id:
            self.validate_service(proposal.service_id)
        if proposal.due_date < self.now.date():
            raise MyDocValidationError
        if any(
            t.visit_id == b.id
            and t.protocol_version == self.data.revisions.get(b.id, 1)
            and (series_id is None or self.current(t))
            and t.series_id != series_id
            and t.prescription.prescription == proposal.prescription
            for t in self.data.tasks.values()
        ):
            raise StateConflictError
        tasks = []
        origin = series_id or str(uuid4())
        for i in range(proposal.repeat_count):
            due = proposal.due_date + timedelta(days=i * proposal.interval_days)
            tasks.append(
                Assignment(
                    id=origin if i == 0 and series_id is None else str(uuid4()),
                    visit_id=b.id,
                    participants=Participants.of(b),
                    version=version,
                    prescription=proposal.model_copy(update={"due_date": due}),
                    series_id=origin,
                    protocol_version=self.data.revisions.get(b.id, 1),
                    occurrence=i + 1,
                    published_at=self.now,
                )
            )
        return tasks

    def commit_edition(self, tasks: list[Assignment], previous: list[Assignment]) -> care.Receipt:
        first = tasks[0]
        receipt = care.Receipt(
            task_id=first.id,
            task_status=first.status,
            version=first.version,
            task_ids=[t.id for t in tasks],
        )
        for task in previous:
            task.superseded_by = first.id
        self.data.tasks.update({t.id: t for t in tasks})
        return receipt

    def track(self, visit_id: str, cmd: care.TrackPrescription) -> care.Receipt:
        self.require("protocols")
        b = self.visit(visit_id, "care")
        protocol = self.store.protocols.get(b.id)
        if not protocol or protocol["status"] != "published":
            raise StateConflictError
        lines = protocol["content"]["fields"].get("prescriptions", "").splitlines()
        if cmd.prescription not in [s.strip() for s in lines]:
            raise MyDocValidationError
        version = self.data.revisions.get(b.id, 1)
        return self.commit_edition(self.edition(b, cmd, version), [])

    def revision(
        self, task_id: str, proposal: care.TrackPrescription
    ) -> tuple[clinic.RevisionPreview, list[Assignment], list[Assignment]]:
        if not self.doctor:
            raise AccessDeniedError
        task = self.task(task_id)
        previous = [
            t for t in self.data.tasks.values() if t.series_id == task.series_id and self.current(t)
        ]
        planned = self.edition(
            self.visit(task.visit_id, "care"), proposal, task.version + 1, task.series_id
        )
        # Изменение состояния между просмотром и подтверждением требует нового просмотра.
        snapshot = [(t.id, t.version, t.status, t.marked_at, len(t.reviews)) for t in previous]
        digest = sha256(f"{task_id}|{proposal.model_dump_json()}|{snapshot}".encode()).hexdigest()
        preview = clinic.RevisionPreview(
            preview_id=digest,
            series_id=task.series_id,
            expected_version=task.version,
            current_prescription=task.prescription.prescription,
            proposed_prescription=proposal.prescription,
            scheduled_dates=[t.prescription.due_date for t in planned],
            replaced_task_ids=[t.id for t in previous if t.status != "completed"],
            completed_count=sum(t.status == "completed" for t in previous),
            pending_reviews=sum(t.status == "pending_review" for t in previous),
        )
        return preview, planned, previous

    def publish_revision(self, task_id: str, cmd: care.PublishPrescription) -> care.Receipt:
        if not cmd.confirmed:
            raise MyDocValidationError
        proposal = care.TrackPrescription.model_validate(
            cmd.model_dump(exclude={"expected_version", "confirmed", "preview_id"})
        )
        preview, planned, previous = self.revision(task_id, proposal)
        if preview.expected_version != cmd.expected_version or preview.preview_id != cmd.preview_id:
            raise StateConflictError
        return self.commit_edition(planned, previous)

    def history(self, task_id: str) -> list[care.Task]:
        task = self.task(task_id, history=True)
        tasks = [
            self.task_view(self.task(t.id, history=True))
            for t in self.data.tasks.values()
            if t.series_id == task.series_id
        ]
        return sorted(tasks, key=lambda t: (-t.version, t.occurrence))

    def reminder(self, task: Assignment) -> clinic.Reminder | None:
        if self.doctor:
            raise AccessDeniedError
        if task.participants.branch != self.ctx.branch_id or not self.current(task):
            return None
        view = self.task_view(task)
        if not view.reminders_active:
            return None
        at = datetime.combine(view.due_date, view.reminder_time, self.now.tzinfo)
        event = sha256(f"{task.id}/{at.isoformat()}".encode()).hexdigest()
        return clinic.Reminder(
            event_id=event, task_id=task.id, scheduled_at=at, ready=at <= self.now
        )

    def claim(self, task_id: str, cmd: care.ClaimReminder) -> care.Receipt:
        reminder = self.reminder(self.task(task_id))
        if not reminder or not reminder.ready or reminder.event_id != cmd.event_id:
            raise StateConflictError
        self.data.delivered.add(task_id)
        return care.Receipt(task_id=task_id, event_id=cmd.event_id)

    def set_preference(self, task_id: str, cmd: care.ReminderPreference) -> care.Receipt:
        task = self.task(task_id)
        self.data.reminders[task.series_id] = cmd
        return care.Receipt(task_id=task_id)

    def set_policy(self, cmd: care.UpdateContactPolicy) -> care.Receipt:
        self.require("clinic_settings")
        if cmd.expected_version != self.policy_version:
            raise StateConflictError
        self.data.policies[self.ctx.branch_id] = cmd.policy
        self.data.policy_versions[self.ctx.branch_id] = self.policy_version + 1
        return care.Receipt(version=self.policy_version + 1)

    def link(self, case_id: str, cmd: care.LinkVisit) -> care.Receipt:
        thread = self.thread(case_id)
        visit = patient.visit(self.store, self.ctx, cmd.visit_id)
        self.require("visits")
        if cmd.sequence > len(thread.messages):
            raise MyDocValidationError
        msg = thread.messages[cmd.sequence - 1]
        if (
            (msg.event, msg.author) not in (("suggest_visit", "doctor"), ("check_in", "angime"))
            or visit.slot.service_id != msg.service_id
            or visit.slot.start <= msg.sent_at
            or not patient.in_branch(self.ctx, visit.slot)
            or visit.status in ("cancelled", "no_show")
        ):
            raise MyDocValidationError
        if msg.event == "check_in":
            task = self.task(thread.task_id)
            if not task.check_in or task.check_in.case_id != case_id:
                raise StateConflictError
        key = (case_id, cmd.sequence)
        if key in self.data.repeat_visits or visit.id in self.data.repeat_visits.values():
            raise StateConflictError
        self.data.repeat_visits[key] = visit.id
        return care.Receipt(case_id=case_id, sequence=cmd.sequence, linked_visit_id=visit.id)

    def checkout(
        self, thread: Thread, consent: care.PaymentConsent | None
    ) -> clinic.ConsultationPayment | None:
        if self.policy.fee == "0":
            if consent is not None:
                raise StateConflictError
            return None
        self.require("payments")
        if not consent or not consent.confirmed:
            raise MyDocValidationError
        if consent.amount != self.policy.fee or consent.policy_version != self.policy_version:
            raise StateConflictError
        # Демо-МИС атомарно подтверждает платёж и создание обращения, без внешней транзакции.
        return clinic.ConsultationPayment(
            id=str(uuid4()),
            case_id=thread.id,
            amount=self.policy.fee,
            policy_version=self.policy_version,
            paid_at=self.now,
        )
