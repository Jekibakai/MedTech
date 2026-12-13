"""Анкета пациента к визиту в демо-МИС (6.4).

Хранится только отправленная пациентом версия; черновик остаётся на телефоне.
Врач видит анкету визита в своём филиале при праве на карту; файл, к которому у врача
нет доступа, показывается без названия и с `available=False`.
"""

from dataclasses import dataclass, field
from datetime import datetime

from app.domain import intake as it
from app.integrations.mydoc.client import (
    AccessDeniedError,
    MyDocValidationError,
    StateConflictError,
)
from app.integrations.mydoc.models import Booking, RequestContext

from . import patient
from .care_store import Participants
from .doctor import DoctorCabinet
from .faults import mis_call

OPEN = ("created", "confirmed", "arrived")


@dataclass(repr=False)
class StoredIntake:
    version: int
    submitted_at: datetime
    answers: it.IntakeAnswers
    summary: it.IntakeSummary


@dataclass
class IntakeStore:
    records: dict[tuple[str, Participants], StoredIntake] = field(default_factory=dict, repr=False)
    operations: dict[tuple[str, str, str, str], tuple[str, it.Intake]] = field(
        default_factory=dict, repr=False
    )


class IntakeMixin:
    def _intake_files(
        self, ctx: RequestContext, b: Booking, ids: list[str]
    ) -> list[it.IntakeAttachment]:
        if not ids:
            return []
        patient.check_access(self, ctx, "documents")
        own = {
            doc["id"]: doc
            for doc, _ in patient.documents(self, ctx)
            if doc["kind"] == "upload" and doc["clinic_id"] == b.slot.clinic_id
        }
        if any(i not in own for i in ids):
            raise MyDocValidationError
        return [
            it.IntakeAttachment(document_id=i, name=own[i].get("name"), available=True) for i in ids
        ]

    def _intake_view(
        self, ctx: RequestContext, b: Booking, record: StoredIntake | None
    ) -> it.Intake:
        if record is None:
            return it.Intake(
                visit_id=b.id,
                version=0,
                submitted_at=None,
                answers=None,
                attachments=[],
                summary=None,
            )
        ids = record.answers.attachment_ids
        if ctx.role == "doctor":
            chart = DoctorCabinet(self, ctx, "chart").chart(b.patient_id)["documents"]
            visible = {doc["id"]: doc for doc in chart}
        else:
            visible = {doc["id"]: doc for doc, _ in patient.documents(self, ctx)}
        # Файл без доступа: ни названия, ни идентификатора — только пометка `hidden-N`.
        shown = {i: i if i in visible else f"hidden-{n}" for n, i in enumerate(ids, 1)}
        attachments = [
            it.IntakeAttachment(
                document_id=shown[i],
                name=visible[i].get("name") if i in visible else None,
                available=i in visible,
            )
            for i in ids
        ]
        summary = record.summary.model_copy(deep=True)
        for item in summary.items:
            if item.document_id and item.document_id not in visible:
                item.document_id = shown.get(item.document_id, "hidden")
                item.text = ""
        answers = record.answers.model_copy(
            update={"attachment_ids": [i for i in ids if i in visible]}
        )
        return it.Intake(
            visit_id=b.id,
            version=record.version,
            submitted_at=record.submitted_at,
            answers=answers,
            attachments=attachments,
            summary=summary,
        )

    def _intake_record(self, b: Booking) -> StoredIntake | None:
        return self.intakes.records.get((b.id, Participants.of(b)))

    @mis_call
    async def intake(self, ctx: RequestContext, visit_id: str) -> it.Intake:
        b = self._support_visit(ctx, visit_id)
        return self._intake_view(ctx, b, self._intake_record(b))

    @mis_call
    async def intake_files(
        self, ctx: RequestContext, visit_id: str, document_ids: list[str]
    ) -> list[it.IntakeAttachment]:
        b = self._support_visit(ctx, visit_id)
        if ctx.role != "patient":
            raise AccessDeniedError
        return self._intake_files(ctx, b, document_ids)

    def _intake_check(
        self, ctx: RequestContext, visit_id: str, data: it.IntakeInput, key: str, digest: str
    ) -> tuple[Booking, it.Intake | None]:
        b = self._support_visit(ctx, visit_id)
        if ctx.role != "patient":
            raise AccessDeniedError
        operation = (ctx.user_id, ctx.role, b.id, key)
        if operation in self.intakes.operations:
            old, response = self.intakes.operations[operation]
            if old != digest:
                raise MyDocValidationError
            return b, response.model_copy(deep=True)
        if b.status not in OPEN:
            raise StateConflictError
        current = self._intake_record(b)
        if data.expected_version != (current.version if current else 0):
            raise StateConflictError
        return b, None

    @mis_call
    async def intake_operation(
        self, ctx: RequestContext, visit_id: str, data: it.IntakeInput, key: str, digest: str
    ) -> it.Intake | None:
        return self._intake_check(ctx, visit_id, data, key, digest)[1]

    @mis_call
    async def save_intake(
        self,
        ctx: RequestContext,
        visit_id: str,
        data: it.IntakeInput,
        key: str,
        digest: str,
        summary: it.IntakeSummary,
    ) -> it.Intake:
        b, previous = self._intake_check(ctx, visit_id, data, key, digest)
        if previous is not None:
            return previous
        self._intake_files(ctx, b, data.attachment_ids)
        # От проверок до записи нет await: параллельная отправка не перезапишет версию.
        record = StoredIntake(
            version=data.expected_version + 1,
            submitted_at=self.now,
            answers=it.IntakeAnswers(**data.model_dump(exclude={"expected_version"})),
            summary=summary,
        )
        self.intakes.records[b.id, Participants.of(b)] = record
        result = self._intake_view(ctx, b, record)
        self.intakes.operations[ctx.user_id, ctx.role, b.id, key] = (
            digest,
            result.model_copy(deep=True),
        )
        return result
