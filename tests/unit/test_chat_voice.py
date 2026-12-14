"""Голосовой ввод в существующий чат и воспроизведение только проверенного ответа."""

import io
import json
import wave

import httpx
import pytest

from app.ai.providers.fake import Call, Say, ScriptedProvider
from app.api.routes.ai import chat_provider
from app.api.routes.chat_voice import speechkit, voice_transcriber
from app.domain.voice import Segment
from app.integrations.speechkit import SpeechKit
from app.main import app
from tests.unit import test_follow_up as follow_up
from tests.unit.ai.test_agent import SEARCH
from tests.unit.test_clinics import ARAI_NORTH, SLOT

api, doctor, mis = follow_up.api, follow_up.doctor, follow_up.mis


def audio(seconds=1):
    out = io.BytesIO()
    with wave.open(out, "wb") as stream:
        stream.setparams((1, 2, 8000, 0, "NONE", ""))
        stream.writeframes(bytes(16000 * seconds))
    return {"audio": ("speech.wav", out.getvalue(), "audio/wav")}


@pytest.mark.parametrize(
    ("language", "text"),
    [
        ("kk", "Ертең таңертең терапевтке жазылғым келеді"),
        ("ru", "Завтра утром к терапевту"),
    ],
)
def test_voice_to_offers_never_books(api, mis, monkeypatch, language, text):
    class Whisper:
        async def transcribe(self, media, data, hint):
            assert media == "audio/wav" and data.startswith(b"RIFF") and hint is None
            return [Segment(start=0, end=1, text=text)]

    calls = []

    def synth(req):
        data = json.loads(req.content)
        calls.append(data["text"])
        assert data["hints"] == [{"voice": "saule" if language == "kk" else "saule_ru"}]
        return httpx.Response(
            200,
            text='{"result":{"audioChunk":{"data":"YQ=="}}}\n'
            '{"result":{"audioChunk":{"data":"Yg=="}}}',
        )

    provider = ScriptedProvider(
        steps=[
            Call("find_free_slots", SEARCH),
            Call("prepare_booking", {"slot_id": SLOT}),
            Say("«Арай», 10:30, 12 000 ₸. Дана Омарова."),
        ]
    )
    overrides = app.dependency_overrides
    monkeypatch.setitem(overrides, voice_transcriber, Whisper)
    monkeypatch.setitem(overrides, chat_provider, lambda: provider)
    monkeypatch.setitem(
        overrides, speechkit, lambda: SpeechKit("fake", transport=httpx.MockTransport(synth))
    )
    before = list(mis.bookings)
    transcript = api.post("chat/transcribe", files=audio())
    assert transcript.json() == {"text": text, "language": language}
    assert transcript.headers["cache-control"] == "no-store"
    body = {"language": language, "messages": [{"sender_type": "patient", "text": text}]}
    reply = api.post("chat", headers={"X-Angime-Voice": "1"}, json=body).json()
    assert reply["offers"][0]["slot_id"] == SLOT and before == mis.bookings
    assert text not in repr(app.state.angime.current("arai", "arai-center", "aliya"))
    voice = {"language": language, "text": reply["reply"]}
    assert api.post("chat/speak", json=voice | {"text": "Другой ответ"}).status_code == 403
    assert api.post("chat/speak", json=voice, headers=ARAI_NORTH).status_code == 403
    assert not calls
    response = api.post("chat/speak", json=voice)
    assert response.content == b"ab" and calls == [reply["reply"]]
    assert response.headers["content-type"] == "audio/mpeg"
    assert response.headers["cache-control"] == "no-store"
    assert not app.state.chat_voice.fixed_audio


def test_voice_limits_and_permissions(api, doctor, monkeypatch, mis):
    class Empty:
        async def transcribe(self, media, data, hint):
            return []

    monkeypatch.setitem(app.dependency_overrides, voice_transcriber, Empty)
    assert api.post("chat/transcribe", files=audio(), headers=doctor).status_code == 403
    assert api.post("chat/transcribe", files=audio(31)).status_code == 413
    huge = {"audio": ("test.wav", bytes(5 * 1024 * 1024 + 1), "audio/wav")}
    assert api.post("chat/transcribe", files=huge).status_code == 413
    for _ in range(18):
        assert api.post("chat/transcribe", files=audio()).status_code == 422
    assert api.post("chat/transcribe", files=audio()).status_code == 429
    mis.voice_angime_branches = []
    assert api.post("chat/transcribe", files=audio()).status_code == 403


def test_requested_staff_and_missing_providers(api, monkeypatch):
    assert api.post("chat/transcribe", files=audio()).status_code == 503
    body = {
        "language": "ru",
        "messages": [{"sender_type": "patient", "text": "Позовите администратора"}],
    }
    reply = api.post("chat", headers={"X-Angime-Voice": "1"}, json=body).json()
    assert reply["handoff_reason"] == "patient_request"
    assert app.state.angime.current("arai", "arai-center", "aliya").waiting
    voice = {"language": "ru", "text": reply["reply"]}
    assert api.post("chat/speak", json=voice).status_code == 503
    monkeypatch.setitem(app.dependency_overrides, speechkit, lambda: None)
    for _ in range(19):
        assert api.post("chat/speak", json=voice).status_code == 503
    assert api.post("chat/speak", json=voice).status_code == 429
