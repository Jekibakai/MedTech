import asyncio
from base64 import b64decode

import pytest
from fastapi.testclient import TestClient
from starlette.datastructures import State

from app.integrations.mydoc.client import AccessDeniedError
from app.integrations.mydoc.fake import FakeMyDocClient
from app.integrations.mydoc.models import RequestContext
from app.main import app
from app.services.auth import Sessions
from app.services.uploads import UploadService
from tests.unit.test_clinics import ARAI, ARAI_NORTH, KEY, SAMAL, assert_error, login

URL = "patient/uploads"
STATUS = URL + "/status"
CHART = "doctor/patients/aliya/chart"
LIMIT = 10 * 1024 * 1024
PDF = b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\n%%EOF\n"
PNG = b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a4b8AAAAASUVORK5CYII="
)
JPG = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00" + bytes(12) + b"\xff\xd9"
HEIC = b"\x00\x00\x00\x18ftypmif1\x00\x00\x00\x00mif1heic\x00\x00\x00\x0cmeta" + bytes(4)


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


def send(api, body=PDF, **headers):
    return api.post(
        URL, headers=KEY | {"Content-Type": "application/octet-stream"} | headers, content=body
    )


@pytest.mark.parametrize(
    ("body", "media"),
    [(PDF, "application/pdf"), (JPG, "image/jpeg"), (PNG, "image/png"), (HEIC, "image/heic")],
)
def test_both_cabinets(patient, body, media):
    result = send(patient, body)
    assert result.status_code == 200
    doc = result.json()
    assert doc["kind"] == "upload" and doc["media_type"] == media and doc["visit_id"] is None
    assert (doc["clinic_id"], doc["branch_id"]) == ("arai", "arai-center")
    assert doc in patient.get("patient/documents", headers=ARAI_NORTH).json()
    assert doc not in patient.get("patient/documents", headers=SAMAL).json()
    doctor = login(patient, "doctor")
    assert doc in patient.get(CHART, headers=doctor).json()["documents"]
    for path, headers in [("patient", ARAI_NORTH), ("doctor/patients/aliya", doctor)]:
        download = patient.get(f"{path}/documents/{doc['id']}/download", headers=headers)
        if media == "image/heic":
            assert ".heic" in download.headers["content-disposition"]
        assert download.content == body
        assert download.headers["cache-control"] == "no-store"


def test_rights_rechecked(patient, mis):
    doc = send(patient).json()
    path = f"patient/documents/{doc['id']}/download"
    for other in [SAMAL, {"X-Clinic-Id": "unknown"}]:
        assert_error(patient.get(path, headers=other), 403, "access_denied")
        assert_error(send(patient, **other), 403, "access_denied")
    for other in [SAMAL, ARAI_NORTH]:
        assert_error(patient.get(STATUS, headers=KEY | other), 403, "access_denied")
    doctor = login(patient, "doctor")
    assert_error(send(patient, **doctor), 403, "access_denied")
    assert_error(patient.get(path, headers=doctor | {"X-Role": "patient"}), 403, "access_denied")
    mis.grants["dana"]["doctor"]["arai-center"] = ("schedule",)
    assert_error(patient.get(CHART, headers=doctor), 403, "access_denied")
    assert_error(
        patient.get(f"doctor/patients/aliya/documents/{doc['id']}/download", headers=doctor),
        403,
        "access_denied",
    )
    mis.grants["aliya"]["patient"]["arai-center"] = ("visits",)
    assert doc not in patient.get("patient/documents", headers=ARAI_NORTH).json()
    assert_error(patient.get(path, headers=ARAI_NORTH), 403, "access_denied")
    assert_error(send(patient), 403, "access_denied")
    assert_error(patient.get(STATUS, headers=KEY), 403, "access_denied")


def test_doctor_only_sees_own_branch(patient):
    north = send(patient, **ARAI_NORTH).json()
    assert north in patient.get("patient/documents").json()
    doctor = login(patient, "doctor")
    assert north not in patient.get(CHART, headers=doctor).json()["documents"]
    response = patient.get(
        f"doctor/patients/aliya/documents/{north['id']}/download", headers=doctor
    )
    assert response.status_code in {403, 404}


