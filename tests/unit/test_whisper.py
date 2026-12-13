"""6.1 · Whisper через Groq: запрос, отрывки, тишина и сбои — без сети."""

import json

import httpx
import pytest

from app.integrations.groq.whisper import TranscriptionUnavailable, WhisperTranscriber

AUDIO = b"\x00\x00\x00\x18ftypM4A " + b"\x00" * 32


def whisper(handler) -> WhisperTranscriber:
    return WhisperTranscriber(
        "test-key",
        "https://groq.test/openai/v1/",
        "whisper-large-v3",
        5.0,
        httpx.MockTransport(handler),
    )


async def test_sends_audio_and_keeps_spoken_segments():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"], seen["auth"] = str(request.url), request.headers["authorization"]
        seen["body"] = request.content
        return httpx.Response(
            200,
            json={
                "segments": [
                    {"start": 0.0, "end": 3.0, "text": " Голова болит ", "no_speech_prob": 0.01},
                    {
                        "start": 3.0,
                        "end": 9.0,
                        "text": "Продолжение следует...",
                        "no_speech_prob": 0.9,
                        "avg_logprob": -1.4,
                    },
                    {"start": 9.0, "end": 9.0, "text": "пусто"},
                    {"start": "x", "end": 1, "text": "сломано"},
                    {"start": 10.0, "end": 12.0, "text": "   "},
                    "not a segment",
                    {"start": 12.0, "end": 15.0, "text": "Үш күн", "avg_logprob": -0.2},
                ]
            },
        )

    segments = await whisper(handler).transcribe("audio/mp4", AUDIO, "kk")
    assert [(s.start, s.text) for s in segments] == [(0.0, "Голова болит"), (12.0, "Үш күн")]
    assert seen["url"] == "https://groq.test/openai/v1/audio/transcriptions"
    assert seen["auth"] == "Bearer test-key"
    assert b'filename="audio.m4a"' in seen["body"]
    for part in (b"whisper-large-v3", b"verbose_json", b'name="language"\r\n\r\nkk'):
        assert part in seen["body"]


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(401, json={"error": {"message": "bad key"}}),
        httpx.Response(200, content=b"not json"),
        httpx.Response(200, json=["not", "an", "object"]),
        httpx.Response(200, json={"segments": "text"}),
    ],
)
async def test_provider_errors_become_unavailable(response):
    with pytest.raises(TranscriptionUnavailable) as caught:
        await whisper(lambda _: response).transcribe("audio/wav", AUDIO, "ru")
    # Текст ответа провайдера (может содержать разговор) не цепляется к ошибке.
    assert caught.value.__cause__ is None


async def test_timeout_becomes_unavailable():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timeout", request=request)

    with pytest.raises(TranscriptionUnavailable):
        await whisper(handler).transcribe("audio/webm", AUDIO, "ru")


async def test_no_segments_means_empty_list():
    result = await whisper(lambda _: httpx.Response(200, content=json.dumps({}))).transcribe(
        "audio/wav", AUDIO, "ru"
    )
    assert result == []
