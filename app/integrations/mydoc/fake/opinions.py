"""Второе мнение в демо-МИС. Храним ссылки и хэши согласованных версий файлов."""

from datetime import timedelta
from hashlib import sha256
from uuid import uuid4

from app.domain.clinic_care import ConsultationPayment
from app.domain.opinions import (
    Opinion,
    OpinionAnswer,
    OpinionConsent,
    OpinionFile,
    OpinionNote,
    OpinionSupplement,
    RequestOpinion,
    Specialist,
)
from app.integrations.mydoc.client import (
    AccessDeniedError,
    MyDocValidationError,
    NotFoundError,
    StateConflictError,
)
from app.integrations.mydoc.models import RequestContext

from . import patient
from .care_commands import CareCabinet
from .care_store import Participants, Thread
from .doctor import DoctorCabinet
from .faults import mis_call


class OpinionsMixin:
    def _specialists(self):
        for d in self.doctors:
            for branch in d.branch_ids:
                if "opinions" in self.grants.get(d.id, {}).get("doctor", {}).get(branch, ()):
                    yield Specialist(
                        id=d.id,
                        name=d.name,
                        specialty=d.specialty,
                        clinic_id=d.clinic_id,
                        branch_id=branch,
                        clinic=next(c.name for c in self.clinics if c.id == d.clinic_id),
                        fee="7000",
                        hours=48,
                    )

    @mis_call
    async def opinion_specialists(self, ctx: RequestContext) -> list[Specialist]:
        CareCabinet(self, ctx).require("messages", "chart")
        return [d for d in self._specialists() if d.id != ctx.user_id]

    def _reviewer(self, ctx, op):
        d = op.specialist
        return (
            ctx.role == "doctor"
            and ctx.user_id == d.id
            and ctx.clinic_id == d.clinic_id
            and ctx.branch_id == d.branch_id
            and "opinions" in ctx.features
        )

    def _check_opinion(self, ctx, op):
        cab = CareCabinet(self, ctx)
        if self._reviewer(ctx, op):
            cab.require("opinions")
            if not op.accepted_at or op.specialist not in self._specialists():
                raise AccessDeniedError
        else:
            if cab.doctor:
                cab.require("chart")
            cab.thread(op.case_id)

    @mis_call
    async def opinions(self, ctx: RequestContext) -> list[Opinion]:
        result = []
        for op in reversed(self.care.opinions.values()):
            try:
                self._check_opinion(ctx, op)
            except (AccessDeniedError, StateConflictError, NotFoundError):
                continue
            result.append(op.model_copy(deep=True))
        return result

    def _source_file(self, thread, doc_id):
        # Пересечение файлов пациента и лечащего врача. Черновики исключены.
        p = thread.participants

        def context(user, role):
            grants = self.grants.get(user, {}).get(role, {}).get(p.branch, ())
            return RequestContext(user, role, p.clinic, p.branch, grants)

        owner = context(p.patient, "patient")
        reader = context(p.doctor, "doctor")
        patient.check_access(self, owner, "documents")
        chart = DoctorCabinet(self, reader, "chart").chart(p.patient)
        if not any(doc["id"] == doc_id for doc in chart["documents"]):
            raise AccessDeniedError
        for doc, _ in patient.documents(self, owner):
            if doc["id"] == doc_id and doc["branch_id"] == p.branch:
                return doc, patient.download(self, owner, doc_id)
        raise AccessDeniedError

    def _files(self, thread, ids):
        if len(set(ids)) != len(ids):
            raise MyDocValidationError
        files = []
        hashes = {}
        for file_id in ids:
            doc, data = self._source_file(thread, file_id)
            hashes[file_id] = sha256(data).digest()
            files.append(OpinionFile(id=file_id, name=doc["name"], date=doc["date"]))
        return files, hashes

    def _verified_file(self, op, file_id):
        expected = self.care.file_hashes.get((op.id, file_id))
        if not expected:
            raise AccessDeniedError
        doc, data = self._source_file(self.care.cases[op.case_id], file_id)
        if sha256(data).digest() != expected:
            raise StateConflictError
        return doc, data

    @mis_call
    async def opinion_file(self, ctx, opinion_id, document_id):
        op = self.care.opinions.get(opinion_id)
        if not op or (self._reviewer(ctx, op) and op.status not in ("review", "more_data")):
            raise AccessDeniedError
        self._check_opinion(ctx, op)
        return self._verified_file(op, document_id)

    def _propose(self, cab, cmd):
        cab.require("messages", "chart")
        if not cab.doctor:
            raise AccessDeniedError
        visit = cab.visit(cmd.visit_id, "messages")
        doctor = next((d for d in self._specialists() if d.id == cmd.specialist_id), None)
        if not doctor or doctor.id == cab.ctx.user_id:
            raise AccessDeniedError
        thread = (
            cab.thread(cmd.case_id) if cmd.case_id else cab.existing(visit, "recommendation", None)
        )
        if not thread:
            thread = Thread(str(uuid4()), visit.id, Participants.of(visit), "recommendation")
        if thread.visit_id != visit.id or thread.status == "resolved":
            raise StateConflictError
        if any(
            x.case_id == thread.id and x.status in ("pending", "review", "more_data")
            for x in self.care.opinions.values()
        ):
            raise StateConflictError
        files, hashes = self._files(thread, cmd.document_ids)
        source = cab.source(visit)
        op = Opinion(
            id=str(uuid4()),
            case_id=thread.id,
            visit_id=visit.id,
            patient_name=source["patient_name"],
            doctor_name=source["doctor_name"],
            clinic=source["clinic_name"],
            specialist=doctor,
            question=cmd.question,
            files=files,
            payer=cmd.payer,
            patient_fee=doctor.fee if cmd.payer == "patient" else "0",
            status="pending",
        )
        cab.append(thread, "in_progress", text=f"Предлагаю получить второе мнение. {cmd.question}")
        return op, hashes

    def _advance(self, cab, op, cmd):
        ctx = cab.ctx
        hashes = {}
        if isinstance(cmd, OpinionConsent):
            if cab.doctor:
                raise AccessDeniedError
            if op.status != "pending":
                raise StateConflictError
            if not cmd.accept:
                op.status = "declined"
            else:
                if op.payer == "patient":
                    cab.require("payments")
                if cmd.accepted_fee != op.patient_fee or op.specialist not in self._specialists():
                    raise StateConflictError
                for doc in op.files:
                    self._verified_file(op, doc.id)
                if op.payer == "patient":
                    # Один демо-платёж на запрос, в той же операции МИС, что и согласие.
                    payment = ConsultationPayment(
                        id=f"opinion-{op.id}",
                        case_id=op.case_id,
                        amount=op.patient_fee,
                        policy_version=cab.policy_version,
                        paid_at=self.now,
                    )
                    self.care.payments[payment.id] = payment
                op.accepted_at = self.now
                op.due_at = self.now + timedelta(hours=op.specialist.hours)
                op.status = "review"
        else:
            if cmd.version != op.version:
                raise StateConflictError
            if isinstance(cmd, OpinionAnswer):
                if not self._reviewer(ctx, op):
                    raise AccessDeniedError
                if op.status != "review":
                    raise StateConflictError
                op.status = kind = cmd.kind
            else:
                if cab.doctor:
                    raise AccessDeniedError
                if op.status != "more_data":
                    raise StateConflictError
                if set(cmd.document_ids).intersection(f.id for f in op.files):
                    raise MyDocValidationError
                files, hashes = self._files(cab.thread(op.case_id), cmd.document_ids)
                op.files.extend(files)
                kind = "supplement"
                op.status = "review"
                op.due_at = self.now + timedelta(hours=op.specialist.hours)
            op.notes.append(OpinionNote(kind=kind, text=cmd.text, at=self.now))
        op.version += 1
        return op, hashes

    @mis_call
    async def change_opinion(
        self,
        ctx,
        opinion_id,
        cmd: RequestOpinion | OpinionConsent | OpinionAnswer | OpinionSupplement,
        key,
    ):
        cab = CareCabinet(self, ctx)
        scope = (ctx.user_id, ctx.role, ctx.branch_id, key)
        digest = sha256(
            f"{opinion_id}:{type(cmd).__name__}:{cmd.model_dump_json()}".encode()
        ).digest()
        if prev := self.care.opinion_keys.get(scope):
            if digest != prev[0]:
                raise MyDocValidationError
            op = self.care.opinions[prev[1]]
            self._check_opinion(ctx, op)
            return op.model_copy(deep=True)
        if isinstance(cmd, RequestOpinion):
            op, hashes = self._propose(cab, cmd)
        else:
            op = self.care.opinions.get(opinion_id)
            if not op:
                raise NotFoundError
            self._check_opinion(ctx, op)
            op, hashes = self._advance(cab, op.model_copy(deep=True), cmd)
        for doc_id, value in hashes.items():
            self.care.file_hashes[op.id, doc_id] = value
        self.care.opinions[op.id] = op
        self.care.opinion_keys[scope] = (digest, op.id)
        return op.model_copy(deep=True)
