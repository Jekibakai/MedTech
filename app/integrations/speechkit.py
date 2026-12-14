"""Yandex SpeechKit REST v3, регион Казахстан. Только озвучка проверенного ответа."""

import asyncio
import base64
import json
from dataclasses import dataclass, field
from textwrap import wrap

import httpx

from app.services.voice import AIUnavailable

ENDPOINT = "https://tts.api.ml.yandexcloud.kz/tts/v3/utteranceSynthesis"


@dataclass(frozen=True)
class SpeechKit:
    api_key: str = field(repr=False)
    voice: str = "saule"
    transport: httpx.AsyncBaseTransport | None = None

    async def synthesize(self, text: str, language: str) -> bytes:
        voice = self.voice.removesuffix("_ru")
        if language == "ru" and voice in {"zhanar", "saule"}:
            voice += "_ru"
        try:
            async with httpx.AsyncClient(timeout=5.0, transport=self.transport) as http:
                # REST v3 принимает до 250 символов. Сохраняем порядок фрагментов.
                parts = await asyncio.gather(
                    *(
                        self._part(http, part, voice)
                        for part in wrap(
                            text, width=250, replace_whitespace=False, drop_whitespace=False
                        )
                    )
                )
        except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
            # Ошибки провайдера могут содержать исходную фразу.
            raise AIUnavailable from None
        if not parts or not all(parts):
            raise AIUnavailable
        return b"".join(parts)

    async def _part(self, http: httpx.AsyncClient, text: str, voice: str) -> bytes:
        response = await http.post(
            ENDPOINT,
            headers={"Authorization": f"Api-Key {self.api_key}"},
            json={
                "text": text,
                "hints": [{"voice": voice}],
                "outputAudioSpec": {"containerAudio": {"containerAudioType": "MP3"}},
            },
        )
        response.raise_for_status()
        audio = bytearray()
        for line in response.iter_lines():
            if line.strip():
                message = json.loads(line)
                chunk = message.get("result", message)["audioChunk"]["data"]
                audio.extend(base64.b64decode(chunk, validate=True))
        return bytes(audio)
