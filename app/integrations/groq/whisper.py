"""Расшифровка Whisper через Groq. Вызывается только при разрешённой внешней обработке."""

from dataclasses import dataclass

import httpx

from app.domain.voice import Segment
from app.integrations.mydoc.client import MyDocError

# Порог тишины, как в эвристике самого Whisper: высокая вероятность «нет речи» и низкая уверенность.
NO_SPEECH, LOW_LOGPROB = 0.6, -1.0
EXTENSIONS = {"audio/mp4": "m4a", "audio/webm": "webm", "audio/wav": "wav"}


class TranscriptionUnavailable(MyDocError):
    code = "ai_unavailable"


@dataclass(frozen=True)
class WhisperTranscriber:
    api_key: str
    base_url: str
    model: str
    timeout_seconds: float = 60.0
    transport: httpx.AsyncBaseTransport | None = None

    async def transcribe(self, media_type: str, data: bytes, language: str | None) -> list[Segment]:
        name = "audio." + EXTENSIONS.get(media_type, "bin")
        try:
            async with httpx.AsyncClient(
                timeout=self.timeout_seconds, transport=self.transport
            ) as http:
                response = await http.post(
                    self.base_url.rstrip("/") + "/audio/transcriptions",
                    headers={"Authorization": f"Bearer {self.api_key}"},
                    files={"file": (name, data, media_type)},
                    data={
                        "model": self.model,
                        **({"language": language} if language else {}),
                        "response_format": "verbose_json",
                        "temperature": "0",
                    },
                )
                response.raise_for_status()
                payload = response.json()
        except (httpx.HTTPError, ValueError):
            # Текст ответа провайдера может содержать фрагменты разговора — не логируем его.
            raise TranscriptionUnavailable from None
        items = payload.get("segments") if isinstance(payload, dict) else False
        if not isinstance(items, list | None):
            raise TranscriptionUnavailable
        return [s for item in items or [] if isinstance(item, dict) and (s := _segment(item))]


def _segment(item: dict) -> Segment | None:
    """Отрывок ответа Whisper. Тишину (Whisper на ней сочиняет фразы) отбрасываем."""
    try:
        start, end = float(item.get("start", 0)), float(item.get("end", 0))
        silent = float(item.get("no_speech_prob", 0)) > NO_SPEECH and (
            float(item.get("avg_logprob", 0)) < LOW_LOGPROB
        )
    except (TypeError, ValueError):
        return None
    text = str(item.get("text", "")).strip()
    if silent or not text or not 0 <= start < end <= 86400:
        return None
    return Segment(start=start, end=end, text=text[:4000])
