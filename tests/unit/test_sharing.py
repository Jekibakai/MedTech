"""Алия выдаёт доступ к одному файлу, включая межклинический сценарий."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import timedelta

import pytest

from app.api.routes import sharing as routes
from app.integrations.mydoc.fake import sharing
from tests.unit import test_follow_up as follow_up
from tests.unit.test_clinics import SAMAL
from tests.unit.test_digitization import POPPLER, SAMPLES
from tests.unit.test_follow_up import VISIT, key, send, upload
from tests.unit.test_uploads import PNG

api, mis, doctor = follow_up.api, follow_up.mis, follow_up.doctor
PATIENT = "patient/document-shares"
DOCTOR = "doctor/document-shares"
CLAIM = DOCTOR + "/claim"
ULTRASOUND = f"email-{VISIT}"
REQUEST = {"document_id": ULTRASOUND, "doctor_id": "mira", "branch_id": "samal-main"}


@pytest.fixture
def cardiologist(api):
    login = api.post("auth/doctor/login", json={"phone": "+77000000050", "password": "mira-demo"})
    token = login.json()["tokens"]["access_token"]
    return SAMAL | {"Authorization": "Bearer " + token, "X-Role": "doctor"}


def test_share_one_document_across_clinics_and_revoke(api, mis, doctor, cardiologist):
    recipients = api.get("patient/share-recipients").json()
    assert any(r["doctor_id"] == "mira" and r["clinic"] == "Самал" for r in recipients)
    issued = api.post(PATIENT, json=REQUEST, headers=key("create"))
    assert issued.headers["cache-control"] == "no-store"
    token, share = issued.json()["token"], issued.json()["share"]
    uid = share["id"]
    path = f"{DOCTOR}/{uid}/content"
    assert share["status"] == "pending" and share["name"] == "УЗИ из e-mail"
    assert "aliya" not in token and token not in api.get(PATIENT).text
    assert api.get(PATIENT, headers=SAMAL).json() == []
    assert api.get(DOCTOR, headers=cardiologist).json() == []
    assert api.get(path, headers=cardiologist).status_code == 403
    send(api, CLAIM, {"token": token}, doctor, status=403)
    send(api, CLAIM, {"token": token}, status=403)
    active = send(api, CLAIM, {"token": token}, cardiologist)
    assert active["status"] == "active" and active["claimed_at"] and not active["opened_at"]
    send(api, CLAIM, {"token": token}, cardiologist, status=403)
    assert api.get(DOCTOR, headers=cardiologist).json() == [active]
    assert api.get(DOCTOR, headers=doctor).json() == []
    assert api.get(path, headers=doctor).status_code == 403
    assert api.get(path + "?page=2", headers=cardiologist).status_code == 404
    assert api.get(PATIENT).json()[0]["opened_at"] is None
    response = api.get(path, headers=cardiologist)
    assert response.content == mis.media[ULTRASOUND].content
    assert response.headers["content-type"] == "image/png"
    assert response.headers["cache-control"] == "no-store"
    assert api.get(path, headers=cardiologist).content == response.content
    other = f"study-{VISIT}"
    for url in (
        f"{DOCTOR}/{other}/content",
        f"doctor/patients/aliya/documents/{other}/download",
        "doctor/patients/aliya/chart",
        f"patient/documents/{ULTRASOUND}/download",
    ):
        assert api.get(url, headers=cardiologist).status_code == 403
    (audit,) = api.get(PATIENT).json()
    assert audit["opened_at"] and audit["recipient"]["doctor_id"] == "mira"
    revoke = f"{PATIENT}/{uid}/revoke"
    send(api, revoke, headers=SAMAL, status=403)
    send(api, revoke, headers=doctor | {"X-Role": "patient"}, status=403)
    revoked = send(api, revoke)
    assert revoked["revoked_at"] and revoked["status"] == "revoked"
    assert send(api, revoke) == revoked
    assert api.get(path, headers=cardiologist).status_code == 403
    assert api.get(DOCTOR, headers=cardiologist).json() == []
    assert api.get(PATIENT).json() == [revoked]


@pytest.mark.parametrize("claimed", [True, False])
def test_expiration_uses_real_time_even_when_demo_schedule_is_fixed(
    api, cardiologist, monkeypatch, claimed
):
    start = sharing.now()
    monkeypatch.setattr(sharing, "now", lambda: start)
    result = send(api, PATIENT, REQUEST)
    body = {"token": result["token"]}
    uid = result["share"]["id"]
    if claimed:
        send(api, CLAIM, body, cardiologist)
    monkeypatch.setattr(sharing, "now", lambda: start + timedelta(minutes=30))
    send(api, CLAIM, body, cardiologist, status=403)
    assert api.get(f"{DOCTOR}/{uid}/content", headers=cardiologist).status_code == 403
    assert api.get(DOCTOR, headers=cardiologist).json() == []
    assert api.get(PATIENT).json()[0]["status"] == "expired"


def test_invalid_source_target_lifetime_and_duplicate_attempt(api, mis, doctor, cardiologist):
    send(api, PATIENT, REQUEST, headers=SAMAL, status=403)
    send(api, PATIENT, REQUEST, headers=doctor | {"X-Role": "patient"}, status=403)
    send(api, PATIENT, REQUEST | {"branch_id": "arai-center"}, status=403)
    send(api, PATIENT, REQUEST | {"minutes": 999999}, status=422)
    send(api, PATIENT, REQUEST | {"patient_id": "dana"}, status=422)
    mis.faults["create_share"] = "lost_response"
    send(api, PATIENT, REQUEST, token="once", status=503)
    mis.faults.clear()
    receipt = send(api, PATIENT, REQUEST, token="once")
    assert send(api, PATIENT, REQUEST, token="once") == receipt
    send(api, PATIENT, REQUEST | {"minutes": 60}, token="once", status=422)
    assert len(api.get(PATIENT).json()) == 1
    send(api, f"{PATIENT}/{receipt['share']['id']}/revoke")
    send(api, CLAIM, {"token": receipt["token"]}, cardiologist, status=403)
    send(api, PATIENT, REQUEST, token="once", status=409)


def test_concurrent_scan_and_recheck_current_permissions(api, mis, cardiologist):
    receipt = send(api, PATIENT, REQUEST)
    body = {"token": receipt["token"]}
    with ThreadPoolExecutor(2) as pool:
        scans = [pool.submit(api.post, CLAIM, json=body, headers=cardiologist) for _ in range(2)]
    assert sorted(call.result().status_code for call in scans) == [200, 403]
    path = f"{DOCTOR}/{receipt['share']['id']}/content"
    media = mis.media[ULTRASOUND]
    mis.media[ULTRASOUND] = replace(media, content=b"new version")
    assert api.get(path, headers=cardiologist).status_code == 403
    mis.media[ULTRASOUND] = media
    mis.grants["mira"]["doctor"]["samal-main"] = ("opinions",)
    assert api.get(path, headers=cardiologist).status_code == 403
    mis.grants["mira"]["doctor"]["samal-main"] = ("shared_documents",)
    mis.grants["aliya"]["patient"]["arai-center"] = ("visits",)
    assert api.get(path, headers=cardiologist).status_code == 403
    assert api.get(DOCTOR, headers=cardiologist).json() == []


def test_uploaded_file_and_revocation_while_rendering(api, mis, cardiologist, monkeypatch):
    receipt = send(api, PATIENT, REQUEST | {"document_id": upload(api, PNG)})
    share = send(api, CLAIM, {"token": receipt["token"]}, cardiologist)
    path = f"{DOCTOR}/{share['id']}/content"

    async def revoke_while_rendering(content, media, page):
        grant = mis.sharing.grants[share["id"]]
        grant.share = grant.share.model_copy(
            update={"status": "revoked", "revoked_at": sharing.now()}
        )
        return content, media

    monkeypatch.setattr(routes, "render_page", revoke_while_rendering)
    assert api.get(path, headers=cardiologist).status_code == 403
    assert api.get(PATIENT).json()[0]["opened_at"] is None


@pytest.mark.skipif(not POPPLER, reason="requires poppler-utils and util-linux")
def test_qr_from_digitized_history_rechecks_every_pdf_page(api, cardiologist):
    for name, pages in (("ultrasound-2024.pdf", 1), ("blood-2023.pdf", 2)):
        doc_id = upload(api, (SAMPLES / name).read_bytes())
        history = send(api, "patient/digitizations/" + doc_id)
        receipt = send(api, PATIENT, REQUEST | {"document_id": doc_id})
        assert receipt["share"]["name"] == history["name"]
        grant = send(api, CLAIM, {"token": receipt["token"]}, cardiologist)
        path = f"{DOCTOR}/{grant['id']}/content?page={pages}"
        preview = api.get(path, headers=cardiologist)
        assert preview.headers["x-page-count"] == str(pages)
        original = api.get(f"patient/digitizations/{doc_id}/pages/{pages}")
        assert preview.content == original.content and preview.content.startswith(b"\x89PNG")
        send(api, f"{PATIENT}/{grant['id']}/revoke")
        assert api.get(path, headers=cardiologist).status_code == 403


def test_pair_is_atomic_and_has_separate_open_times(api, cardiologist):
    second = upload(api, PNG)
    for invalid, status in ((ULTRASOUND, 422), ("unknown", 403)):
        send(api, PATIENT, REQUEST | {"second_document_id": invalid}, status=status)
    assert api.get(PATIENT).json() == []
    pair = send(api, PATIENT, REQUEST | {"second_document_id": second})
    grant = send(api, CLAIM, {"token": pair["token"]}, cardiologist)
    send(api, CLAIM, {"token": pair["token"]}, cardiologist, status=403)
    path = f"{DOCTOR}/{grant['id']}/content"
    assert api.get(path + "?index=2", headers=cardiologist).status_code == 422
    assert api.get(path + "?index=1", headers=cardiologist).status_code == 200
    audit = api.get(PATIENT).json()[0]
    assert audit["second"]["opened_at"] and not audit["opened_at"]
    assert api.get(path, headers=cardiologist).status_code == 200
    send(api, f"{PATIENT}/{grant['id']}/revoke")
    for index in (0, 1):
        assert api.get(f"{path}?index={index}", headers=cardiologist).status_code == 403
