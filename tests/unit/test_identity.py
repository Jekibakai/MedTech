"""2.6 первый вход пациента и 2.7 профиль на демо-МИС. Данные вымышлены."""

import pytest

from app.domain.identity import iin_birth_date, mask_phone, valid_iin

from . import test_auth
from .test_auth import ARAI, SAMAL, assert_error, login

api, mis = test_auth.api, test_auth.mis

ARMAN = {"iin": "010202500786", "phone": "+77000000003", "full_name": "Арман Сапаров"}
MADINA = {"iin": "921103400239", "phone": "+77000000004", "full_name": "Мадина Ахметова"}


def first_login(api, key="k-1", **body):
    return api.post("auth/patient/first-login", json=body, headers={"Idempotency-Key": key})


def as_patient(api, phone, password, branch=ARAI):
    response = api.post("auth/patient/login", json={"phone": phone, "password": password})
    assert response.status_code == 200
    api.headers |= {
        "Authorization": f"Bearer {response.json()['tokens']['access_token']}",
        "X-Role": "patient",
        **branch,
    }


@pytest.mark.parametrize(
    ("iin", "ok"),
    [
        ("950315400125", True),
        ("010202500786", True),
        ("950315400120", False),  # контрольный разряд
        ("951315400125", False),  # 13-й месяц
        ("95031540012", False),
        ("95031540012a", False),
    ],
)
def test_iin_format(iin, ok):
    assert valid_iin(iin) is ok


def test_iin_birth_date_and_phone_mask():
    assert str(iin_birth_date("010202500786")) == "2001-02-02"
    assert str(iin_birth_date("880720300452")) == "1988-07-20"
    assert mask_phone("+77000000003") == "+7 ••• ••• 00 03"


def test_first_login_opens_account_and_password_works(api, mis):
    response = first_login(api, **ARMAN)
    assert response.status_code == 200
    assert response.json() == {
        "status": "sent",
        "reason": None,
        "delivery": "whatsapp",
        "phone_hint": "+7 ••• ••• 00 03",
        "verification_id": None,
    }
    # Пароль не попадает в ответ шлюза. В демо его «доставляет» МИС — берём из демо-хранилища.
    password = mis.accounts[ARMAN["phone"]][1]
    assert len(password) == 10 and password not in response.text
    as_patient(api, ARMAN["phone"], password)
    profile = api.get("patient/profile").json()
    assert profile["full_name"] == "Арман Сапаров" and profile["iin"] == "••••••••0786"
    assert profile["birth_date"] == "2001-02-02"


def test_first_login_replay_by_key_does_not_change_password(api, mis):
    first = first_login(api, **ARMAN).json()
    password = mis.accounts[ARMAN["phone"]][1]
    assert first_login(api, **ARMAN).json() == first
    assert mis.accounts[ARMAN["phone"]][1] == password
    # Тот же ключ с другим телом — ошибка, а не чужой ответ.
    assert_error(
        first_login(api, **{**ARMAN, "full_name": "Арман Иванов"}), 422, "validation_error"
    )
    # Новый ключ: учётная запись уже есть, пароль не перевыпускается.
    again = first_login(api, key="k-2", **ARMAN).json()
    assert again["status"] == "account_exists" and again["phone_hint"] == "+7 ••• ••• 00 03"
    assert mis.accounts[ARMAN["phone"]][1] == password


def test_existing_patient_is_told_to_use_password(api):
    body = {"iin": "950315400125", "phone": "+77000000001", "full_name": "  алия   СЕЙТОВА "}
    assert first_login(api, **body).json()["status"] == "account_exists"


@pytest.mark.parametrize(
    ("body", "reason"),
    [
        # Нет ИИН — заявка на проверку в регистратуре.
        ({"no_iin": True, "phone": "+77000000009", "full_name": "Иван Петров"}, "no_iin"),
        # Телефон не из карты — пароль чужому номеру не отправляем.
        ({**ARMAN, "phone": "+77000000099"}, "check"),
        # ФИО не совпадает с картой.
        ({**ARMAN, "full_name": "Арман Нурланов"}, "check"),
        # Вторая карта той же пациентки без ИИН — возможный дубль.
        (MADINA, "check"),
        # Новый ИИН, но номер уже привязан к другой учётной записи.
        ({"iin": "750612300994", "phone": "+77000000001", "full_name": "Ерлан Ким"}, "check"),
    ],
)
def test_first_login_needs_mydoc_check(api, mis, body, reason):
    before = dict(mis.accounts)
    result = first_login(api, **body).json()
    assert result["status"] == "verification_required" and result["reason"] == reason
    assert result["verification_id"] and result["phone_hint"] is None
    assert mis.accounts == before


def test_invalid_iin_is_fixed_by_patient_without_check(api):
    result = first_login(api, **{**ARMAN, "iin": "010202500780"}).json()
    assert result == {
        "status": "verification_required",
        "reason": "invalid_iin",
        "delivery": None,
        "phone_hint": None,
        "verification_id": None,
    }


