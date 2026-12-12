import pytest
from fastapi.testclient import TestClient
from starlette.datastructures import State

from app.integrations.mydoc.client import AccessDeniedError
from app.integrations.mydoc.fake import FakeMyDocClient
from app.main import app
from app.services.auth import Sessions

PATIENT = {"phone": "+77000000001", "password": "aliya-demo"}
DOCTOR = {"phone": "+77000000002", "password": "dana-demo"}
ARAI = {"X-Clinic-Id": "arai", "X-Branch-Id": "arai-center"}
SAMAL = {"X-Clinic-Id": "samal", "X-Branch-Id": "samal-main"}


@pytest.fixture
def mis(monkeypatch):
    client = FakeMyDocClient.with_visits()
    monkeypatch.setattr(app, "state", State({"mydoc": client, "sessions": Sessions()}))
    return client


@pytest.fixture
def api(mis):
    with TestClient(app, base_url="http://testserver/api/v1/") as client:
        yield client


def assert_error(response, status, code):
    assert response.status_code == status
    error = response.json()["error"]
    assert error["code"] == code and error["message"]


def login(api, role="patient"):
    credentials = PATIENT if role == "patient" else DOCTOR
    response = api.post(f"auth/{role}/login", json=credentials)
    assert response.status_code == 200
    result = response.json()
    api.headers["Authorization"] = f"Bearer {result['tokens']['access_token']}"
    return result


def test_patient_login_switch_clinics(api):
    result = login(api)
    assert result["role_selection_required"] is False
    assert result["access"] == api.get("context").json()
    assert result["access"]["user_id"] == "aliya"
    assert [r["role"] for r in result["access"]["roles"]] == ["patient"]
    clinics = result["access"]["roles"][0]["clinics"]
    assert [c["name"] for c in clinics] == ["Арай", "Самал"]
    assert "booking" in clinics[0]["branches"][0]["features"]
    api.headers["X-Role"] = "patient"
    for choice in (ARAI, SAMAL):
        data = api.get("context/current", headers=choice).json()
        clinic_id = choice["X-Clinic-Id"]
        assert data["context"]["clinic_id"] == clinic_id
        assert {s["clinic_id"] for s in data["services"]} == {clinic_id}
        # Визиты пациента — по клинике, из всех её филиалов с доступом.
        assert {v["slot"]["clinic_id"] for v in data["visits"]} == {clinic_id}
    assert_error(
        api.get("context/current", headers={**ARAI, "X-Branch-Id": "samal-main"}),
        403,
        "access_denied",
    )
    assert_error(
        api.get("context/current", headers={**ARAI, "X-Role": "doctor"}), 403, "access_denied"
    )


@pytest.mark.parametrize(
    "role,credentials",
    [
        ("patient", {**PATIENT, "password": "неверно"}),
        ("doctor", {**DOCTOR, "password": "bad"}),
        ("doctor", PATIENT),
        ("patient", {**PATIENT, "phone": "+77000000000"}),
    ],
)
def test_invalid_credentials(api, role, credentials):
    response = api.post(f"auth/{role}/login", json=credentials)
    assert_error(response, 401, "invalid_credentials")
    assert credentials["password"] not in response.text


def test_invalid_body_does_not_echo_inputs(api):
    response = api.post(
        "auth/patient/login", json={"phone": "not-a-number", "password": PATIENT["password"]}
    )
    assert_error(response, 422, "validation_error")
    assert "not-a-number" not in response.text and PATIENT["password"] not in response.text


def test_doctor_role_selection_and_revocation(api, mis):
    result = login(api, "doctor")
    assert result["role_selection_required"] is True
    roles = {r["role"]: r["clinics"] for r in result["access"]["roles"]}
    assert set(roles) == {"patient", "doctor"}
    assert [c["id"] for c in roles["doctor"]] == ["arai"]
    assert_error(api.get("context/current", headers=ARAI), 422, "validation_error")
    api.headers["X-Role"] = "doctor"
    assert_error(api.get("context/current", headers=SAMAL), 403, "access_denied")
    data = api.get("context/current", headers=ARAI).json()
    assert data["context"]["user_id"] == "dana"
    assert data["visits"][0]["slot"]["doctor_id"] == "dana"
    mis.grants["dana"]["doctor"]["arai-center"] = ("chart",)
    assert api.get("context/current", headers=ARAI).json()["visits"] == []
    del mis.grants["dana"]["doctor"]
    assert_error(api.get("context/current", headers=ARAI), 403, "access_denied")
    api.headers["X-Role"] = "patient"
    assert api.get("context/current", headers=SAMAL).json()["visits"] == []


