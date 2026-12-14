"""Голосовой ввод и воспроизведение последнего ответа Angime."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from app.ai.context import MAX_MESSAGE_CHARS, detect_language
from app.ai.prompts import HANDOFF_REPLY
from app.api.dependencies import require_role
from app.api.routes.voice import voice_transcriber
from app.core.config import get_settings
from app.integrations.mydoc.client import AccessDeniedError
from app.integrations.mydoc.models import RequestContext
from app.integrations.openai_tts import OpenAISpeech
from app.integrations.speechkit import SpeechKit
from app.services.angime import REVIEW_REPLY, STAFF_REPLY
from app.services.chat_voice import MAX_BYTES, VoiceTooLong, validate_recording, voice_state
from app.services.multipart import read_media, throttle
from app.services.uploads import FileTooLarge
from app.services.voice import AIUnavailable, EmptyTranscript, Transcriber

router = APIRouter(tags=["Чат"])
Language = Literal["ru", "kk"]
FIXED = {*HANDOFF_REPLY.values(), *STAFF_REPLY.values(), *REVIEW_REPLY.values()}
MULTIPART = {
    "requestBody": {
        "required": True,
        "content": {
            "multipart/form-data": {
                "schema": {
                    "type": "object",
                    "required": ["audio"],
                    "properties": {
                        "audio": {"type": "string", "format": "binary"},
                        "language": {"type": "string", "enum": ["ru", "kk"]},
                    },
                }
            }
        },
    }
}


class ChatTranscript(BaseModel):
    text: str
    language: Language


class SpeakRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1, max_length=1000)
    language: Language


async def voice_context(
    request: Request,
    ctx: Annotated[RequestContext, Depends(require_role("patient", "voice_angime"))],
) -> RequestContext:
    if "chat" not in ctx.features:
        raise AccessDeniedError
    throttle(request, ctx.user_id, request.url.path, 20)
    return ctx


VoiceContext = Annotated[RequestContext, Depends(voice_context)]


def synthesizer() -> OpenAISpeech | SpeechKit | None:
    settings = get_settings()
    if settings.tts_provider == "openai":
        # Ключ произвольного OpenAI-совместимого прокси не отправляем в OpenAI.
        origin = (settings.llm_base_url or "").rstrip("/")
        if settings.llm_api_key and origin in ("", "https://api.openai.com/v1"):
            return OpenAISpeech(settings.llm_api_key.get_secret_value())
        return None
    if settings.tts_provider != "speechkit" or not settings.yandex_tts_api_key:
        return None
    return SpeechKit(settings.yandex_tts_api_key.get_secret_value(), settings.yandex_tts_voice)


@router.post(
    "/chat/transcribe",
    operation_id="chatTranscribe",
    summary="Расшифровать голосовой запрос Angime до 30 секунд и 5 МиБ",
    openapi_extra=MULTIPART,
)
async def transcribe(
    request: Request,
    response: Response,
    ctx: VoiceContext,
    transcriber: Annotated[Transcriber | None, Depends(voice_transcriber)],
) -> ChatTranscript:
    try:
        data, _, language = await read_media(request, "audio", MAX_BYTES)
    except FileTooLarge:
        raise VoiceTooLong from None
    if transcriber is None:
        raise AIUnavailable
    media = await validate_recording(data)
    segments = await transcriber.transcribe(media, data, language)
    text = " ".join(s.text.strip() for s in segments if s.text.strip())
    if not text or len(text) > MAX_MESSAGE_CHARS:
        raise EmptyTranscript
    detected = detect_language(text, ("kk", "ru") if language == "kk" else ("ru", "kk"))
    response.headers["Cache-Control"] = "no-store"
    return ChatTranscript(text=text, language=detected)


@router.post(
    "/chat/speak",
    operation_id="chatSpeak",
    summary="Озвучить последний ответ Angime",
    response_class=Response,
    responses={
        200: {"content": {"audio/mpeg": {"schema": {"type": "string", "format": "binary"}}}}
    },
)
async def speak(
    request: Request,
    body: SpeakRequest,
    ctx: VoiceContext,
    tts: Annotated[OpenAISpeech | SpeechKit | None, Depends(synthesizer)],
) -> Response:
    state = voice_state(request.app.state)
    state.verify(ctx, body.language, body.text)
    if tts is None:
        raise AIUnavailable
    key = type(tts).__name__, tts.voice, body.language, body.text
    audio = state.fixed_audio.get(key)
    if not audio:
        audio = await tts.synthesize(body.text, body.language)
        if body.text in FIXED:
            state.fixed_audio[key] = audio
    return Response(audio, media_type="audio/mpeg", headers={"Cache-Control": "no-store"})
