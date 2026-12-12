"""Расшифровка Whisper через Groq. Вызывается только при разрешённой внешней обработке."""

from dataclasses import dataclass

import httpx

from app.domain.voice import Segment
from app.integrations.mydoc.client import MyDocError

EXTENSIONS = {"audio/mp4": "m4a", "audio/webm": "webm", "audio/wav": "wav"}


class TranscriptionUnavailable(MyDocError):
    code = "ai_unavailable"


@dataclass(frozen=True)
class WhisperTranscriber:
    api_key: str
    base_url: str
    model: str
    timeout_seconds: float = 60.0

    async def transcribe(self, media_type: str, data: bytes, language: str) -> list[Segment]:
        name = "audio." + EXTENSIONS.get(media_type, "bin")
        try:
            async with httpx.AsyncClient(timeout=self.timeout_seconds) as http:
                response = await http.post(
                    self.base_url.rstrip("/") + "/audio/transcriptions",
                    headers={"Authorization": f"Bearer {self.api_key}"},
                    files={"file": (name, data, media_type)},
                    data={
                        "model": self.model,
                        "language": language,
                        "response_format": "verbose_json",
                        "temperature": "0",
                    },
                )
                response.raise_for_status()
                payload = response.json()
        except (httpx.HTTPError, ValueError):
            # Текст ответа провайдера может содержать фрагменты разговора — не логируем его.
            raise TranscriptionUnavailable from None
        segments = []
        for item in payload.get("segments") or []:
            text = str(item.get("text", "")).strip()
            start, end = float(item.get("start", 0)), float(item.get("end", 0))
            if text and end > start:
                segments.append(Segment(start=start, end=end, text=text[:4000]))
        return segments
