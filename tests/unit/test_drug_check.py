"""Сценарии сканера на вымышленной карточке и ответе OCR. Без модели и сети."""

from datetime import date

import pytest
from pydantic import ValidationError

from app.ai.providers.fake import ScriptedProvider
from app.api.routes.drug import drug_provider
from app.domain.drug_check import DrugCard, Scan, Unreadable, compare
from app.integrations.mydoc.fake.care_store import seed_drug
from app.main import app
from app.services.drug import describe
from tests.unit import test_follow_up as follow_up
from tests.unit.test_clinic_care import REVISION, confirmed, publish
from tests.unit.test_clinics import ARAI_NORTH
from tests.unit.test_uploads import JPG, LIMIT, PNG

api, doctor, mis = follow_up.api, follow_up.doctor, follow_up.mis
DAY = date(2026, 12, 17)
CARD = DrugCard(
    inn="Амлодипин",
    strength="5,0 mg",
    form="таблетки",
    regimen="1 таблетка утром",
    duration_days=30,
    allowed_brands=["Норваск"],
)
READ = {
    "brand": "Амлодипин",
    "inn": "амлодипин",
    "strength": "5 мг",
    "form": "Таблетки",
    "release": None,
    "other_active": [],
    "expiry": "10.2090",
}
CERTAIN = dict.fromkeys(READ, 0.95)
PATH = "patient/prescriptions/task-aliya-drug/scan"
PHOTO = {"photo": ("photo.png", PNG, "image/png")}


def scan(**fields):
    return Scan.model_validate(READ | {"confidence": CERTAIN} | fields)


@pytest.mark.parametrize(
    ("fields", "verdict", "reasons"),
    [
        ({}, "match", []),
        ({"inn": None, "brand": "НОРВАСК"}, "match", []),
        ({"inn": None}, "clarify", ["unknown_brand"]),
        ({"inn": "другое"}, "mismatch", ["inn"]),
        ({"strength": "10 мг"}, "clarify", ["strength"]),
        ({"form": "порошок"}, "clarify", ["form"]),
        ({"release": "пролонгированное"}, "clarify", ["release"]),
        ({"other_active": ["B"]}, "clarify", ["other_active"]),
        ({"expiry": "10.2026"}, "clarify", ["expired"]),
        ({"expiry": "12.2026"}, "clarify", ["course"]),
        ({"expiry": "01.2027"}, "clarify", ["uncertain_month"]),
        ({"expiry": None}, "clarify", ["unreadable_expiry"]),
        ({"expiry": "13.2030"}, "clarify", ["unreadable_expiry"]),
        ({"form": None}, "clarify", ["unreadable_form"]),
        ({"strength": "0.5 г", "other_active": ["B"]}, "clarify", ["strength", "other_active"]),
    ],
)
def test_compare(fields, verdict, reasons):
    assert CARD.strength == "5 мг"
    result = compare(CARD, scan(**fields), DAY)
    assert result.verdict == verdict
    assert result.reasons == reasons


def test_restricted_brands_and_confidence():
    restricted = CARD.model_copy(update={"generic_ok": False})
    assert compare(restricted, scan(), DAY).reasons == ["brand"]
    assert compare(CARD, scan(confidence=CERTAIN | {"inn": 0.7}), DAY).verdict == "match"
    for field in ("inn", "strength"):
        with pytest.raises(Unreadable):
            compare(CARD, scan(confidence=CERTAIN | {field: 0.69}, brand="Норваск"), DAY)
    for field in ("form", "release", "other_active", "expiry", "brand"):
        out = describe(CARD, scan(confidence=CERTAIN | {field: 0.1}), DAY, "Дана", "ru")
        assert out.verdict == "clarify"
        assert getattr(out.recognized, field) is None
    with pytest.raises(ValidationError):
        scan(confidence=CERTAIN | {"form": 1.1})
    with pytest.raises(ValidationError):
        scan(verdict="match")


@pytest.fixture
def provider(mis, monkeypatch):
    seed_drug(mis)
    model = ScriptedProvider(summary=scan().model_dump())
    monkeypatch.setitem(app.dependency_overrides, drug_provider, lambda: model)
    return model


