"""Ограничения голосового чата. Аудио и расшифровки не попадают в хранилища."""

import asyncio
import io
import json
import math
import shutil
import subprocess
import wave
from dataclasses import dataclass, field
from hashlib import sha256
from time import monotonic

from app.integrations.mydoc.client import AccessDeniedError, MyDocError
from app.integrations.mydoc.models import RequestContext
from app.services.voice import AIUnavailable, EmptyTranscript, UnsupportedAudio, detect_audio

MAX_BYTES = 5 * 1024 * 1024
MAX_SECONDS = 30
MAX_PACKETS = 4000


class VoiceTooLong(MyDocError):
    code = "voice_too_long"


@dataclass
class VoiceState:
    # Пациент не может обойти лимит сменой филиала или отправить свой текст в синтез.
    replies: dict[tuple[str, str, str], tuple[float, bytes]] = field(default_factory=dict)
    fixed_audio: dict[tuple[str, str, str, str], bytes] = field(default_factory=dict)

    def allow(self, ctx: RequestContext, language: str, reply: str) -> None:
        now = monotonic()
        self.replies = {k: v for k, v in self.replies.items() if v[0] > now}
        self.replies[ctx.user_id, ctx.clinic_id, ctx.branch_id] = (
            now + 300,
            _digest(language, reply),
        )

    def verify(self, ctx: RequestContext, language: str, text: str) -> None:
        entry = self.replies.get((ctx.user_id, ctx.clinic_id, ctx.branch_id))
        if not entry or entry[0] <= monotonic() or entry[1] != _digest(language, text):
            raise AccessDeniedError


def voice_state(state) -> VoiceState:
    if not hasattr(state, "chat_voice"):
        state.chat_voice = VoiceState()
    return state.chat_voice


def _digest(language: str, text: str) -> bytes:
    return sha256((language + "\0" + text).encode()).digest()


def _duration(media: str, data: bytes) -> float:
    if media == "audio/wav":
        with wave.open(io.BytesIO(data)) as audio:
            frames = audio.getnframes()
            if (
                len(audio.readframes(frames))
                != frames * audio.getsampwidth() * audio.getnchannels()
            ):
                raise EmptyTranscript
            return frames / audio.getframerate()
    # У MediaRecorder WebM нет duration. Смотрим временные метки пакетов.
    # Доступ только к stdin. Не открываем файлы и ссылки из метаданных записи.
    executable = shutil.which("ffprobe")
    if not executable:
        raise AIUnavailable
    try:
        result = subprocess.run(  # noqa: S603
            [
                executable,
                "-loglevel",
                "quiet",
                "-protocol_whitelist",
                "pipe",
                "-f",
                "matroska" if media == "audio/webm" else "mov",
                "-read_intervals",
                f"%+#{MAX_PACKETS}",
                "-show_entries",
                "stream=codec_type,duration:packet=pts_time,duration_time",
                "-of",
                "json",
                "pipe:0",
            ],
            input=data,
            capture_output=True,
            timeout=3,
            check=True,
        )
    except (OSError, subprocess.TimeoutExpired):
        raise AIUnavailable from None
    info = json.loads(result.stdout)
    (stream,) = info["streams"]
    packets = info["packets"]
    if stream["codec_type"] != "audio":
        raise EmptyTranscript
    if len(packets) >= MAX_PACKETS:
        raise VoiceTooLong
    # MP4 без faststart может иметь только длительность потока на неперематываемом stdin.
    if media == "audio/mp4" and stream.get("duration"):
        return float(stream["duration"])
    return max(float(p["pts_time"]) + float(p.get("duration_time", 0)) for p in packets)


async def validate_recording(data: bytes) -> str:
    try:
        media = detect_audio(data[:16])
        length = await asyncio.to_thread(_duration, media, data)
    except (
        UnsupportedAudio,
        wave.Error,
        EOFError,
        ValueError,
        KeyError,
        ZeroDivisionError,
        subprocess.CalledProcessError,
    ):
        raise EmptyTranscript from None
    if not math.isfinite(length) or length <= 0:
        raise EmptyTranscript
    if length > MAX_SECONDS:
        raise VoiceTooLong
    return media
