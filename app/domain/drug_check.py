"""Сверка упаковки с опубликованной карточкой. Решение не зависит от генерации текста."""

import re
from datetime import date, timedelta
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StringConstraints, field_validator

Label = Annotated[str, StringConstraints(min_length=1, max_length=160)]
Confidence = Annotated[float, Field(strict=True, ge=0, le=1)]
Days = Annotated[int, Field(strict=True, ge=1, le=3650)]
Reason = Literal[
    "inn",
    "unknown_brand",
    "brand",
    "strength",
    "release",
    "form",
    "other_active",
    "expired",
    "course",
    "uncertain_month",
    "unreadable_brand",
    "unreadable_release",
    "unreadable_form",
    "unreadable_expiry",
    "unreadable_other_active",
]
MIN_CONFIDENCE = 0.7
UNITS = {
    "mg": "мг",
    "g": "г",
    "mcg": "мкг",
    "μg": "мкг",
    "ug": "мкг",
    "ml": "мл",
    "l": "л",
    "iu": "ме",
}


def strength(value: str) -> str:
    """Число и единица, без пересчёта между разными единицами."""
    match = re.fullmatch(
        r"([0-9]{1,10}(?:[,.][0-9]{1,10})?)\s*([a-zа-яμ%]+)(?:\s*/\s*([a-zа-я]+))?",
        value.strip().casefold(),
    )
    if not match:
        raise ValueError("Укажите дозировку числом с единицей")
    number, unit, per = match.groups()
    dose = Decimal(number.replace(",", "."))
    if dose <= 0:
        raise ValueError("Дозировка должна быть больше нуля")
    suffix = "/" + UNITS.get(per, per) if per else ""
    return f"{dose.normalize():f} {UNITS.get(unit, unit)}{suffix}"


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, frozen=True)


class DrugCard(StrictModel):
    inn: Label
    strength: Label
    form: Label
    release: Label | None = None
    allowed_brands: list[Label] = Field(default_factory=list, max_length=20)
    generic_ok: StrictBool = True
    regimen: Label
    duration_days: Days | None = None
    notes: Label | None = None

    _dose = field_validator("strength")(strength)


class DrugDraft(StrictModel):
    """Обязательные ключи для Structured Outputs, пустые значения заполняет врач."""

    inn: Label | None
    strength: Label | None
    form: Label | None
    release: Label | None
    allowed_brands: list[Label]
    generic_ok: StrictBool | None
    regimen: Label | None
    duration_days: Days | None
    notes: Label | None


class ReadingConfidence(StrictModel):
    brand: Confidence
    inn: Confidence
    strength: Confidence
    form: Confidence
    release: Confidence
    expiry: Confidence
    other_active: Confidence


class Scan(StrictModel):
    brand: Label | None
    inn: Label | None
    strength: Label | None
    form: Label | None
    release: Label | None
    expiry: Label | None
    other_active: list[Label] | None
    confidence: ReadingConfidence

    def visible(self) -> "Scan":
        return self.model_copy(
            update={
                key: None
                for key, confidence in self.confidence.model_dump().items()
                if confidence < MIN_CONFIDENCE
            }
        )


class Verdict(StrictModel):
    verdict: Literal["match", "clarify", "mismatch"]
    reasons: list[Reason]


class Unreadable(ValueError):
    """Нет надёжной дозировки или невозможно прочитать МНН."""


def _norm(value: str | None) -> str:
    return " ".join((value or "").casefold().split())


def expiry_month(value: str | None) -> date | None:
    if value and re.fullmatch(r"(0[1-9]|1[0-2])\.[1-9][0-9]{3}", value):
        return date(int(value[3:]), int(value[:2]), 1)
    return None


def compare(card: DrugCard, scan: Scan, today: date) -> Verdict:
    scan = scan.visible()
    # Только явное отсутствие МНН допускает сравнение по списку марок.
    if scan.confidence.inn < MIN_CONFIDENCE or not scan.strength:
        raise Unreadable
    try:
        dose = strength(scan.strength)
    except ValueError:
        raise Unreadable from None
    if scan.inn and _norm(card.inn) != _norm(scan.inn):
        return Verdict(verdict="mismatch", reasons=["inn"])

    reasons: list[Reason] = []
    allowed = _norm(scan.brand) in {_norm(b) for b in card.allowed_brands}
    if not scan.brand:
        reasons.append("unreadable_brand")
    elif not scan.inn and not allowed:
        reasons.append("unknown_brand")
    elif not card.generic_ok and card.allowed_brands and not allowed:
        reasons.append("brand")
    if card.strength != dose:
        reasons.append("strength")
    if not scan.form:
        reasons.append("unreadable_form")
    elif _norm(card.form) != _norm(scan.form):
        reasons.append("form")
    if scan.confidence.release < MIN_CONFIDENCE:
        reasons.append("unreadable_release")
    elif _norm(card.release) != _norm(scan.release):
        reasons.append("release")
    if scan.other_active is None:
        reasons.append("unreadable_other_active")
    elif scan.other_active:
        reasons.append("other_active")
    month = expiry_month(scan.expiry)
    if not month:
        reasons.append("unreadable_expiry")
    elif month < today.replace(day=1):
        reasons.append("expired")
    else:
        # На коробке нет точного дня. При пересечении с последним месяцем уточняем.
        last_month = (today + timedelta(days=(card.duration_days or 1) - 1)).replace(day=1)
        if month < last_month:
            reasons.append("course")
        elif month == last_month:
            reasons.append("uncertain_month")
    return Verdict(verdict="clarify" if reasons else "match", reasons=reasons)