@pytest.mark.parametrize(
    "body",
    [
        b"",
        b"not a PDF",
        b"%PDF-1.7",
        PNG[:-5],
        JPG[:-2],
        HEIC.replace(b"heic", b"avif"),
        b"\x00\x00\x00\x18ftypheic",
    ],
)
def test_reject_invalid_content(patient, body):
    result = send(patient, body, **{"Content-Disposition": "attachment; filename=test.pdf"})
    assert_error(result, 415, "unsupported_file_type")
    assert_error(patient.get(STATUS, headers=KEY), 404, "not_found")


def test_actual_size_even_without_content_length(patient):
    body = PDF[:-6] + b" " * (LIMIT - len(PDF)) + PDF[-6:]
    assert_error(send(patient, body + b" "), 413, "file_too_large")
    assert_error(send(patient, iter([body, b" "])), 413, "file_too_large")
    assert_error(patient.get(STATUS, headers=KEY), 404, "not_found")
    assert send(patient, body).status_code == 200


def test_repeat_and_status(patient, mis):
    assert_error(patient.post(URL, content=PDF), 422, "validation_error")
    doc = send(patient).json()
    assert send(patient).json() == doc
    assert patient.get(STATUS, headers=KEY).json() == doc
    assert_error(send(patient, PDF + b"\n"), 422, "validation_error")
    assert mis.calls.count("upload_file") == 1
    assert patient.get("patient/documents").json().count(doc) == 1


@pytest.mark.parametrize("fault", ["failure", "timeout", "lost_response"])
def test_status_before_retry(patient, mis, fault):
    mis.faults["upload_file"] = fault
    assert_error(send(patient), 503, "mydoc_unavailable")
    mis.faults.clear()
    mis.faults["upload_status"] = "timeout"
    assert_error(send(patient), 503, "mydoc_unavailable")
    assert mis.calls.count("upload_file") == 1
    mis.faults.clear()
    status = patient.get(STATUS, headers=KEY)
    assert status.status_code == (200 if fault == "lost_response" else 404)
    mis.calls.clear()
    doc = send(patient).json()
    assert mis.calls[:2] == ["access", "upload_status"]
    if fault == "lost_response":
        assert doc == status.json() and "upload_file" not in mis.calls
    else:
        assert mis.calls[2] == "upload_file"
    assert patient.get("patient/documents").json().count(doc) == 1


async def test_stream_reaches_mis_before_last_chunk(mis):
    service = upload_service(mis)

    async def chunks():
        for byte in PDF[:-6]:
            yield bytes([byte])
        yield b" " * 512
        assert "upload_file" in mis.calls
        assert not mis.uploads
        yield PDF[-6:]

    doc = await service.upload("stream", chunks(), None)
    assert await mis.download_document(service.ctx, doc.id) == PDF[:-6] + b" " * 512 + PDF[-6:]


def upload_service(mis):
    return UploadService(
        mis, RequestContext("aliya", "patient", "arai", "arai-center", ("documents",))
    )


async def test_parallel_and_incomplete_uploads(mis):
    service = upload_service(mis)
    barrier = asyncio.Barrier(2)

    async def chunks():
        yield PDF[:-6] + b" " * 512
        await barrier.wait()
        yield PDF[-6:]

    async def interrupted():
        yield PDF[:-6] + b" " * 512
        raise ConnectionError

    with pytest.raises(ConnectionError):
        await service.upload("test", interrupted(), None)
    assert not mis.uploads
    async with asyncio.timeout(3):
        a, b = await asyncio.gather(*(service.upload("test", chunks(), None) for _ in range(2)))
    assert a == b and len(mis.uploads) == 1


async def test_access_revoked_during_upload(mis):
    async def chunks():
        yield PDF[:-6] + b" " * 512
        del mis.grants["aliya"]["patient"]["arai-center"]
        yield PDF[-6:]

    with pytest.raises(AccessDeniedError):
        await upload_service(mis).upload("test", chunks(), None)
    assert not mis.uploads
