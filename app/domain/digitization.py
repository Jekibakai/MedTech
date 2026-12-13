"""Conservative extraction of historical document fields. Never infer missing values."""

import re
from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
Unit = Annotated[str, StringConstraints(strip_whitespace=True, max_length=40)]
Issue = Literal["study_date", "clinic", "name", "results", "partial", "unreadable"]


class Measurement(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    label: ShortText
    value: ShortText
    unit: Unit
    page: int = Field(ge=1)


class ReviewDigitization(BaseModel):
    model_config = ConfigDict(extra="forbid")
    study_date: date
    clinic: ShortText
    name: ShortText
    results: list[Measurement] = Field(max_length=100)


class Digitization(BaseModel):
    model_config = ConfigDict(frozen=True)
    document_id: str
    page_count: int
    study_date: date | None
    clinic: str | None
    name: str | None
    results: list[Measurement]
    check: list[Issue]
    reviewed: bool
    duplicate_of: str | None


DATE = re.compile(r"\b(?:\d{4}[./-]\d{1,2}[./-]\d{1,2}|\d{1,2}[./-]\d{1,2}[./-]\d{4})\b")
BIRTH = re.compile(r"рожд|д\.\s*р\.|birth|туған", re.I)
CLINIC = re.compile(
    r"^(?:клиника|лаборатория|медицинский центр|медцентр|емхана|зертхана|clinic|laboratory)"
    r"[\s:–-]+[«\"]?([^«»\"]{1,160})",
    re.I,
)
TITLE = re.compile(
    r"\b(?:анализ\w*|исследовани\w*|узи|ультразвуков\w*|выпис\w*|выписной|протокол|"
    r"экг|мрт|удз|талдау\w*|үзінді|blood test|ultrasound|discharge)\b",
    re.I,
)
# Require a unit, separator or explicit label. Preserve punctuation in the result.
MEASUREMENT = re.compile(
    r"^([^\W\d_].{0,99}?)(?:\s*[:=]\s*|\s+)([<>≤≥]?\s*[−-]?\d{1,8}(?:[.,]\d{1,8})?)"
    r"\s*((?:[xх×*]?10[\^⁰¹²³⁴⁵⁶⁷⁸⁹\d]*|[^\W\d_]|[%µ°])[^\s,;]{0,25})?"
    r"(?:\s+[^a-zа-я]*)?$",
    re.I,
)


def parse_date(value: str) -> date | None:
    first, second, third = re.split("[./-]", value)
    if len(first) != 4:
        first, third = third, first
    try:
        return date(int(first), int(second), int(third))
    except ValueError:
        return None


def extract_fields(
    document_id: str, pages: list[str], page_count: int, *, ocr: bool, partial: bool
) -> Digitization:
    dates: set[date] = set()
    clinic = name = None
    results: list[Measurement] = []
    for number, page in enumerate(pages, start=1):
        for raw in page.splitlines():
            line = " ".join(raw.split())
            if not line or len(line) > 300 or BIRTH.search(line):
                continue
            matches = DATE.findall(line)
            for value in matches:
                if parsed := parse_date(value):
                    dates.add(parsed)
            without_date = DATE.sub("", line).strip(" ,.:–-")
            org = CLINIC.match(without_date)
            if org:
                clinic = clinic or org.group(1).strip()
                continue
            if TITLE.search(without_date) and len(without_date) <= 160:
                name = name or without_date
                continue
            if matches or not (row := MEASUREMENT.fullmatch(line)):
                continue
            label, value, unit = row.groups()
            if unit and len(unit) > 40:
                partial = True
                continue
            if not unit and ":" not in line and "=" not in line:
                continue
            if len(results) == 100:
                partial = True
                break
            results.append(Measurement(label=label, value=value, unit=unit or "", page=number))

    study_date = next(iter(dates)) if len(dates) == 1 else None
    check: list[Issue] = []
    if not any(page.strip() for page in pages):
        check.append("unreadable")
    if partial:
        check.append("partial")
    if not study_date or ocr:
        check.append("study_date")
    if not clinic or ocr:
        check.append("clinic")
    if not name or ocr:
        check.append("name")
    if not results or ocr or any(not r.unit for r in results):
        check.append("results")
    return Digitization(
        document_id=document_id,
        page_count=page_count,
        study_date=study_date,
        clinic=clinic,
        name=name,
        results=results,
        check=check,
        reviewed=False,
        duplicate_of=None,
    )
