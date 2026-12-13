"""Временные разрешения демо-МИС. Файлы остаются в исходной клинике."""

from base64 import b32encode
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from hashlib import sha256
from hmac import compare_digest, digest
from secrets import token_bytes
from uuid import uuid4
from zoneinfo import ZoneInfo

from app.domain.sharing import CreateShare, DocumentShare, IssuedShare, SharedFile, ShareRecipient
from app.integrations.mydoc.client import (
    AccessDeniedError,
    MyDocValidationError,
    NotFoundError,
    StateConflictError,
)
from app.integrations.mydoc.models import RequestContext

from . import patient
from .doctor import DoctorCabinet
from .faults import mis_call


def now() -> datetime:
    # Часы расписания демо заморожены. Разрешение должно истечь и без движения расписания.
    return datetime.now(ZoneInfo("Asia/Almaty"))


@dataclass
class Source:
    document_id: str
    branch: str
    content_hash: bytes


@dataclass
class Grant:
    owner: str
    clinic_id: str
    sources: tuple[Source, ...]
    command: CreateShare
    share: DocumentShare

    def view(self) -> DocumentShare:
        if self.share.revoked_at is None and now() >= self.share.expires_at:
            return self.share.model_copy(update={"status": "expired"})
        return self.share

    def owned_by(self, ctx: RequestContext) -> bool:
        return self.owner == ctx.user_id and self.clinic_id == ctx.clinic_id

    def addressed_to(self, ctx: RequestContext) -> bool:
        target = self.share.recipient
        return (
            target.doctor_id == ctx.user_id
            and target.clinic_id == ctx.clinic_id
            and target.branch_id == ctx.branch_id
        )


@dataclass
class ShareStore:
    grants: dict[str, Grant] = field(default_factory=dict)
    operations: dict[tuple[str, str, str, str], str] = field(default_factory=dict)
    secret: bytes = field(default_factory=lambda: token_bytes(32), repr=False)

    def token(self, share_id: str) -> str:
        # Одинаковый ответ при потере связи. Секрет не входит в номер разрешения или URL.
        mac = digest(self.secret, share_id.encode(), "sha256")
        return "MD1-" + b32encode(mac[:15]).decode()


