"""Сквозные проверки согласия, состава передачи и ответа консультанта."""

import pytest

from tests.unit import test_follow_up as follow_up
from tests.unit.test_clinics import SAMAL
from tests.unit.test_follow_up import VISIT, send, upload

api, mis, doctor = follow_up.api, follow_up.mis, follow_up.doctor

BASE = "opinions"
DOC = f"study-{VISIT}"
REQUEST = dict(
    visit_id=VISIT,
    specialist_id="mira",
    question="Нужна очная консультация?",
    payer="patient",
    document_ids=[DOC],
)


@pytest.fixture
def mira(api):
    result = api.post("auth/doctor/login", json={"phone": "+77000000050", "password": "mira-demo"})
    return {
        **SAMAL,
        "X-Role": "doctor",
        "Authorization": "Bearer " + result.json()["tokens"]["access_token"],
    }


def test_consent_and_answer(api, doctor, mira):
    (d,) = api.get("opinions/specialists", headers=doctor).json()
    op = send(api, BASE, REQUEST, doctor, token="one")
    assert op["specialist"] == d and op["patient_fee"] == d["fee"] == "7000"
    assert send(api, BASE, REQUEST, doctor, token="one") == op
    path = BASE + "/" + op["id"]
    file = path + "/files/" + DOC
    assert api.get(BASE, headers=mira).json() == []
    assert api.get(file, headers=mira).status_code == 403
    assert api.get(file, headers=doctor).status_code == 200
    assert api.get(file).status_code == 200
    assert api.get(BASE).json() == [op]
    assert api.get(BASE, headers=SAMAL).json() == []
    assert api.get("patient/cases/" + op["case_id"]).status_code == 200
    send(api, path + "/consent", dict(accept=True, accepted_fee="0"), status=409)
    consent = dict(accept=True, accepted_fee="7000")
    confirmed = send(api, path + "/consent", consent, token="pay")
    assert confirmed["due_at"] and confirmed["accepted_at"]
    assert send(api, path + "/consent", consent, token="pay") == confirmed
    (payment,) = api.get("patient/consultation-payments").json()
    assert payment["case_id"] == op["case_id"] and payment["amount"] == "7000"
    assert api.get(BASE, headers=mira).json() == [confirmed]
    assert (
        api.get(file, headers=mira).content
        == api.get("patient/documents/" + DOC + "/download").content
    )
    assert api.get(path + "/files/protocol-" + VISIT, headers=mira).status_code == 403
    assert api.get("doctor/patients/aliya/chart", headers=mira).status_code == 403
    more = dict(version=2, kind="more_data", text="Прикрепите выписку")
    send(api, path + "/answer", more, doctor, status=403)
    send(api, path + "/answer", more, mira)
    extra = upload(api)
    send(api, path + "/supplement", dict(version=3, text="Выписка", document_ids=[extra]))
    assert api.get(path + "/files/" + extra, headers=mira).status_code == 200
    result = send(
        api, path + "/answer", dict(version=4, kind="conclusion", text="Ответ кардиолога"), mira
    )
    assert result["notes"][-1]["text"] == "Ответ кардиолога"
    assert api.get(BASE, headers=doctor).json() == api.get(BASE).json() == [result]
    assert api.get(file, headers=mira).status_code == 403
    assert api.get(file, headers=doctor).status_code == 200
    assert api.get(file).status_code == 200


def test_decline_foreign_or_draft(api, doctor, mira):
    for doc in ["study-visit-past-s-samal-1216-1130", "protocol-visit-past-s-arai-1216-1500"]:
        send(api, BASE, dict(REQUEST, document_ids=[doc]), doctor, status=403)
    op = send(api, BASE, dict(REQUEST, payer="clinic"), doctor)
    assert op["patient_fee"] == "0"
    path = BASE + "/" + op["id"] + "/consent"
    send(api, path, dict(accept=False))
    send(api, path, dict(accept=True, accepted_fee="0"), status=409)
    assert not api.get(BASE, headers=mira).json()
