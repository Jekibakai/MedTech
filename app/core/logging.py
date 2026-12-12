"""Структурные JSON-логи (из Angime). Тексты сообщений, медданные, токены и ПДн не пишутся."""

import logging
from typing import Any

import structlog

from app.core.redaction import RedactingFilter, redact_processor, safe_exc_info_processor


def configure_logging(level: str = "INFO") -> None:
    logging.basicConfig(format="%(message)s", level=level)
    # Маскирование PII и для стандартного logging (uvicorn, библиотеки): на обработчике,
    # чтобы фильтр видел записи всех логгеров, а не только корневого.
    # У uvicorn свои обработчики (`uvicorn.access` не передаёт записи корневому).
    for name in ("", "uvicorn", "uvicorn.access", "uvicorn.error"):
        for handler in logging.getLogger(name).handlers:
            if not any(isinstance(f, RedactingFilter) for f in handler.filters):
                handler.addFilter(RedactingFilter())
    # httpx на уровне INFO пишет полный адрес запроса: в адресе может быть ИИН или телефон
    # (поиск карты в MyDoc), поэтому в лог он попасть не должен.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpx2").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    logging.getLogger("openai").setLevel(logging.WARNING)
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            safe_exc_info_processor,
            structlog.processors.format_exc_info,
            redact_processor,
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(logging.getLevelName(level)),
        cache_logger_on_first_use=True,
    )


def get_logger(name: str) -> Any:
    return structlog.get_logger(name)