def test_new_card_when_nothing_similar(api, mis):
    body = {"iin": "750612300994", "phone": "+77000000005", "full_name": "Ерлан Ким"}
    assert first_login(api, **body).json()["status"] == "sent"
    as_patient(api, body["phone"], mis.accounts[body["phone"]][1], SAMAL)
    assert api.get("patient/profile").json()["birth_date"] == "1975-06-12"


@pytest.mark.parametrize(
    "body",
    [
        {"phone": "+77000000003", "full_name": "Арман Сапаров"},  # ни ИИН, ни отметки
        {**ARMAN, "no_iin": True},  # и ИИН, и отметка
        {**ARMAN, "phone": "87000000003"},
        {**ARMAN, "full_name": "  "},
        {**ARMAN, "extra": 1},
    ],
)
def test_first_login_validation(api, body):
    assert_error(first_login(api, **body), 422, "validation_error")


def test_first_login_requires_key(api):
    response = api.post("auth/patient/first-login", json=ARMAN)
    assert_error(response, 422, "validation_error")


def test_first_login_rate_limit_per_phone(api):
    for n in range(5):
        assert (
            first_login(api, key=f"try-{n}", **{**ARMAN, "full_name": f"Арман {n}ов"}).status_code
            == 200
        )
    assert_error(first_login(api, key="try-6", **ARMAN), 429, "too_many_attempts")
    # Повтор по уже использованному ключу попытку не тратит.
    assert first_login(api, key="try-0", **{**ARMAN, "full_name": "Арман 0ов"}).status_code == 200


def test_first_login_mis_unavailable(api, mis):
    mis.faults["first_login"] = "timeout"
    assert_error(first_login(api, **ARMAN), 503, "mydoc_unavailable")


def test_profile_view_same_in_every_clinic(api):
    login(api)
    api.headers["X-Role"] = "patient"
    arai = api.get("patient/profile", headers=ARAI).json()
    assert arai == api.get("patient/profile", headers=SAMAL).json()
    assert arai | {"updated_at": None} == {
        "full_name": "Алия Сейтова",
        "birth_date": "1995-03-15",
        "iin": "••••••••0125",
        "phone": "+77000000001",
        "email": None,
        "address": "Алматы, ул. Абая, 10",
        "language": "ru",
        "version": 1,
        "updated_at": None,
        "editable": ["email", "address", "language"],
    }


def test_profile_needs_patient_role_and_session(api):
    assert_error(
        api.get("patient/profile", headers={"X-Role": "patient", **ARAI}), 401, "session_expired"
    )
    login(api, "doctor")
    # Врач с ролью пациента в «Арай» видит свой профиль, а в роли врача — нет.
    assert_error(
        api.get("patient/profile", headers={"X-Role": "doctor", **ARAI}), 403, "access_denied"
    )
    assert api.get("patient/profile", headers={"X-Role": "patient", **ARAI}).json()[
        "full_name"
    ] == ("Дана Омарова")


def test_profile_update_editable_fields(api):
    login(api)
    api.headers |= {"X-Role": "patient", **ARAI}
    response = api.patch(
        "patient/profile",
        json={"expected_version": 1, "email": "aliya@example.com", "language": "kk"},
    )
    assert response.status_code == 200
    data = response.json()
    assert data["email"] == "aliya@example.com" and data["language"] == "kk"
    assert data["version"] == 2 and data["updated_at"]
    assert data["address"] == "Алматы, ул. Абая, 10"
    # Изменение видно в другой клинике: карта одна.
    assert api.get("patient/profile", headers=SAMAL).json()["email"] == "aliya@example.com"
    cleared = api.patch("patient/profile", json={"expected_version": 2, "address": None}).json()
    assert cleared["address"] is None and cleared["version"] == 3


def test_profile_update_conflict_and_replay(api):
    login(api)
    api.headers |= {"X-Role": "patient", **ARAI}
    body = {"expected_version": 1, "email": "aliya@example.com"}
    assert api.patch("patient/profile", json=body).json()["version"] == 2
    # Обрыв связи: тот же запрос повторно — изменение уже применено, ответ текущий профиль.
    replay = api.patch("patient/profile", json=body)
    assert replay.status_code == 200 and replay.json()["version"] == 2
    # Устаревшая версия с другим значением — конфликт, данные не перезаписаны.
    stale = api.patch("patient/profile", json={"expected_version": 1, "email": "other@example.com"})
    assert_error(stale, 409, "state_conflict")
    assert api.get("patient/profile").json()["email"] == "aliya@example.com"


@pytest.mark.parametrize(
    "body",
    [
        {"expected_version": 1, "full_name": "Алия Новая"},
        {"expected_version": 1, "iin": "880720300452"},
        {"expected_version": 1, "phone": "+77000000099"},
        {"expected_version": 1},
        {"email": "aliya@example.com"},
        {"expected_version": 1, "email": "not-an-email"},
        {"expected_version": 1, "language": None},
        {"expected_version": 1, "language": "en"},
    ],
)
def test_profile_rejects_fields_mydoc_does_not_allow(api, body):
    login(api)
    api.headers |= {"X-Role": "patient", **ARAI}
    assert_error(api.patch("patient/profile", json=body), 422, "validation_error")
    assert api.get("patient/profile").json()["version"] == 1
