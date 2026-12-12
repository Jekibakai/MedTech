from typing import Annotated

from fastapi import APIRouter
from pydantic import BaseModel, Field, SecretStr

from app.api.dependencies import BearerToken, IdempotencyKey, MyDoc, SessionStore
from app.domain.identity import FirstLogin, FirstLoginResult
from app.services.auth import LoginResult, Tokens, login

router = APIRouter(prefix="/auth", tags=["Вход"])


class Phone(BaseModel):
    phone: Annotated[str, Field(pattern=r"^\+[1-9][0-9]{7,14}$", examples=["+77000000001"])]


class PasswordLogin(Phone):
    password: SecretStr = Field(min_length=1, max_length=256)


class VerifyCode(Phone):
    code: str = Field(pattern="^[0-9]{6}$", repr=False)


class CodeExpiry(BaseModel):
    expires_in: int


class Refresh(BaseModel):
    refresh_token: SecretStr = Field(min_length=1)


@router.post(
    "/patient/login",
    operation_id="patient_login",
    summary="Вход пациента по номеру WhatsApp и паролю",
)
async def patient_login(data: PasswordLogin, client: MyDoc, sessions: SessionStore) -> LoginResult:
    user = await client.authenticate("patient", data.phone, data.password.get_secret_value())
    return await login(client, sessions, user)


@router.post(
    "/patient/first-login",
    operation_id="patient_first_login",
    summary="Первый вход пациента: найти карту по ИИН и получить пароль в WhatsApp",
)
async def patient_first_login(
    data: FirstLogin, key: IdempotencyKey, client: MyDoc
) -> FirstLoginResult:
    """Карту ищет МИС: ключ — ИИН, телефон и ФИО — для сверки. Пароль новой учётной записи
    МИС отправляет только на номер из карты, в ответ он не попадает. Если ИИН нет, он неверен,
    данные расходятся с картой или карт несколько — `verification_required`: пациент
    обращается в регистратуру (процедура MyDoc, Q-09). Повтор с тем же ключом и телом
    возвращает прежний ответ, с другим телом — 422. Не больше 5 попыток в час на номер."""
    return await client.first_login(data, key)


@router.post(
    "/doctor/login", operation_id="doctor_login", summary="Вход врача по номеру WhatsApp и паролю"
)
async def doctor_login(data: PasswordLogin, client: MyDoc, sessions: SessionStore) -> LoginResult:
    user = await client.authenticate("doctor", data.phone, data.password.get_secret_value())
    return await login(client, sessions, user)


@router.post(
    "/doctor/code/request", operation_id="request_code", summary="Запросить код WhatsApp для врача"
)
async def request_code(data: Phone, client: MyDoc) -> CodeExpiry:
    """В демо код выводится в тестовую консоль. Новый код заменяет предыдущий."""
    return CodeExpiry(expires_in=await client.request_doctor_code(data.phone))


@router.post(
    "/doctor/code/verify", operation_id="verify_code", summary="Войти по одноразовому коду врача"
)
async def verify_code(data: VerifyCode, client: MyDoc, sessions: SessionStore) -> LoginResult:
    user = await client.verify_doctor_code(data.phone, data.code)
    return await login(client, sessions, user)


@router.post(
    "/refresh", operation_id="refresh", summary="Обновить сессию и отозвать старую пару токенов"
)
async def refresh(data: Refresh, sessions: SessionStore) -> Tokens:
    return sessions.refresh(data.refresh_token.get_secret_value())


@router.post(
    "/logout",
    status_code=204,
    operation_id="logout",
    summary="Завершить сессию и отозвать оба токена",
)
async def logout(token: BearerToken, sessions: SessionStore) -> None:
    sessions.logout(token)
