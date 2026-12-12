"""Маскирование секретов и ПДн в логах (перенесено из Angime, P11)."""

import io
import json
import logging

import pytest
import structlog

from app.core.logging import configure_logging
from app.core.redaction import REDACTED, RedactingFilter, mask_text, redact


@pytest.mark.parametrize(
    ("raw", "masked"),
    [
        ("+77011234567", "***4567"),
        ("77011234567", "***4567"),
        ("+7 (701) 123-45-67", "***4567"),
        ("клиент 87011234567 написал", "клиент ***4567 написал"),
        ("aigerim.n@mail.kz", "a***@mail.kz"),
        ("params=('77001112233', 'x@y.kz')", "params=('***2233', 'x***@y.kz')"),
    ],
)
def test_pii_is_masked(raw: str, masked: str) -> None:
    assert mask_text(raw) == masked


@pytest.mark.parametrize(
    "kept",
    [
        "01a1f4f3-9004-7415-90c6-73c160dadbb0",
        "12345678-1234-1234-1234-123456789012",
        "2026-11-19 22:51:34",
        "2026-11-19T22:51:34.123456+00:00",
        "17841400000000000",  # ID Instagram — 17 цифр
        "106540352242922",  # phone_number_id WhatsApp — 15 цифр
        "order 1042 total 25980",
        "wamid.HBgLNzcwMTExMjIzMxUCABEYEjE=",
    ],
)
def test_identifiers_dates_and_numbers_are_kept(kept: str) -> None:
    assert mask_text(kept) == kept


def test_secret_keys_are_dropped_whole_and_nested_values_masked() -> None:
    event = {
        "password": "hunter2",
        "access_token": "EAAG...",
        "meta_app_secret": "s",
        "headers": {"Authorization": "Bearer x", "x-id": "1"},
        "error": "duplicate key (phone)=(+77011234567)",
        "code": "rate_limited",
    }

    result = redact(event)

    assert result["password"] == REDACTED
    assert result["access_token"] == REDACTED
    assert result["meta_app_secret"] == REDACTED
    assert result["headers"] == {"Authorization": REDACTED, "x-id": "1"}
    assert result["error"] == "duplicate key (phone)=(***4567)"
    assert result["code"] == "rate_limited"


def test_structlog_output_is_masked(capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging("INFO")
    structlog.get_logger("t").error("failed", error="user x@y.kz +77011234567", token="abc")

    line = json.loads(capsys.readouterr().out.strip().splitlines()[-1])

    assert line["error"] == "user x***@y.kz ***4567"
    assert line["token"] == REDACTED
    structlog.reset_defaults()


def test_standard_logging_record_is_masked() -> None:
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.addFilter(RedactingFilter())
    logger = logging.getLogger("redaction-test")
    logger.addHandler(handler)
    logger.propagate = False
    logger.setLevel(logging.INFO)
    try:
        logger.info('%s - "GET /api/v1/patients?q=%s HTTP/1.1" 200', "10.0.0.1", "87011234567")
        try:
            raise ValueError("bad phone +77011234567")
        except ValueError:
            logger.exception("boom")
    finally:
        logger.removeHandler(handler)

    output = stream.getvalue()
    assert "87011234567" not in output and "+77011234567" not in output
    assert "q=***4567" in output
    assert "10.0.0.1" in output


def test_iin_and_medical_fields_never_reach_the_log() -> None:
    assert mask_text("ИИН 900101300123") == "ИИН ***0123"
    masked = redact({"iin": "900101300123", "complaints": "болит голова", "clinic": "Арай"})
    assert masked == {"iin": REDACTED, "complaints": REDACTED, "clinic": "Арай"}


def test_upload_and_auth_fields_are_private():
    fields = dict.fromkeys(
        [
            "filename",
            "file",
            "body",
            "patient_name",
            "phone",
            "mydoc_api_key",
            "Idempotency-Key",
            "exception",
            "doctor_otp",
        ],
        "private",
    )
    assert set(redact(fields).values()) == {REDACTED}
    for value in ["Bearer private", "token=private", "password: private", "api_key=private"]:
        assert "private" not in mask_text(value)
    record = logging.makeLogRecord({"name": "uvicorn.access", "msg": "GET /private"})
    assert not RedactingFilter().filter(record)


def _fail_with_patient_data() -> None:
    try:
        raise KeyError("ИИН 900101300123")
    except KeyError as exc:
        raise ValueError("bad phone +77011234567, жалобы: болит голова") from exc


def test_traceback_keeps_location_but_hides_messages() -> None:
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.addFilter(RedactingFilter())
    logger = logging.getLogger("traceback-test")
    logger.addHandler(handler)
    logger.propagate = False
    try:
        try:
            _fail_with_patient_data()
        except ValueError:
            logger.exception("boom")
    finally:
        logger.removeHandler(handler)

    output = stream.getvalue()
    assert "builtins.ValueError: [redacted]" in output
    assert "builtins.KeyError: [redacted]" in output
    assert "in _fail_with_patient_data" in output and "test_redaction.py:" in output
    for secret in ("77011234567", "900101300123", "болит голова"):
        assert secret not in output


def test_structlog_exception_keeps_location(capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging("INFO")
    try:
        _fail_with_patient_data()
    except ValueError:
        structlog.get_logger("t").exception("failed")
    output = capsys.readouterr().out.strip().splitlines()[-1]
    line = json.loads(output)
    assert "builtins.ValueError: [redacted]" in line["traceback"]
    assert "in _fail_with_patient_data" in line["traceback"]
    for secret in ("77011234567", "900101300123", "болит голова"):
        assert secret not in output
    structlog.reset_defaults()
