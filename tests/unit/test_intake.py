"""6.4: Алия отправляет анкету к визиту, Дана видит анкету и сводку в подготовке."""

import asyncio
import logging

import pytest

from app.ai.providers.fake import ScriptedProvider
from app.api.routes import intake as routes
from app.core.config import Settings
from app.domain.intake import IntakeInput
from app.integrations.mydoc.models import RequestContext
from app.services.intake import IntakeService
from tests.unit import test_follow_up as follow_up
from tests.unit.test_clinics import ARAI_NORTH, SAMAL
from tests.unit.test_follow_up import VISIT, key, send, upload

# Общие фикстуры сопровождения: отдельная демо-МИС и сессии пациента и врача.
api, doctor, mis = follow_up.api, follow_up.doctor, follow_up.mis

UPCOMING = "visit-s-arai-1219-1000"  # Алия у Даны, «Арай», Центральный филиал
PATIENT = f"patient/visits/{UPCOMING}/intake"
DOCTOR = f"doctor/visits/{UPCOMING}/intake"
COMPLAINT = "Неделю слабость и головокружение по утрам"
FORM = {
    "expected_version": 0,
    "goal": "Обсудить результаты анализов",
    "complaints": COMPLAINT,
    "no_allergies": True,
    "questions": "Нужно ли пересдать анализ?",
}


def get(api, path, headers=None, status=200):
    response = api.get(path, headers=headers)
    assert response.status_code == status, response.text
    return response.json()


def sections(intake):
    return [item["section"] for item in intake["summary"]["items"]]


def test_doctor_sees_only_what_patient_sent(api, doctor):
    empty = get(api, PATIENT)
    assert (empty["version"], empty["answers"], empty["summary"]) == (0, None, None)
    assert get(api, DOCTOR, doctor)["answers"] is None

    file_id = upload(api)
    sent = send(api, PATIENT, FORM | {"attachment_ids": [file_id]})
    assert sent["version"] == 1 and sent["submitted_at"]

    seen = get(api, DOCTOR, doctor)
    assert seen["answers"]["complaints"] == COMPLAINT
    summary = seen["summary"]
    assert summary["origin"] == "rules"
    assert summary["missing"] == ["medications"]
    assert sections(seen) == ["goal", "complaints", "allergies", "questions", "attachments"]
    allergies = next(i for i in summary["items"] if i["section"] == "allergies")
    assert allergies["stated_none"] and allergies["text"] == ""
    (attachment,) = seen["attachments"]
    assert attachment == {"document_id": file_id, "name": "Файл пациента", "available": True}
    # Из сводки врач открывает исходный файл.
    chart = f"doctor/patients/aliya/documents/{file_id}/download"
    assert api.get(chart, headers=doctor).status_code == 200


def test_repeat_and_versions(api, doctor):
    first = send(api, PATIENT, FORM, token="intake-1")
    assert send(api, PATIENT, FORM, token="intake-1") == first
    send(api, PATIENT, FORM | {"goal": "Другое"}, token="intake-1", status=422)
    # Анкету уже изменили — нужна свежая версия.
    send(api, PATIENT, FORM, status=409)
    second = send(api, PATIENT, FORM | {"expected_version": 1, "goal": "Повторный приём"})
    assert second["version"] == 2
    assert get(api, DOCTOR, doctor)["answers"]["goal"] == "Повторный приём"


def test_lost_response_does_not_duplicate(api, mis):
    mis.faults["save_intake"] = "lost_response"
    response = api.post(PATIENT, json=FORM, headers=key("lost"))
    assert response.status_code == 503
    mis.faults.clear()
    again = send(api, PATIENT, FORM, token="lost")
    assert again["version"] == 1 and get(api, PATIENT)["version"] == 1


def test_access(api, doctor, mis):
    assert api.get("patient/visits/visit-unknown/intake").status_code == 404
    assert api.get(PATIENT, headers=doctor).status_code == 403
    assert api.get(DOCTOR).status_code == 403
    send(api, f"doctor/visits/{UPCOMING}/intake", FORM, doctor, status=405)
    assert api.get(DOCTOR, headers=doctor | SAMAL).status_code == 403
    assert api.get(PATIENT, headers=SAMAL).status_code == 403
    assert api.get(PATIENT, headers={"Authorization": "Bearer expired"}).status_code == 401
    mis.grants["dana"]["doctor"]["arai-center"] = ("schedule",)
    assert api.get(DOCTOR, headers=doctor).status_code == 403


