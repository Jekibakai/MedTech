"""Trace uploaded historical measurements back to the actual source page."""

from pathlib import Path
from shutil import which

import pytest
from fastapi.testclient import TestClient
from starlette.datastructures import State

from app.domain.digitization import extract_fields
from app.integrations.mydoc.fake import FakeMyDocClient
from app.main import app
from app.services.auth import Sessions
from app.services.digitization import _run
from tests.unit.test_clinics import ARAI, ARAI_NORTH, SAMAL, assert_error, login
from tests.unit.test_uploads import PNG, send

PATIENT = "patient/digitizations"
CHART = "doctor/patients/aliya/digitizations"
SAMPLES = Path(__file__).parents[2] / "output" / "pdf"
BLOOD = SAMPLES / "blood-2023.pdf"
POPPLER = all(which(tool) for tool in ("pdfinfo", "pdftotext", "pdftoppm", "prlimit"))
REVIEW = {
    "name": "Анализ крови",
    "study_date": "2023-06-07",
    "clinic": "Арай",
    "results": [{"label": "Гемоглобин", "value": "132", "unit": "г/л", "page": 1}],
}


@pytest.fixture
def mis(monkeypatch):
    client = FakeMyDocClient.with_visits()
    monkeypatch.setattr(app, "state", State({"mydoc": client, "sessions": Sessions()}))
    return client


@pytest.fixture
def patient(mis):
    with TestClient(app, base_url="http://testserver/api/v1/") as api:
        api.headers.update(login(api) | ARAI)
        yield api


def index(api, key, content, **headers):
    file = send(api, content, **{"Idempotency-Key": key}, **headers)
    assert file.status_code == 200
    response = api.post(f"{PATIENT}/{file.json()['id']}", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


@pytest.mark.skipif(not POPPLER, reason="requires poppler-utils and util-linux")
def test_jury_three_documents_and_source(patient):
    us = index(patient, "a", (SAMPLES / "ultrasound-2024.pdf").read_bytes())
    blood = index(patient, "b", BLOOD.read_bytes())
    discharge = index(patient, "c", (SAMPLES / "discharge-2025.pdf").read_bytes())
    assert patient.get(PATIENT).json() == [discharge, us, blood]
    assert blood["study_date"] == "2023-06-07"
    assert blood["clinic"] == "Арай" and blood["name"] == "Общий анализ крови"
    assert blood["results"][0] == {**REVIEW["results"][0], "page": 2}
    assert us["name"] == "УЗИ сердца" and discharge["name"] == "Выписка из медкарты"
    doctor = login(patient, "doctor")
    assert patient.get(CHART, headers=doctor).json() == [discharge, us, blood]
    doc_id = blood["document_id"]
    path = f"{CHART}/{doc_id}/pages"
    first = patient.get(f"{path}/1", headers=doctor)
    source = patient.get(f"{path}/2", headers=doctor)
    assert first.status_code == source.status_code == 200
    assert source.content != first.content and source.content.startswith(b"\x89PNG")
    assert source.headers["cache-control"] == "no-store"
    assert_error(patient.get(f"{path}/3", headers=doctor), 404, "not_found")
    original = patient.get(f"doctor/patients/aliya/documents/{doc_id}/download", headers=doctor)
    assert original.content == BLOOD.read_bytes()


@pytest.mark.skipif(not POPPLER or not which("tesseract"), reason="requires Poppler and OCR")
def test_camera_scan_requests_review(patient):
    if not {b"rus", b"kaz", b"eng"} <= set(_run(b"", "tesseract", "--list-langs").splitlines()):
        pytest.skip("requires Russian, Kazakh and English tessdata")
    blood = index(patient, "a", BLOOD.read_bytes())
    photo = patient.get(f"{PATIENT}/{blood['document_id']}/pages/2").content
    row = index(patient, "b", photo)
    assert row["results"][0] == REVIEW["results"][0]
    assert {"results", "study_date"} <= set(row["check"]) and not row["reviewed"]
    assert row["duplicate_of"] == blood["document_id"]


def test_missing_data_is_explicit_and_review_survives_retry(patient):
    draft = index(patient, "a", PNG)
    assert "unreadable" in draft["check"] and not draft["results"]
    doc_id = draft["document_id"]
    path = f"{PATIENT}/{doc_id}"
    page = f"{path}/pages/1"
    assert patient.get(page).content == PNG
    for body in (
        {**REVIEW, "study_date": "2023-02-29"},
        {**REVIEW, "study_date": "2099-01-02"},
        {**REVIEW, "clinic": " "},
        {**REVIEW, "results": [{**REVIEW["results"][0], "page": 2}]},
        {**REVIEW, "reviewed": True},
    ):
        assert_error(patient.patch(path, json=body), 422, "validation_error")
    confirmed = patient.patch(path, json=REVIEW)
    assert confirmed.status_code == 200
    saved = confirmed.json()
    assert saved["reviewed"] and not saved["check"] and saved["results"] == REVIEW["results"]
    assert patient.post(path).json() == saved
    assert patient.get(PATIENT).json() == [saved]
    assert patient.get(page).content == PNG


def test_duplicate_links_cannot_disclose_other_branches(patient, mis):
    north = index(patient, "n", PNG, **ARAI_NORTH)
    central = index(patient, "c", PNG)
    assert central["duplicate_of"] == north["document_id"]
    assert patient.get(PATIENT, headers=SAMAL).json() == []
    path = f"{PATIENT}/{north['document_id']}"
    assert_error(patient.patch(path, json=REVIEW, headers=SAMAL), 404, "not_found")
    assert_error(patient.get(path + "/pages/1", headers=SAMAL), 404, "not_found")
    doctor = login(patient, "doctor")
    visible = patient.get(CHART, headers=doctor).json()
    assert visible == [{**central, "duplicate_of": None}]
    assert_error(patient.patch(path, json=REVIEW, headers=doctor), 403, "access_denied")
    assert_error(
        patient.get(f"{CHART}/{north['document_id']}/pages/1", headers=doctor), 404, "not_found"
    )
    mis.grants["dana"]["doctor"]["arai-center"] = ("schedule",)
    assert_error(patient.get(CHART, headers=doctor), 403, "access_denied")
    assert_error(
        patient.get(f"{CHART}/{central['document_id']}/pages/1", headers=doctor),
        403,
        "access_denied",
    )


def test_conflicting_dates_stay_empty_and_birth_dates_are_excluded():
    text = "Дата рождения 01.01.1997\nКлиника «Арай»\nАнализ крови\n10.03.2023\nГлюкоза 4,7 ммоль/л"
    row = extract_fields("id", [text], 1, ocr=False, partial=False)
    assert str(row.study_date) == "2023-03-10" and not row.check
    assert row.results[0].unit == "ммоль/л" and row.results[0].value == "4,7"
    other = extract_fields("id", [text, "2024-03-10"], 2, ocr=False, partial=False)
    assert other.study_date is None and "study_date" in other.check
