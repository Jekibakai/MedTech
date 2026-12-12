"""Маскирование секретов и персональных данных в логах (перенесено из Angime, P11).

Код и так не пишет в лог тексты сообщений и токены. Защита — от случайного: `repr`
исключения с параметрами SQL, трассировка, адрес запроса с поиском по телефону.

- значения ключей-секретов (`password`, `token`, `authorization`, …) заменяются целиком;
- email → `a***@example.com`; телефон и ИИН (10–13 цифр, с `+` или без) → `***4567`;
- поля с медицинскими и личными данными (`iin`, `diagnosis`, `transcript`, …) — целиком.
  Длинные идентификаторы платформ (Instagram — 17 цифр, WhatsApp phone_number_id — 15)
  и UUID под маску не попадают.
"""

import logging
import re
from collections.abc import Mapping, MutableMapping
from typing import Any

REDACTED = "[redacted]"
SECRET_KEYS = frozenset(
    {
        "password",
        "new_password",
        "token",
        "access_token",
        "refresh_token",
        "secret",
        "api_key",
        "authorization",
        "cookie",
        "set-cookie",
        "totp",
        "credentials",
        "credentials_enc",
        # MyDoc: личные и медицинские данные пациента в логи не пишутся вовсе.
        "iin",
        "password_hash",
        "otp",
        "otp_code",
        "diagnosis",
        "complaints",
        "transcript",
        "protocol_text",
        "audio",
        "file",
        "filename",
        "file_name",
        "body",
        "content",
        "phone",
        "email",
        "patient_name",
        "patient_id",
        "idempotency-key",
        "idempotency_key",
        "x-api-key",
        "exception",
    }
)
_EMAIL = re.compile(r"(?<![\w.+-])([\w.+-])[\w.+-]*@([\w-]+(?:\.[\w-]+)+)")
# 10–13 цифр с пробелами, скобками и дефисами внутри; не часть UUID, даты или длинного ID.
_PHONE = re.compile(r"(?<![\w+:./-])\+?\d(?:[ ()-]{0,2}\d){9,12}(?![\w:./-])")


# Не пытаться определить конец пароля или заголовка в произвольном сообщении.
_CREDENTIAL = re.compile(
    r"""(?i)(?:\bbearer\s+|(?:authorization|cookie|password|token|secret|api[_-]key|"""
    r"""idempotency[_-]key|otp|filename)["']?\s*[:=]\s*)[^\n]*"""
)


def mask_text(value: str) -> str:
    value = _CREDENTIAL.sub(REDACTED, value)
    value = _EMAIL.sub(lambda m: f"{m.group(1)}***@{m.group(2)}", value)
    return _PHONE.sub(_mask_phone, value)


def _mask_phone(match: re.Match[str]) -> str:
    return f"***{re.sub(r'\D', '', match.group(0))[-4:]}"


def _is_secret(key: str) -> bool:
    key = key.lower()
    return key in SECRET_KEYS or key.endswith(
        ("_password", "_secret", "_token", "_api_key", "_otp")
    )


def redact(value: Any, key: str = "") -> Any:
    if key and _is_secret(key):
        return REDACTED
    if isinstance(value, str):
        return mask_text(value)
    if isinstance(value, Mapping):
        return {k: redact(v, str(k)) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return type(value)(redact(v) for v in value)
    return value


def redact_processor(
    _logger: Any, _method: str, event_dict: MutableMapping[str, Any]
) -> MutableMapping[str, Any]:
    """Процессор structlog: последний перед выводом."""
    for key, value in list(event_dict.items()):
        event_dict[key] = redact(value, key)
    return event_dict


class RedactingFilter(logging.Filter):
    """Те же правила для стандартного `logging` (uvicorn, библиотеки)."""

    def filter(self, record: logging.LogRecord) -> bool:
        if record.name == "uvicorn.access":
            return False
        if record.exc_info or record.exc_text:
            # В тексте исключения могут быть тело запроса и данные валидации.
            record.exc_text = REDACTED
        message = record.getMessage()
        masked = mask_text(message)
        if masked != message:
            record.msg, record.args = masked, None
        return True