def test_attachments_must_be_own_uploads_of_this_clinic(api):
    foreign = upload(api, headers=SAMAL)
    for ids in ([foreign], ["upload-unknown"], ["protocol-" + VISIT]):
        send(api, PATIENT, FORM | {"attachment_ids": ids}, status=422)
    assert get(api, PATIENT)["version"] == 0


def test_file_of_other_branch_is_marked_for_doctor(api, doctor):
    north = upload(api, headers=ARAI_NORTH)
    send(api, PATIENT, FORM | {"attachment_ids": [north]})
    seen = get(api, DOCTOR, doctor)
    # Ни названия, ни идентификатора чужого филиала — только пометка.
    assert seen["attachments"] == [{"document_id": "hidden-1", "name": None, "available": False}]
    item = next(i for i in seen["summary"]["items"] if i["section"] == "attachments")
    assert item["document_id"] == "hidden-1" and item["text"] == ""
    assert seen["answers"]["attachment_ids"] == []
    assert north not in str(seen)
    # Пациент свои файлы видит.
    assert get(api, PATIENT)["attachments"][0]["document_id"] == north


def test_closed_visit(api):
    send(api, f"patient/visits/{VISIT}/intake", FORM, status=409)


@pytest.fixture
def model(monkeypatch):
    monkeypatch.setattr(routes, "get_settings", lambda: Settings(allow_external_medical_ai=True))
    fake = ScriptedProvider(
        summary={"items": [{"section": "goal", "text": "обсудить анализов результаты"}]}
    )
    built = []

    def factory():
        built.append(1)
        return fake

    monkeypatch.setattr(routes, "intake_provider", factory)
    fake.built = built
    return fake


def test_ai_only_with_consent(api, doctor, model, caplog):
    caplog.set_level(logging.DEBUG)
    send(api, PATIENT, FORM)
    # Без согласия модель даже не создаётся.
    assert model.requests == [] and model.built == []
    sent = send(api, PATIENT, FORM | {"expected_version": 1, "ai_consent": True})
    assert sent["summary"]["origin"] == "ai" and len(model.requests) == 1
    rephrased = [(i["section"], i["text"]) for i in sent["summary"]["items"] if i["rephrased"]]
    assert rephrased == [("goal", "обсудить анализов результаты")]
    assert get(api, DOCTOR, doctor)["summary"] == sent["summary"]
    assert COMPLAINT not in caplog.text


def test_ai_off_by_gateway_flag(api, model, monkeypatch):
    monkeypatch.setattr(routes, "get_settings", lambda: Settings(allow_external_medical_ai=False))
    sent = send(api, PATIENT, FORM | {"ai_consent": True})
    assert sent["summary"]["origin"] == "rules" and model.requests == [] and model.built == []


async def test_parallel_same_key_calls_model_once(mis):
    """Два одновременных запроса с одним ключом: модель вызвана один раз, версия одна."""
    gate = asyncio.Event()

    class Slow(ScriptedProvider):
        async def complete_json(self, **kwargs):
            await gate.wait()
            return await super().complete_json(**kwargs)

    provider = Slow(summary={"items": []})
    ctx = RequestContext(
        user_id="aliya",
        role="patient",
        clinic_id="arai",
        branch_id="arai-center",
        features=("visits", "documents"),
    )
    service = IntakeService(mis, ctx, lambda: provider)
    data = IntakeInput(**(FORM | {"ai_consent": True}))
    first = asyncio.create_task(service.submit(UPCOMING, data, "same"))
    second = asyncio.create_task(service.submit(UPCOMING, data, "same"))
    await asyncio.sleep(0)
    gate.set()
    one, two = await asyncio.gather(first, second)
    assert one == two and one.version == 1 and len(provider.requests) == 1
