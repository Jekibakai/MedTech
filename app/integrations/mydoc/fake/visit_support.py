"""Вымышленные данные и правила МИС для сопровождения визита."""

from datetime import timedelta
from hashlib import sha256
from uuid import uuid4

from app.domain import visit_support as vs
from app.domain.follow_up import Message, fingerprint
from app.integrations.mydoc.client import (
    AccessDeniedError,
    MyDocValidationError,
    NotFoundError,
    StateConflictError,
)
from app.integrations.mydoc.models import Booking, RequestContext

from .care_queries import CareQueries
from .care_store import Participants, Thread
from .faults import mis_call
from .patient import in_branch
from .support_store import VisitRecord


def revision(b, instructions):
    fields = (b.slot.id, b.slot.start.isoformat(), [(i.id, i.version) for i in instructions])
    return sha256(repr(fields).encode()).hexdigest()[:24]


def organize(record: VisitRecord, cmd: vs.Organize):
    if record.questions_version != cmd.expected_version:
        raise StateConflictError
    items = record.questions
    q = next((q for q in items if q.id == cmd.question_id), None)
    if not q:
        raise NotFoundError
    if cmd.operation == "delete":
        if q.outcome != "open":
            raise StateConflictError
        items.remove(q)
    elif cmd.operation == "primary":
        for item in items:
            item.primary = item is q
        items.remove(q)
        items.insert(0, q)
    else:
        index = items.index(q)
        position = index + (-1 if cmd.operation == "up" else 1)
        if not 0 <= position < len(items):
            raise MyDocValidationError
        items[index], items[position] = items[position], items[index]
    record.questions_version += 1


