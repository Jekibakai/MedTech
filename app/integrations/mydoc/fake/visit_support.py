"""Вымышленные данные и правила МИС для сопровождения визита."""

from uuid import uuid4

from app.domain import visit_support as vs
from app.domain.follow_up import fingerprint
from app.integrations.mydoc.client import (
    AccessDeniedError,
    MyDocValidationError,
    NotFoundError,
    StateConflictError,
)
from app.integrations.mydoc.models import Booking, RequestContext

from .care_queries import CareQueries
from .care_store import Participants
from .faults import mis_call
from .patient import in_branch
from .support_store import VisitRecord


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
        if baseline and current:
            change = {
                "wellbeing": current.wellbeing - baseline.wellbeing,
                "activity": current.activity - baseline.activity,
            }
        instructions = store.instructions.get((ctx.branch_id, b.slot.service_id), [])
        checked = [i.id for i in instructions if i.id in record.checked]
        delay, updated = store.delay(b, self.bookings, self.now)
        return vs.VisitSupport(
            visit_id=b.id,
            status=b.status,
            scheduled_at=b.slot.start,
            delay_minutes=delay,
            delay_updated_at=updated,
            instructions=instructions,
            checked=checked,
            ready=len(checked) == len(instructions) if instructions else None,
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
        if doctor != isinstance(cmd, (vs.Answer, vs.Clarify)):
            raise AccessDeniedError
        operations = self.support.commands
        operation = (ctx.user_id, ctx.role, key)
        digest = fingerprint(visit_id, cmd)
        if operation in operations:
            old, response = operations[operation]
            if digest != old:
                raise MyDocValidationError
            if response.explanations and "care" not in ctx.features:
                raise AccessDeniedError
            return response.model_copy(deep=True)
        record = self.support.records.setdefault((b.id, Participants.of(b)), VisitRecord())
        if isinstance(cmd, (vs.Ask, vs.Wellness, vs.Preparation)) and b.status not in (
            "created",
            "confirmed",
            "arrived",
        ):
            raise StateConflictError
        if isinstance(cmd, vs.Ask):
            record.questions.append(vs.Question(id=str(uuid4()), text=cmd.text))
        elif isinstance(cmd, vs.Answer):
            if b.status == "completed":
                raise StateConflictError
            question = next((q for q in record.questions if q.id == cmd.question_id), None)
            if not question:
                raise NotFoundError
            if question.answered:
                raise StateConflictError
            question.answer = cmd.text
            question.answered = True
        elif isinstance(cmd, vs.Wellness):
            record.survey = vs.Survey(
                submitted_at=self.now, wellbeing=cmd.wellbeing, activity=cmd.activity
            )
        elif isinstance(cmd, vs.Preparation):
            items = self.support.instructions.get((ctx.branch_id, b.slot.service_id), [])
            if not items or not set(cmd.checked) <= {item.id for item in items}:
                raise MyDocValidationError
            record.checked = cmd.checked
        elif isinstance(cmd, vs.TeachBack):
            task = CareQueries(self, ctx).task(cmd.task_id)
            if task.visit_id != visit_id:
                raise AccessDeniedError
            if any(e.task_id == task.id and e.needs_review for e in record.explanations):
                raise StateConflictError
            record.explanations.append(
                vs.Explanation(
                    id=str(uuid4()),
                    task_id=task.id,
                    prescription=task.prescription.prescription,
                    due_date=task.prescription.due_date.isoformat(),
                    text=cmd.text,
                    needs_review=True,
                )
            )
        elif isinstance(cmd, vs.Clarify):
            CareQueries(self, ctx).require("care")
            item = next((e for e in record.explanations if e.id == cmd.explanation_id), None)
            if not item:
                raise NotFoundError
            if not item.needs_review:
                raise StateConflictError
            item.needs_review = False
            item.reply = cmd.text
        result = self._support_view(ctx, b, record)
        operations[operation] = (digest, result.model_copy(deep=True))
        return result
