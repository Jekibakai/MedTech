"""Помощник по переписке (8.4): подсказки без отправки, ИИ только по разрешению."""

import pytest

from app.ai.providers.fake import ScriptedProvider
from app.api.routes import assist as routes
from app.api.routes.voice import voice_provider, voice_transcriber
from app.core.config import Settings
from app.domain.voice import Segment
from app.main import app
from tests.unit import test_follow_up as follow_up
from tests.unit.test_follow_up import SUBMIT, VISIT, send, upload
from tests.unit.test_voice import M4A, put

# Общие фикстуры сопровождения: отдельная демо-МИС и сессии пациента и врача.
api, doctor, mis = follow_up.api, follow_up.doctor, follow_up.mis
CONSENT = f"patient/visits/{VISIT}/voice/consent"
NONE = {"recording": False, "store_audio": False, "transcript": False}


@pytest.fixture
def case(api):
    report = send(api, SUBMIT, {"document_id": upload(api)})
    send(
        api,
        f"patient/cases/{report['case_id']}/messages",
        {"text": "Сдала анализ 18 декабря в другой лаборатории. Подойдёт ли этот результат?"},
    )
    return report["case_id"]


@pytest.fixture
def provider(monkeypatch, api):
    monkeypatch.setattr(routes, "get_settings", lambda: Settings(allow_external_medical_ai=True))
    send(api, CONSENT, NONE | {"external": True})
    fake = ScriptedProvider()
    app.dependency_overrides[voice_provider] = lambda: fake
    yield fake
    app.dependency_overrides.clear()


def assist(api, case, body, headers=None, role="doctor", status=200):
    response = api.post(f"{role}/cases/{case}/assist", json=body, headers=headers)
    assert response.status_code == status, response.text
    return response.json()


def test_summary_and_draft_are_doctor_only_and_change_nothing(api, doctor, case):
    before = api.get(f"doctor/cases/{case}/messages", headers=doctor).json()
    summary = assist(api, case, {"action": "summary"}, doctor)
    assert not summary["machine"] and summary["sources"] == [1, 2]
    assert "Контрольный анализ крови." in summary["text"] and "прислан результат" in summary["text"]
    draft = assist(api, case, {"action": "draft"}, doctor)
    assert "Контрольный анализ крови." in draft["text"] and not draft["machine"]
    assert api.get(f"doctor/cases/{case}/messages", headers=doctor).json() == before
    assist(api, case, {"action": "summary"}, role="patient", status=403)
    assist(api, case, {"action": "draft"}, role="patient", status=403)


def test_draft_follows_doctor_decision(api, doctor, case):
    (review,) = api.get("doctor/reviews", headers=doctor).json()
    send(
        api,
        f"doctor/reviews/{review['reviews'][-1]['id']}/decision",
        {"decision": "accepted", "comment": "Результат подходит."},
        doctor,
    )
    draft = assist(api, case, {"action": "draft", "language": "kk"}, doctor)
    assert draft["text"] == "Нәтиже тексеріліп, қабылданды. Результат подходит."
    assert len(draft["sources"]) == 1


def test_ai_needs_flag_and_consent(api, doctor, case, monkeypatch):
    body = {"action": "summary", "use_ai": True}
    assert assist(api, case, body, doctor, status=403)["error"]["code"] == "external_ai_disabled"
    assist(api, case, {"action": "translate", "sequence": 2}, doctor, status=403)
    monkeypatch.setattr(routes, "get_settings", lambda: Settings(allow_external_medical_ai=True))
    # Флаг шлюза есть, согласия пациента на внешнюю обработку нет.
    assist(api, case, body, doctor, status=403)
    send(api, CONSENT, NONE | {"external": True})
    assist(api, case, body, doctor, status=503)  # ключа LLM нет — переписка доступна
    assert api.get(f"doctor/cases/{case}/messages", headers=doctor).status_code == 200


def test_ai_summary_must_cite_sources(api, doctor, case, provider):
    provider.summary = {
        "points": [
            {"text": "Пациентка сдала анализ 18 декабря в другой лаборатории", "sources": [2]}
        ]
    }
    good = assist(api, case, {"action": "summary", "use_ai": True}, doctor)
    assert good["machine"] and good["sources"] == [2] and good["text"].endswith("[2]")
    assert "<data>" in provider.requests[0]["input"][0]["content"]
    for bad in (
        {"points": [{"text": "Принимайте 500 мг", "sources": [2]}]},
        {"points": [{"text": "Сдала анализ", "sources": [99]}]},
        {"points": [{"text": "Сдала анализ", "sources": []}]},
    ):
        provider.summary = bad
        fallback = assist(api, case, {"action": "summary", "use_ai": True}, doctor)
        assert not fallback["machine"] and fallback["sources"] == [1, 2]


def test_ai_draft_cannot_invent_treatment(api, doctor, case, provider):
    provider.summary = {"text": "Сдайте Контрольный анализ крови. повторно.", "sources": [2]}
    good = assist(api, case, {"action": "draft", "use_ai": True}, doctor)
    assert good["machine"] and good["text"].startswith("Сдайте")
    provider.summary = {"text": "Принимайте ибупрофен 400 мг три дня.", "sources": [2]}
    fallback = assist(api, case, {"action": "draft", "use_ai": True}, doctor)
    assert not fallback["machine"] and "ибупрофен" not in fallback["text"]


def test_translation_keeps_numbers(api, doctor, case, provider):
    provider.summary = {
        "text": "Талдауды 18 желтоқсанда басқа зертханада тапсырдым. Бұл нәтиже жарай ма?",
        "sources": [],
    }
    result = assist(api, case, {"action": "translate", "language": "kk", "sequence": 2}, doctor)
    assert result["machine"] and result["sources"] == [2] and "18" in result["text"]
    provider.summary = {"text": "Талдауды 19 желтоқсанда тапсырдым.", "sources": []}
    assist(api, case, {"action": "translate", "sequence": 2}, doctor, status=503)
    assist(api, case, {"action": "translate", "sequence": 1}, doctor, status=409)  # нет текста


def test_voice_message_transcription(api, doctor, case, provider):
    receipt = put(api, f"patient/cases/{case}/voice", M4A)

    class Whisper:
        async def transcribe(self, media_type, data, language):
            assert (media_type, data) == ("audio/mp4", M4A)
            return [Segment(start=0, end=3, text="Можно сдать анализ в субботу?")]

    app.dependency_overrides[voice_transcriber] = Whisper
    body = {"action": "transcribe", "sequence": receipt["sequence"]}
    result = assist(api, case, body, doctor)
    assert result["machine"] and result["text"] == "Можно сдать анализ в субботу?"
    assert result["segments"][0]["end"] == 3
    assist(api, case, {"action": "transcribe", "sequence": 2}, doctor, status=409)


def test_topic_and_recipient_are_only_a_hint(api, case):
    result = assist(api, case, {"action": "classify"}, role="patient")
    assert (result["topic"], result["recipient"]) == ("result", "doctor")
    send(api, f"patient/cases/{case}/messages", {"text": "Как оплатить и перенести запись?"})
    paid = assist(api, case, {"action": "classify", "language": "kk"}, role="patient")
    assert paid["recipient"] == "admin" and paid["text"].startswith("Ұйымдастыру")
    assert not paid["machine"]