class SharingMixin:
    def _recipients(self):
        for doctor in self.doctors:
            grants = self.grants.get(doctor.id, {}).get("doctor", {})
            for clinic in self.clinics:
                if clinic.id != doctor.clinic_id:
                    continue
                for branch in clinic.branches:
                    if branch.id in doctor.branch_ids and "shared_documents" in grants.get(
                        branch.id, ()
                    ):
                        yield ShareRecipient(
                            doctor_id=doctor.id,
                            doctor=doctor.name,
                            specialty=doctor.specialty,
                            clinic_id=clinic.id,
                            clinic=clinic.name,
                            branch_id=branch.id,
                            branch=branch.name,
                        )

    @mis_call
    async def share_recipients(self, ctx: RequestContext) -> list[ShareRecipient]:
        patient.check_access(self, ctx, "documents")
        return list(self._recipients())

    def _shared_source(self, grant: Grant, index: int = 0) -> bytes:
        # Согласие относится к выбранным версиям. Отзыв прав на любой источник
        # закрывает приглашение целиком, в том числе его метаданные.
        if not 0 <= index < len(grant.sources):
            raise AccessDeniedError
        selected = b""
        for i, source in enumerate(grant.sources):
            features = self.grants.get(grant.owner, {}).get("patient", {}).get(source.branch, ())
            owner = RequestContext(grant.owner, "patient", grant.clinic_id, source.branch, features)
            patient.check_access(self, owner, "documents")
            body = patient.download(self, owner, source.document_id)
            if sha256(body).digest() != source.content_hash:
                raise AccessDeniedError
            if i == index:
                selected = body
        return selected

    @mis_call
    async def create_share(self, ctx: RequestContext, cmd: CreateShare, key: str) -> IssuedShare:
        patient.check_access(self, ctx, "documents")
        recipient = next(
            (
                r
                for r in self._recipients()
                if r.doctor_id == cmd.doctor_id and r.branch_id == cmd.branch_id
            ),
            None,
        )
        if not recipient:
            raise AccessDeniedError
        op = (ctx.user_id, ctx.clinic_id, ctx.branch_id, key)
        if previous := self.sharing.operations.get(op):
            grant = self.sharing.grants[previous]
            if cmd != grant.command:
                raise MyDocValidationError
            if grant.view().status != "pending":
                raise StateConflictError
            self._shared_source(grant)
            return IssuedShare(share=grant.share, token=self.sharing.token(previous))

        if cmd.second_document_id == cmd.document_id:
            raise MyDocValidationError
        available = {d["id"]: d for d, _ in patient.documents(self, ctx)}
        files = []
        sources = []
        for uid in (cmd.document_id, cmd.second_document_id):
            if uid is None:
                continue
            doc = available.get(uid)
            if not doc:
                raise AccessDeniedError
            if doc["media_type"] not in {
                "text/plain",
                "image/jpeg",
                "image/png",
                "image/heic",
                "application/pdf",
            }:
                raise MyDocValidationError
            body = patient.download(self, ctx, uid)
            sources.append(Source(uid, doc["branch_id"], sha256(body).digest()))
            files.append(
                SharedFile(
                    name=doc["name"], date=doc["date"], media_type=doc["media_type"], opened_at=None
                )
            )
        clinic = next(c for c in self.clinics if c.id == ctx.clinic_id)
        name = next(
            (c.full_name for c in self.identity.cards.values() if c.user_id == ctx.user_id),
            "Пациент",
        )
        share = DocumentShare(
            id=uuid4().hex,
            recipient=recipient,
            patient_name=name,
            clinic=clinic.name,
            **files[0].model_dump(),
            second=files[1] if len(files) > 1 else None,
            status="pending",
            expires_at=now() + timedelta(minutes=cmd.minutes),
            claimed_at=None,
            revoked_at=None,
        )
        grant = Grant(ctx.user_id, ctx.clinic_id, tuple(sources), cmd, share)
        self._shared_source(grant)
        self.sharing.grants[share.id] = grant
        self.sharing.operations[op] = share.id
        return IssuedShare(share=share, token=self.sharing.token(share.id))

    @mis_call
    async def list_shares(self, ctx: RequestContext) -> list[DocumentShare]:
        grants = reversed(self.sharing.grants.values())
        if ctx.role == "patient":
            patient.check_access(self, ctx, "documents")
            return [g.view() for g in grants if g.owned_by(ctx)]
        DoctorCabinet(self, ctx, "shared_documents")
        result = []
        for grant in grants:
            if grant.addressed_to(ctx) and grant.view().status == "active":
                try:
                    self._shared_source(grant)
                except (AccessDeniedError, NotFoundError):
                    continue
                result.append(grant.share)
        return result

    @mis_call
    async def revoke_share(self, ctx: RequestContext, share_id: str) -> DocumentShare:
        patient.check_access(self, ctx, "documents")
        grant = self.sharing.grants.get(share_id)
        if not grant or not grant.owned_by(ctx):
            raise AccessDeniedError
        if grant.view().status in {"pending", "active"}:
            grant.share = grant.share.model_copy(update={"revoked_at": now(), "status": "revoked"})
        return grant.view()

    @mis_call
    async def claim_share(self, ctx: RequestContext, token: str) -> DocumentShare:
        DoctorCabinet(self, ctx, "shared_documents")
        # До погашения QR нет await. Повтор и ошибочный адресат не раскрывают метаданные.
        for uid, grant in self.sharing.grants.items():
            if (
                grant.addressed_to(ctx)
                and grant.view().status == "pending"
                and compare_digest(self.sharing.token(uid), token)
            ):
                self._shared_source(grant)
                grant.share = grant.share.model_copy(
                    update={"claimed_at": now(), "status": "active"}
                )
                return grant.share
        raise AccessDeniedError

    @mis_call
    async def shared_document(
        self, ctx: RequestContext, share_id: str, *, record_open: bool, index: int = 0
    ) -> tuple[str, bytes]:
        DoctorCabinet(self, ctx, "shared_documents")
        grant = self.sharing.grants.get(share_id)
        if not grant or not grant.addressed_to(ctx) or grant.view().status != "active":
            raise AccessDeniedError
        content = self._shared_source(grant, index)
        item = grant.share.second if index else grant.share
        if not item:
            raise AccessDeniedError
        if record_open and not item.opened_at:
            opened = item.model_copy(update={"opened_at": now()})
            if index:
                grant.share = grant.share.model_copy(update={"second": opened})
            else:
                grant.share = opened
        return item.media_type, content
