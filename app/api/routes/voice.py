"""Голосовые сообщения, согласие на запись приёма и проверяемый черновик протокола."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request
from fastapi.responses import Response

from app.ai.factory import build_provider
from app.ai.providers.base import LLMProvider
from app.api.dependencies import CurrentContext, IdempotencyKey, MyDoc, require_role
from app.core.config import get_settings
from app.domain import voice as v
from app.domain.follow_up import Identifier
from app.integrations.groq.whisper import WhisperTranscriber
from app.integrations.mydoc.client import AccessDeniedError, MyDocValidationError
from app.integrations.mydoc.models import RequestContext
from app.services.voice import (
    AIUnavailable,
    EmptyTranscript,
    ExternalProcessingDenied,
    Transcriber,
    VoiceService,
    read_audio,
)

router = APIRouter(tags=["Голос"])
shared = APIRouter(tags=["Голос"])
PatientVisit = Annotated[RequestContext, Depends(require_role("patient", "visits"))]
DoctorVisit = Annotated[RequestContext, Depends(require_role("doctor", "protocols"))]
AUDIO_BODY = {
    "requestBody": {
        "required": True,
        "content": {"application/octet-stream": {"schema": {"type": "string", "format": "binary"}}},
    }
}
AUDIO_RESPONSE = {
    200: {
        "content": {
            "audio/mp4": {"schema": {"type": "string", "format": "binary"}},
            "audio/webm": {"schema": {"type": "string", "format": "binary"}},
            "audio/wav": {"schema": {"type": "string", "format": "binary"}},
        }
    }
}


def voice_provider() -> LLMProvider | None:
    return build_provider(get_settings())


def voice_transcriber() -> Transcriber | None:
    settings = get_settings()
    if not settings.groq_api_key:
        return None
    return WhisperTranscriber(
        settings.groq_api_key.get_secret_value(),
        settings.groq_base_url,
        settings.groq_whisper_model,
    )


def service(client, ctx, provider=None, transcriber=None) -> VoiceService:
    allowed = get_settings().allow_external_medical_ai
    return VoiceService(client, ctx, allowed, provider, transcriber)


def audio(media_type: str, data: bytes) -> Response:
    return Response(data, media_type=media_type, headers={"Cache-Control": "no-store"})


@router.get("/patient/visits/{visit_id}/voice/consent", summary="Согласия на запись приёма")
async def patient_consent(visit_id: Identifier, ctx: PatientVisit, client: MyDoc) -> v.ConsentState:
    return await service(client, ctx).consent(visit_id)


@router.post("/patient/visits/{visit_id}/voice/consent", summary="Дать или отозвать согласие")
async def set_consent(
    visit_id: Identifier, body: v.Consent, ctx: PatientVisit, client: MyDoc, key: IdempotencyKey
) -> v.ConsentState:
    return await service(client, ctx).set_consent(visit_id, body, key)


@router.get("/doctor/visits/{visit_id}/voice/consent", summary="Что пациент разрешил на визите")
async def doctor_consent(visit_id: Identifier, ctx: DoctorVisit, client: MyDoc) -> v.ConsentState:
    return await service(client, ctx).consent(visit_id)


@shared.post("/cases/{case_id}/voice", summary="Голосовое сообщение", openapi_extra=AUDIO_BODY)
async def case_voice(
    case_id: Identifier, request: Request, ctx: CurrentContext, client: MyDoc, key: IdempotencyKey
) -> v.AudioReceipt:
    length = request.headers.get("content-length")
    return await service(client, ctx).upload(case_id, True, request.stream(), length, key)


@shared.get(
    "/cases/{case_id}/voice/audio/{audio_id}",
    summary="Прослушать голосовое сообщение",
    response_class=Response,
    responses=AUDIO_RESPONSE,
)
async def case_audio(
    case_id: Identifier, audio_id: Identifier, ctx: CurrentContext, client: MyDoc
) -> Response:
    return audio(*await service(client, ctx).download(case_id, True, audio_id))


@router.post(
    "/doctor/visits/{visit_id}/voice",
    summary="Сохранить запись приёма по согласию пациента",
    openapi_extra=AUDIO_BODY,
)
async def visit_voice(
    visit_id: Identifier, request: Request, ctx: DoctorVisit, client: MyDoc, key: IdempotencyKey
) -> v.AudioReceipt:
    length = request.headers.get("content-length")
    return await service(client, ctx).upload(visit_id, False, request.stream(), length, key)


@router.get(
    "/doctor/visits/{visit_id}/voice/audio/{audio_id}",
    summary="Прослушать запись приёма",
    response_class=Response,
    responses=AUDIO_RESPONSE,
)
async def visit_audio(
    visit_id: Identifier, audio_id: Identifier, ctx: DoctorVisit, client: MyDoc
) -> Response:
    return audio(*await service(client, ctx).download(visit_id, False, audio_id))


@router.post("/doctor/visits/{visit_id}/voice/draft", summary="Черновик протокола по расшифровке")
async def create_draft(
    visit_id: Identifier,
    body: v.DraftRequest,
    ctx: DoctorVisit,
    client: MyDoc,
    key: IdempotencyKey,
    provider: Annotated[LLMProvider | None, Depends(voice_provider)],
    transcriber: Annotated[Transcriber | None, Depends(voice_transcriber)],
) -> v.Draft:
    return await service(client, ctx, provider, transcriber).create_draft(visit_id, body, key)


@router.get("/doctor/visits/{visit_id}/voice/draft", summary="Текущий черновик с источниками")
async def get_draft(visit_id: Identifier, ctx: DoctorVisit, client: MyDoc) -> v.Draft:
    return await service(client, ctx).draft(visit_id)


@router.post(
    "/doctor/visits/{visit_id}/voice/draft/review",
    summary="Проверить поля и сохранить протокол без публикации",
)
async def review_draft(
    visit_id: Identifier, body: v.ReviewDraft, ctx: DoctorVisit, client: MyDoc, key: IdempotencyKey
) -> v.Draft:
    return await service(client, ctx).review(visit_id, body, key)


for role in ("patient", "doctor"):
    router.include_router(
        shared, prefix=f"/{role}", dependencies=[Depends(require_role(role, "messages"))]
    )


@router.post(
    "/patient/visits/{visit_id}/support/transcription",
    operation_id="transcribeExplanation",
    summary="Расшифровать ответ пациента для проверки без отправки врачу",
    openapi_extra=AUDIO_BODY,
)
async def transcribe_explanation(
    visit_id: str,
    request: Request,
    ctx: PatientVisit,
    client: MyDoc,
    transcriber: Annotated[Transcriber | None, Depends(voice_transcriber)],
    consent: bool,
    language: Literal["ru", "kk"],
) -> str:
    if not consent or not get_settings().allow_external_medical_ai:
        raise ExternalProcessingDenied
    if "care" not in ctx.features:
        raise AccessDeniedError
    await client.visit_support(ctx, visit_id)
    if transcriber is None:
        raise AIUnavailable
    media, data = await read_audio(request.stream(), request.headers.get("content-length"))
    segments = await transcriber.transcribe(media, data, language)
    text = " ".join(s.text.strip() for s in segments if s.text.strip())
    if not text:
        raise EmptyTranscript
    if len(text) > 4000:
        raise MyDocValidationError
    return text
