"""Первый вход пациента (2.6) и профиль (2.7). Карта и учётная запись принадлежат МИС.

Ключ поиска карты — ИИН. Телефон и полное ФИО помогают найти совпадения. Если ИИН нет,
он неверен или совпадений несколько, MyDoc запускает проверку (Q-09), а шлюз не угадывает
карту. Пароль новой учётной записи МИС отправляет на номер WhatsApp (Q-14) — в ответ
шлюза он не попадает.
"""

import re
from datetime import date, datetime
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StringConstraints, model_validator

Phone = Annotated[str, Field(pattern=r"^\+[1-9][0-9]{7,14}$", examples=["+77000000003"])]
FullName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=200)]
Language = Literal["ru", "kk"]
EDITABLE = ("email", "address", "language")

_WEIGHTS = (tuple(range(1, 12)), (3, 4, 5, 6, 7, 8, 9, 10, 11, 1, 2))


def iin_birth_date(iin: str) -> date | None:
    """Дата рождения из ИИН: ГГММДД и век по седьмой цифре (1–2 → 1800, 3–4 → 1900, 5–6 → 2000)."""
    if not re.fullmatch(r"\d{12}", iin) or iin[6] not in "123456":
        return None
    century = 1800 + 100 * ((int(iin[6]) - 1) // 2)
    try:
        return date(century + int(iin[:2]), int(iin[2:4]), int(iin[4:6]))
    except ValueError:
        return None


def valid_iin(iin: str) -> bool:
    """Формат ИИН Республики Казахстан: дата рождения и контрольный разряд."""
    if iin_birth_date(iin) is None:
        return False
    digits = [int(c) for c in iin]
    for weights in _WEIGHTS:
        check = sum(d * w for d, w in zip(digits, weights, strict=False)) % 11
        if check != 10:
            return check == digits[11]
    return False


def normalize_name(name: str) -> str:
    return " ".join(name.replace("ё", "е").replace("Ё", "Е").casefold().split())


def mask_iin(iin: str | None) -> str | None:
    return None if not iin else "•" * 8 + iin[-4:]


def mask_phone(phone: str) -> str:
    return phone[:2] + " ••• ••• " + phone[-4:-2] + " " + phone[-2:]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)


class FirstLogin(Input):
    """Пустой `iin` и `no_iin=true` — у пациента нет ИИН (иностранный гражданин и т. п.)."""

    iin: str | None = Field(default=None, max_length=32, repr=False)
    no_iin: StrictBool = False
    phone: Phone
    full_name: FullName = Field(repr=False)

    @model_validator(mode="after")
    def one_source(self) -> Self:
        if bool(self.iin) == self.no_iin:
            raise ValueError("Укажите ИИН или отметьте, что его нет")
        return self


class FirstLoginResult(BaseModel):
    """`sent` — учётная запись создана, пароль отправлен в WhatsApp на `phone_hint`.

    Пароль уходит только на номер из карты. Если ИИН, телефон и ФИО расходятся с картой
    или похожих карт несколько, ответ — `verification_required` без данных карты.
    """

    status: Literal["sent", "account_exists", "verification_required"]
    reason: Literal["no_iin", "invalid_iin", "check"] | None = None
    delivery: Literal["whatsapp"] | None = None
    phone_hint: str | None = None
    verification_id: str | None = None


class Profile(BaseModel):
    full_name: str
    birth_date: date | None
    iin: str | None = Field(description="Последние 4 цифры, остальные скрыты")
    phone: str
    email: str | None
    address: str | None
    language: Language
    version: int
    updated_at: datetime | None
    editable: list[str] = Field(description="Поля, которые MyDoc разрешает менять пациенту")


class ProfileUpdate(Input):
    """Передавайте только изменённые поля. `null` очищает email или адрес."""

    expected_version: int = Field(ge=1, strict=True)
    email: Annotated[str, Field(pattern=r"^[^@\s]{1,64}@[^@\s]{1,190}\.[A-Za-z]{2,24}$")] | None = (
        Field(default=None, repr=False)
    )
    address: Annotated[str, StringConstraints(min_length=3, max_length=300)] | None = Field(
        default=None, repr=False
    )
    language: Language | None = None

    @model_validator(mode="after")
    def something(self) -> Self:
        if not self.changes():
            raise ValueError("Нет изменений")
        if "language" in self.model_fields_set and self.language is None:
            raise ValueError("Язык обязателен")
        return self

    def changes(self) -> dict[str, str | None]:
        return {k: getattr(self, k) for k in EDITABLE if k in self.model_fields_set}
