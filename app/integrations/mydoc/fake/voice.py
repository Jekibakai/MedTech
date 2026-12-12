"""Звуковые сообщения и согласия на визит в локальной МИС."""

from hashlib import sha256
from uuid import uuid4

from app.domain import voice as v
from app.domain.follow_up import fingerprint
from app.integrations.mydoc.client import (
    AccessDeniedError,
    MyDocValidationError,
    NotFoundError,
    StateConflictError,
)
from app.integrations.mydoc.models import RequestContext

from .care_commands import CareCabinet
from .care_store import Participants
from .doctor import DoctorCabinet
from .faults import mis_call
from .voice_store import Recording


class VoiceMixin:
    def _scope(self, ctx: RequestContext, visit_id: str):
        b = self._support_visit(ctx, visit_id)
        if ctx.role == "doctor":
            DoctorCabinet(self, ctx, "protocols")
        return visit_id, Participants.of(b)

    def _voice_op(self, ctx, key):
        return ctx.user_id, ctx.role, ctx.clinic_id, ctx.branch_id, key

    def _voice_previous(self, op, digest):
        previous = self.voice.operations.get(op)
        if previous is None:
            return None
        if previous[0] != digest:
            raise MyDocValidationError
        return previous[1]

    @mis_call
    async def voice_consent(
        self,
        ctx: RequestContext,
        visit_id: str,
        cmd: v.Consent | None = None,
        key: str | None = None,
    ) -> v.ConsentState:
        scope = self._scope(ctx, visit_id)
        state = self.voice.consent.get(scope, v.ConsentState())
        if cmd is None:
            return state
        if ctx.role != "patient" or not key:
            raise AccessDeniedError
        op = self._voice_op(ctx, key)
        digest = fingerprint(str(scope), cmd)
        if self._voice_previous(op, digest):
            return state
        state = v.ConsentState(**cmd.model_dump(), version=state.version + 1, updated_at=self.now)
        self.voice.consent[scope] = state
        self.voice.operations[op] = (digest, True)
        if not state.store_audio:
            for uid, r in list(self.voice.recordings.items()):
                if not r.case_id and (r.visit_id, r.owner) == scope:
                    del self.voice.recordings[uid]
            if draft := self.voice.drafts.get(scope):
                draft.audio_id = None
        if not state.transcript:
            self.voice.drafts.pop(scope, None)
        return state

    def _audio_scope(self, ctx, target, is_case):
        if is_case:
            thread = CareCabinet(self, ctx).thread(target)
            return (thread.visit_id, thread.participants)
        scope = self._scope(ctx, target)
        consent = self.voice.consent.get(scope)
        if ctx.role != "doctor" or not consent or not consent.recording or not consent.store_audio:
            raise AccessDeniedError
        return scope

    @mis_call
    async def voice_upload(
        self,
        ctx: RequestContext,
        target: str,
        is_case: bool,
        media_type: str,
        data: bytes,
        key: str,
    ) -> v.AudioReceipt:
        scope = self._audio_scope(ctx, target, is_case)
        op = self._voice_op(ctx, key)
        digest = sha256(f"{scope}:{is_case}:{target}:".encode() + data).hexdigest()
        if previous := self._voice_previous(op, digest):
            if previous.audio_id not in self.voice.recordings:
                raise NotFoundError
            return previous
        receipt = v.AudioReceipt(audio_id=str(uuid4()), media_type=media_type, size=len(data))
        if is_case:
            cabinet = CareCabinet(self, ctx)
            thread = cabinet.thread(target)
            if thread.status == "resolved":
                raise StateConflictError
            if not cabinet.can_reply(thread):
                raise AccessDeniedError
            status = "new" if thread.status == "new" and ctx.role == "patient" else "in_progress"
            receipt.sequence = cabinet.append(
                thread, status, event="voice", audio_id=receipt.audio_id
            ).sequence
        self.voice.recordings[receipt.audio_id] = Recording(
            scope[1], scope[0], target if is_case else None, receipt, data
        )
        self.voice.operations[op] = (digest, receipt)
        return receipt

    @mis_call
    async def voice_download(
        self, ctx: RequestContext, target: str, is_case: bool, audio_id: str
    ) -> tuple[str, bytes]:
        scope = self._audio_scope(ctx, target, is_case)
        item = self.voice.recordings.get(audio_id)
        if (
            not item
            or (item.visit_id, item.owner) != scope
            or item.case_id != (target if is_case else None)
        ):
            raise NotFoundError
        return item.receipt.media_type, item.data

    def _draft_scope(self, ctx, visit_id):
        scope = self._scope(ctx, visit_id)
        consent = self.voice.consent.get(scope)
        if ctx.role != "doctor" or not consent or not consent.transcript:
            raise AccessDeniedError
        return scope

    @mis_call
    async def voice_draft(self, ctx: RequestContext, visit_id: str) -> v.Draft:
        scope = self._draft_scope(ctx, visit_id)
        if scope not in self.voice.drafts:
            raise NotFoundError
        return self.voice.drafts[scope].model_copy(deep=True)

    @mis_call
    async def save_voice_draft(
        self,
        ctx: RequestContext,
        visit_id: str,
        version: int,
        key: str,
        digest: str,
        draft: v.Draft | None,
    ) -> v.Draft | None:
        scope = self._draft_scope(ctx, visit_id)
        if self.voice.consent[scope].version != version:
            raise StateConflictError
        op = self._voice_op(ctx, key)
        if existing := self._voice_previous(op, digest):
            current = self.voice.drafts.get(scope)
            if not current or current.id != existing:
                raise StateConflictError
            return current.model_copy(deep=True)
        if not draft:
            return None
        self.voice.drafts[scope] = draft
        self.voice.operations[op] = (digest, draft.id)
        return draft.model_copy(deep=True)

    @mis_call
    async def review_voice_draft(
        self, ctx: RequestContext, visit_id: str, cmd: v.ReviewDraft, key: str
    ) -> v.Draft:
        scope = self._draft_scope(ctx, visit_id)
        draft = self.voice.drafts.get(scope)
        if not cmd.confirmed:
            raise MyDocValidationError
        if not draft or draft.id != cmd.draft_id:
            raise StateConflictError
        op = self._voice_op(ctx, key)
        digest = fingerprint(visit_id, cmd)
        if self._voice_previous(op, digest):
            return draft.model_copy(deep=True)
        if draft.reviewed:
            raise StateConflictError
        # Публикация выполняется только отдельным действием врача.
        DoctorCabinet(self, ctx, "protocols").save(visit_id, draft.template_id, cmd.fields, key)
        for f in draft.fields:
            value = cmd.fields.get(f.id)
            if f.value != value:
                f.value = value
                f.origin = "doctor" if value else "missing"
        draft.reviewed = True
        self.voice.operations[op] = (digest, draft.id)
        return draft.model_copy(deep=True)