class VisitSupportMixin:
    def _support_visit(self, ctx: RequestContext, visit_id: str) -> Booking:
        rights = CareQueries(self, ctx)
        rights.require("schedule", "chart") if rights.doctor else rights.require("visits")
        b = next((v for v in self.bookings if v.id == visit_id), None)
        if not b:
            raise NotFoundError
        actor = b.slot.doctor_id if rights.doctor else b.patient_id
        if (
            not in_branch(ctx, b.slot)
            or actor != ctx.user_id
            or b.status in ("cancelled", "no_show")
        ):
            raise AccessDeniedError
        return b

    def _support_view(
        self, ctx: RequestContext, b: Booking, record: VisitRecord
    ) -> vs.VisitSupport:
        store = self.support
        participants = Participants.of(b)
        previous = sorted(
            (
                v
                for v in self.bookings
                if v.status == "completed"
                and v.slot.start < b.slot.start
                and v.slot.service_id == b.slot.service_id
                and Participants.of(v) == participants
            ),
            key=lambda v: v.slot.start,
            reverse=True,
        )
        prior = previous[0] if previous else None
        baseline = (
            store.records.get((prior.id, participants), VisitRecord()).survey if prior else None
        )
        current = record.survey
        change = None
        if (
            baseline
            and current
            and (baseline.form_version, baseline.maximum, baseline.unit)
            == (current.form_version, current.maximum, current.unit)
        ):
            change = {
                "wellbeing": current.wellbeing - baseline.wellbeing,
                "activity": current.activity - baseline.activity,
            }
        instructions = store.instructions.get((ctx.branch_id, b.slot.service_id), [])
        rev = revision(b, instructions)
        valid = rev == record.preparation_revision
        checked = [i.id for i in instructions if valid and i.id in record.checked]
        response = record.preparation_response if valid else None
        delay, updated = store.delay(b, self.bookings, self.now)
        return vs.VisitSupport(
            delay_alert=delay is not None and delay >= store.delay_threshold,
            preparation_revision=rev,
            preparation_response=response,
            preparation_reminder=b.slot.start - timedelta(days=1)
            if instructions and b.status in ("confirmed", "created") and b.slot.start > self.now
            else None,
            questions_version=record.questions_version,
            visit_id=b.id,
            status=b.status,
            scheduled_at=b.slot.start,
            delay_minutes=delay,
            delay_updated_at=updated,
            instructions=instructions,
            checked=checked,
            ready=(len(checked) == len(instructions) and response not in ("failed", "help"))
            if instructions
            else None,
            questions=record.questions,
            survey=current,
            previous_survey=baseline,
            previous_visit_id=prior.id if prior else None,
            change=change,
            explanations=record.explanations if "care" in ctx.features else [],
        )

    @mis_call
    async def visit_support(self, ctx: RequestContext, visit_id: str) -> vs.VisitSupport:
        b = self._support_visit(ctx, visit_id)
        return self._support_view(
            ctx, b, self.support.records.get((b.id, Participants.of(b)), VisitRecord())
        )

    @mis_call
    async def update_support(
        self, ctx: RequestContext, visit_id: str, cmd: vs.SupportCommand, key: str
    ) -> vs.VisitSupport:
        b = self._support_visit(ctx, visit_id)
        doctor = ctx.role == "doctor"
        if doctor != isinstance(cmd, (vs.Answer, vs.Clarify, vs.Estimate)):
            raise AccessDeniedError
        operations = self.support.commands
        operation = (ctx.user_id, ctx.role, key)
        digest = fingerprint(
            repr((visit_id, b.patient_id, b.slot.doctor_id, ctx.clinic_id, ctx.branch_id)), cmd
        )
        if operation in operations:
            old, response = operations[operation]
            if digest != old:
                raise MyDocValidationError
            if response.explanations and "care" not in ctx.features:
                raise AccessDeniedError
            return response.model_copy(deep=True)
        record = self.support.records.setdefault((b.id, Participants.of(b)), VisitRecord())
        if isinstance(cmd, (vs.Ask, vs.Wellness, vs.Preparation, vs.Organize)) and b.status not in (
            "created",
            "confirmed",
            "arrived",
        ):
            raise StateConflictError
        if isinstance(cmd, vs.Estimate):
            if b.status != "in_progress" or "visit_status" not in ctx.features:
                raise StateConflictError
            self.support.events.setdefault(b.id, {}).update(
                estimated_at=self.now, estimate=self.now + timedelta(minutes=cmd.minutes_until_free)
            )
        elif isinstance(cmd, vs.Organize):
            organize(record, cmd)
        elif isinstance(cmd, vs.Ask):
            record.questions_version += 1
            record.questions.append(vs.Question(id=str(uuid4()), text=cmd.text))
        elif isinstance(cmd, vs.Answer):
            if (
                cmd.expected_version is not None
                and cmd.expected_version != record.questions_version
            ):
                raise StateConflictError
            question = next((q for q in record.questions if q.id == cmd.question_id), None)
            if not question:
                raise NotFoundError
            if question.answered or (b.status == "completed" and question.outcome == "open"):
                raise StateConflictError
            if cmd.outcome != "discussed" and question.outcome != "open":
                raise StateConflictError
            if question.case_id and "messages" in ctx.features:
                case = CareQueries(self, ctx).thread(question.case_id)
                if case.status != "resolved":
                    case.messages.append(
                        Message(
                            sequence=len(case.messages) + 1,
                            author="doctor",
                            sent_at=self.now,
                            text=cmd.text,
                        )
                    )
                    case.status = "resolved"
                    case.expected_reply_at = None
            question.answer = cmd.text
            question.outcome = cmd.outcome
            question.answered = cmd.outcome == "discussed"
            question.responsible = ctx.user_id
            question.due_at = None if question.answered else self.now + timedelta(hours=cmd.hours)
            record.questions_version += 1
            if (
                not question.answered
                and "messages" in ctx.features
                and "messages"
                in self.grants.get(b.patient_id, {}).get("patient", {}).get(ctx.branch_id, ())
            ):
                cab = CareQueries(self, ctx)
                if (
                    cab.policy.accepting_new
                    and cab.policy.fee == "0"
                    and self.now < b.slot.start + timedelta(days=cab.policy.days)
                ):
                    case = Thread(
                        str(uuid4()),
                        b.id,
                        Participants.of(b),
                        "recommendation",
                        expected_reply_at=question.due_at,
                    )
                    case.messages = [
                        Message(sequence=1, author="patient", sent_at=self.now, text=question.text),
                        Message(sequence=2, author="doctor", sent_at=self.now, text=cmd.text),
                    ]
                    case.status = "in_progress" if cmd.outcome == "later" else "waiting_patient"
                    self.care.cases[case.id] = case
                    question.case_id = case.id
        elif isinstance(cmd, vs.Wellness):
            maximum = 10 if cmd.form_version == 1 else 5
            if max(cmd.wellbeing, cmd.activity) > maximum:
                raise MyDocValidationError
            record.survey = vs.Survey(
                form_version=cmd.form_version,
                maximum=maximum,
                submitted_at=self.now,
                wellbeing=cmd.wellbeing,
                activity=cmd.activity,
            )
        elif isinstance(cmd, vs.Preparation):
            items = self.support.instructions.get((ctx.branch_id, b.slot.service_id), [])
            if not items or not set(cmd.checked) <= {item.id for item in items}:
                raise MyDocValidationError
            rev = revision(b, items)
            if cmd.revision and cmd.revision != rev:
                raise StateConflictError
            if cmd.response == "ready" and len(set(cmd.checked)) != len(items):
                raise MyDocValidationError
            record.preparation_revision = rev
            record.preparation_response = cmd.response
            record.checked = cmd.checked
        elif isinstance(cmd, vs.TeachBack):
            task = CareQueries(self, ctx).task(cmd.task_id)
            if task.visit_id != visit_id:
                raise AccessDeniedError
            if cmd.expected_version is not None and cmd.expected_version != task.version:
                raise StateConflictError
            if any(
                e.task_id == task.id and e.version == task.version and e.needs_review
                for e in record.explanations
            ):
                raise StateConflictError
            case_id = None
            if "messages" in ctx.features:
                contact = CareQueries(self, ctx).contact(b, task=True)
                if contact.available and contact.free:
                    case = Thread(
                        str(uuid4()),
                        b.id,
                        Participants.of(b),
                        "prescription",
                        task_id=task.id,
                        expected_reply_at=contact.expected_reply_at,
                    )
                    case.messages.append(
                        Message(sequence=1, author="patient", sent_at=self.now, text=cmd.text)
                    )
                    self.care.cases[case.id] = case
                    case_id = case.id
            record.explanations.append(
                vs.Explanation(
                    case_id=case_id,
                    id=str(uuid4()),
                    task_id=task.id,
                    prescription=task.prescription.prescription,
                    due_date=task.prescription.due_date.isoformat(),
                    text=cmd.text,
                    needs_review=True,
                    version=task.version,
                    deadline_check=vs.check_deadline(cmd.text, task.prescription.due_date),
                )
            )
        elif isinstance(cmd, vs.Clarify):
            CareQueries(self, ctx).require("care")
            item = next((e for e in record.explanations if e.id == cmd.explanation_id), None)
            if not item:
                raise NotFoundError
            if (
                CareQueries(self, ctx).task(item.task_id).version != item.version
                or not item.needs_review
            ):
                raise StateConflictError
            if item.case_id and "messages" in ctx.features:
                case = CareQueries(self, ctx).thread(item.case_id)
                if case.status != "resolved":
                    case.messages.append(
                        Message(
                            sequence=len(case.messages) + 1,
                            author="doctor",
                            sent_at=self.now,
                            text=cmd.text,
                        )
                    )
                    case.status = "waiting_patient"
                    case.expected_reply_at = None
            item.needs_review = False
            item.reply = cmd.text
        result = self._support_view(ctx, b, record)
        operations[operation] = (digest, result.model_copy(deep=True))
        return result