def request_code(api, capsys):
    result = api.post("auth/doctor/code/request", json={"phone": DOCTOR["phone"]})
    assert result.json() == {"expires_in": 180}
    output = capsys.readouterr().out
    assert DOCTOR["phone"] not in output
    code = app.state.mydoc.codes[DOCTOR["phone"]][0]
    assert code not in output
    return code


def test_doctor_code_shown_only_when_enabled(api, capsys):
    request_code(api, capsys)
    assert capsys.readouterr().err == ""
    app.state.mydoc.show_codes = True
    api.post("auth/doctor/code/request", json={"phone": DOCTOR["phone"]})
    captured = capsys.readouterr()
    code = app.state.mydoc.codes[DOCTOR["phone"]][0]
    assert f"Код врача для входа: {code}" in captured.err
    assert DOCTOR["phone"] not in captured.err + captured.out
    assert verify(api, code).status_code == 200


def verify(api, code, phone=DOCTOR["phone"]):
    return api.post("auth/doctor/code/verify", json={"phone": phone, "code": code})


def test_doctor_code_single_use(api, capsys):
    code = request_code(api, capsys)
    assert_error(verify(api, code, PATIENT["phone"]), 401, "invalid_credentials")
    wrong = f"{(int(code) + 1) % 1000000:06d}"
    assert_error(verify(api, wrong), 401, "invalid_credentials")
    result = verify(api, code).json()
    assert result["access"]["user_id"] == "dana" and result["role_selection_required"]
    assert_error(verify(api, code), 401, "invalid_credentials")


def test_doctor_code_expiry(api, capsys, monkeypatch):
    now = 0
    monkeypatch.setattr("app.integrations.mydoc.fake.client.monotonic", lambda: now)
    code = request_code(api, capsys)
    now = 180
    assert_error(verify(api, code), 401, "invalid_credentials")


def test_sessions_expire_rotate_logout(api):
    now = 0
    app.state.sessions = Sessions(clock=lambda: now)
    assert_error(api.get("context"), 401, "session_expired")
    tokens = login(api)["tokens"]
    now += tokens["expires_in"]
    assert_error(api.get("context"), 401, "session_expired")
    old = {"refresh_token": tokens["refresh_token"]}
    new = api.post("auth/refresh", json=old).json()
    assert_error(api.post("auth/refresh", json=old), 401, "session_expired")
    api.headers["Authorization"] = f"Bearer {new['access_token']}"
    assert api.get("context").status_code == 200
    assert api.post("auth/logout").status_code == 204
    assert_error(api.get("context"), 401, "session_expired")
    assert_error(
        api.post("auth/refresh", json={"refresh_token": new["refresh_token"]}),
        401,
        "session_expired",
    )


def test_refresh_expiry_and_invalidating_previous_access(api):
    now = 0
    app.state.sessions = Sessions(clock=lambda: now)
    tokens = login(api)["tokens"]
    new = api.post("auth/refresh", json={"refresh_token": tokens["refresh_token"]}).json()
    assert_error(api.get("context"), 401, "session_expired")
    now += new["refresh_expires_in"]
    assert_error(
        api.post("auth/refresh", json={"refresh_token": new["refresh_token"]}),
        401,
        "session_expired",
    )


def test_fail_closed_without_mis(api):
    login(api)
    app.state.mydoc = None
    assert_error(api.get("context"), 503, "mydoc_unavailable")
    assert_error(api.post("auth/patient/login", json=PATIENT), 503, "mydoc_unavailable")


async def test_revoked_patient_branch_is_hidden_in_booking_and_chat(mis):
    del mis.grants["aliya"]["patient"]["samal-main"]
    assert [c.id for c in await mis.patient_clinics("aliya")] == ["arai"]
    assert {b.slot.clinic_id for b in await mis.patient_bookings("aliya")} == {"arai"}
    with pytest.raises(AccessDeniedError):
        await mis.create_booking(
            patient_id="aliya", slot_id="s-samal-1216-1130", idempotency_key="new-visit"
        )
    with pytest.raises(AccessDeniedError):
        await mis.find_booking(patient_id="aliya", idempotency_key="s-samal-1222-1000")
