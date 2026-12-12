from typing import Protocol

from app.domain import voice as v
from app.integrations.mydoc.models import RequestContext


class VoiceClient(Protocol):
    async def voice_consent(
        self,
        ctx: RequestContext,
        visit_id: str,
        cmd: v.Consent | None = None,
        key: str | None = None,
    ) -> v.ConsentState: ...
    async def voice_upload(
        self,
        ctx: RequestContext,
        target: str,
        is_case: bool,
        media_type: str,
        data: bytes,
        key: str,
    ) -> v.AudioReceipt: ...
    async def voice_download(
        self, ctx: RequestContext, target: str, is_case: bool, audio_id: str
    ) -> tuple[str, bytes]: ...
    async def voice_draft(self, ctx: RequestContext, visit_id: str) -> v.Draft: ...
    async def save_voice_draft(
        self,
        ctx: RequestContext,
        visit_id: str,
        version: int,
        key: str,
        digest: str,
        draft: v.Draft | None,
    ) -> v.Draft | None: ...
    async def review_voice_draft(
        self, ctx: RequestContext, visit_id: str, cmd: v.ReviewDraft, key: str
    ) -> v.Draft: ...