def test_scan_permissions_and_no_upload(api, doctor, mis, provider):
    before = api.get("patient/documents").json()
    assert api.post(PATH, files=PHOTO, headers=doctor).status_code == 403
    assert api.post(PATH, files=PHOTO, headers=ARAI_NORTH).status_code == 403
    assert api.post(PATH.replace("drug", "lab"), files=PHOTO).status_code == 404
    other = api.post(
        "auth/patient/login", json={"phone": "+77000000002", "password": "dana-demo"}
    ).json()["tokens"]["access_token"]
    assert (
        api.post(PATH, files=PHOTO, headers={"Authorization": "Bearer " + other}).status_code == 403
    )
    assert not provider.requests
    answer = api.post(PATH, files=PHOTO, data={"language": "kk"})
    assert answer.status_code == 200, answer.text
    assert answer.json()["verdict"] == "match" and "сәйкес" in answer.json()["message"]
    assert answer.headers["Cache-Control"] == "no-store"
    assert api.get("patient/documents").json() == before
    assert len(provider.requests) == 1
    assert provider.requests[0]["input"][0]["content"][0]["type"] == "input_image"
    mis.drug_scan_branches = []
    assert api.post(PATH, files=PHOTO).status_code == 403
    assert not any(row["drug"] for row in api.get("patient/tasks").json())


def test_reading_and_limits(api, provider):
    assert api.post(PATH, files={"photo": ("x", b"x", "image/jpeg")}).status_code == 422
    assert api.post(PATH, files={"photo": ("x", bytes(LIMIT + 1), "image/jpeg")}).status_code == 413
    assert api.post(PATH, files=PHOTO, data={"extra": "x"}).status_code == 422
    assert not provider.requests
    provider.summary = scan(confidence=CERTAIN | {"inn": 0.3}).model_dump()
    assert api.post(PATH, files=PHOTO).status_code == 422
    provider.summary = scan(strength="10mg").model_dump()
    for _ in range(6):
        result = api.post(PATH, files={"photo": ("x.jpg", JPG, "image/jpeg")}).json()
        assert "10 мг" in result["reasons"][0] and "5 мг" in result["reasons"][0]
    assert api.post(PATH, files=PHOTO).status_code == 429


def test_draft_and_publish(api, doctor, provider):
    parse = "doctor/prescriptions/parse-drug"
    provider.summary = CARD.model_dump()
    body = {"text": "Амлодипин 5 мг"}
    assert api.post(parse, json=body).status_code == 403
    draft = {"text": body["text"] + " +77000000000 info@example.org"}
    assert api.post(parse, json=draft, headers=doctor).json() == provider.summary
    sent = provider.requests[-1]["input"][0]["content"][0]["text"]
    assert body["text"] in sent and "77000000000" not in sent and "example.org" not in sent
    task = "task-aliya-drug"
    proposal = REVISION | {"prescription": body["text"], "drug": provider.summary}
    data = confirmed(api, doctor, task, proposal)
    publish(
        api, doctor, data | {"drug": CARD.model_dump() | {"strength": "10 мг"}}, task, status=409
    )
    receipt = publish(api, doctor, data, task)
    assert api.post(PATH, files=PHOTO).status_code == 409
    rows = api.get("patient/tasks").json()
    assert next(r for r in rows if r["id"] == receipt["task_id"])["drug"] == provider.summary


def test_provider_unavailable(api, mis, monkeypatch):
    seed_drug(mis)
    monkeypatch.setitem(app.dependency_overrides, drug_provider, lambda: None)
    assert api.post(PATH, files=PHOTO).status_code == 503


@pytest.mark.parametrize(
    "phrase", ["Можно принимать", "Это аналог", "Безопасно", "Қауіпсіз", "Қабылдауға болады"]
)
def test_ocr_rejects_claims_even_in_recognized_fields(api, provider, phrase):
    provider.summary = scan(brand=phrase).model_dump()
    result = api.post(PATH, files=PHOTO)
    assert result.status_code == 422 and phrase not in result.text
