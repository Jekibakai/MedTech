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
import sys
import traceback
from collections.abc import Mapping, MutableMapping
from types import TracebackType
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
        "text",
        "messages",
        "comment",
        "prescription",
        "document_ids",
        "review_id",
        "case_id",
        "transcript",
        "protocol_text",
        "audio",
        "photo",
        "recognized",
        "drug",
        "regimen",
        "reply",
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
    value = re.sub(r"\bsk-(?:proj-)?[A-Za-z0-9_-]{20,}", REDACTED, value)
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


ExcInfo = tuple[type[BaseException], BaseException, TracebackType | None]
MAX_CHAIN = 5


def safe_traceback(exc_info: ExcInfo) -> str:
    """Трассировка без текста исключений: в нём бывают тело запроса и данные валидации.

    Остаются тип исключения и цепочка «файл:строка в функции» — этого хватает, чтобы найти
    место ошибки, а данных пациента в этих строках нет. Строки исходного кода не выводятся.
    """
    exc: BaseException | None = exc_info[1]
    blocks: list[str] = []
    seen: set[int] = set()
    while exc is not None and id(exc) not in seen and len(blocks) < MAX_CHAIN:
        seen.add(id(exc))
        frames = traceback.extract_tb(exc.__traceback__)
        lines = [f"  {f.filename}:{f.lineno} in {f.name}" for f in frames]
        kind = type(exc)
        blocks.append("\n".join([*lines, f"{kind.__module__}.{kind.__qualname__}: {REDACTED}"]))
        exc = exc.__cause__ or (None if exc.__suppress_context__ else exc.__context__)
    # Причина печатается первой, как в обычной трассировке Python.
    return "Traceback (текст исключения скрыт):\n" + "\nПричина для следующей ошибки:\n".join(
        reversed(blocks)
    )


def _exc_info(value: Any) -> ExcInfo | None:
    if value is True:
        value = sys.exc_info()
    elif isinstance(value, BaseException):
        value = (type(value), value, value.__traceback__)
    if isinstance(value, tuple) and len(value) == 3 and value[1] is not None:
        return value
    return None


def safe_exc_info_processor(
    _logger: Any, _method: str, event_dict: MutableMapping[str, Any]
) -> MutableMapping[str, Any]:
    """Процессор structlog до `format_exc_info`: исключение → безопасная трассировка."""
    exc_info = _exc_info(event_dict.pop("exc_info", None))
    if exc_info:
        event_dict["traceback"] = safe_traceback(exc_info)
    return event_dict


class RedactingFilter(logging.Filter):
    """Те же правила для стандартного `logging` (uvicorn, библиотеки)."""

    def filter(self, record: logging.LogRecord) -> bool:
        if record.name == "uvicorn.access":
            return False
        if exc_info := _exc_info(record.exc_info):
            record.exc_text = safe_traceback(exc_info)
        elif record.exc_text:
            # Готовый текст без объекта исключения разобрать нельзя — скрываем целиком.
            record.exc_text = REDACTED
        message = record.getMessage()
        masked = mask_text(message)
        if masked != message:
            record.msg, record.args = masked, None
        return True
