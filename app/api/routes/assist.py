"""Помощник по переписке. Только подсказка автору — отправляет человек."""

from typing import Annotated

from fastapi import APIRouter, Depends

from app.ai.providers.base import LLMProvider
from app.api.dependencies import CurrentContext, MyDoc, require_role
from app.api.routes.voice import voice_provider, voice_transcriber
from app.core.config import get_settings
from app.domain.follow_up import Identifier
from app.domain.voice import Assistance, AssistRequest
from app.services.assist import AssistService
from app.services.voice import Transcriber

router = APIRouter()
shared = APIRouter(tags=["Помощник по переписке"])


@shared.post(
    "/cases/{case_id}/assist",
    summary="Сводка, черновик ответа, перевод, расшифровка или тема и адресат",
)
async def assist(
    case_id: Identifier,
    body: AssistRequest,
    ctx: CurrentContext,
    client: MyDoc,
    provider: Annotated[LLMProvider | None, Depends(voice_provider)],
    transcriber: Annotated[Transcriber | None, Depends(voice_transcriber)],
) -> Assistance:
    allowed = get_settings().allow_external_medical_ai
    return await AssistService(client, ctx, allowed, provider, transcriber).run(case_id, body)


for role in ("patient", "doctor"):
    router.include_router(
        shared, prefix=f"/{role}", dependencies=[Depends(require_role(role, "messages"))]
    )
