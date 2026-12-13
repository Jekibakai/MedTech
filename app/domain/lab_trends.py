"""Динамика анализов и «Объяснить изменения» (6.5, ТЗ стр. 9, 16).

Сопоставимы только результаты с одинаковыми названием, методом и единицами (после
нормализации регистра и пробелов). Положение точки считается по диапазону её
собственного отчёта. Остальное — в `incomparable` с причиной. Единицы не пересчитываются.

Объяснение строят правила: числа, даты и границы — только из отчётов. Это описание,
а не оценка: что результат значит для лечения, говорит врач (правило 5 CLAUDE.md).
"""

import re
import unicodedata
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, StrictBool, StringConstraints, model_validator

Language = Literal["ru", "kk"]
Position = Literal["below", "within", "above"]
Reason = Literal["no_method", "no_unit", "no_value", "no_range", "bad_range"]
SectionKind = Literal["changed", "report", "questions"]

NOTICE: dict[str, str] = {
    "ru": "Это описание результатов, а не оценка. Что они значат для лечения, скажет врач.",
    "kk": "Бұл нәтижелердің сипаттамасы, баға емес. Олардың емге қатысты мәнін дәрігер айтады.",
}


@dataclass(frozen=True, slots=True)
class LabValue:
    """Один показатель из отчёта лаборатории в том виде, в каком его отдаёт МИС."""

    analysis_id: str
    date: date
    clinic_id: str
    branch_id: str
    name: str
    method: str | None
    unit: str | None
    value: str | None
    low: str | None
    high: str | None
    document_id: str | None


@dataclass(frozen=True, slots=True)
class LabValues:
    """`available=False` — МИС не отдаёт показатели по полям (живой MyDoc до Q-25)."""

    available: bool
    values: tuple[LabValue, ...] = ()


class LabPoint(BaseModel):
    analysis_id: str
    date: date
    branch_id: str
    value: str
    low: str
    high: str
    position: Position
    document_id: str | None


class LabSeries(BaseModel):
    id: str
    name: str
    method: str
    unit: str
    points: list[LabPoint]


class LabUnmatched(BaseModel):
    analysis_id: str
    date: date
    branch_id: str
    name: str
    method: str | None
    unit: str | None
    value_text: str
    reason: Reason
    document_id: str | None


class LabSeriesList(BaseModel):
    source_available: bool
    series: list[LabSeries]
    incomparable: list[LabUnmatched]


class LabSection(BaseModel):
    kind: SectionKind
    text: str


_SPACES = re.compile(r"\s+")
_NUMBER = re.compile(r"^[+-]?\d+(?:[.,]\d+)?$")


def normalize(text: str) -> str:
    return _SPACES.sub(" ", unicodedata.normalize("NFKC", text)).strip().casefold()


def number(text: str | None) -> Decimal | None:
    """`12`, `0,8`, `12.0` → Decimal; всё остальное («<5», «отр.», пусто) — None."""
    raw = (text or "").strip()
    if not _NUMBER.match(raw):
        return None
    try:
        return Decimal(raw.replace(",", "."))
    except InvalidOperation:
        return None


def series_id(clinic_id: str, name: str, method: str, unit: str) -> str:
    key = "\0".join([clinic_id, normalize(name), normalize(method), normalize(unit)])
    return sha256(key.encode()).hexdigest()[:16]


def position_of(value: Decimal, low: Decimal, high: Decimal) -> Position:
    if value < low:
        return "below"
    if value > high:
        return "above"
    return "within"


def _reason(row: LabValue) -> Reason | None:
    if not (row.method or "").strip():
        return "no_method"
    if not (row.unit or "").strip():
        return "no_unit"
    if number(row.value) is None:
        return "no_value"
    low, high = number(row.low), number(row.high)
    if low is None or high is None:
        return "no_range"
    if low > high:
        return "bad_range"
    return None


def _in_period(day: date, start: date | None, end: date | None) -> bool:
    return (start is None or day >= start) and (end is None or day <= end)


def _point(row: LabValue) -> LabPoint:
    value, low, high = number(row.value), number(row.low), number(row.high)
    if value is None or low is None or high is None:
        raise ValueError("несопоставимая точка в ряду")
    return LabPoint(
        analysis_id=row.analysis_id,
        date=row.date,
        branch_id=row.branch_id,
        value=(row.value or "").strip(),
        low=(row.low or "").strip(),
        high=(row.high or "").strip(),
        position=position_of(value, low, high),
        document_id=row.document_id,
    )


def build_series(
    rows: Iterable[LabValue],
    clinic_id: str,
    *,
    available: bool = True,
    start: date | None = None,
    end: date | None = None,
) -> LabSeriesList:
    """Ряды текущей клиники за период; несопоставимые — отдельно."""
    groups: dict[str, list[LabValue]] = {}
    unmatched: list[LabUnmatched] = []
    for row in rows:
        if row.clinic_id != clinic_id or not _in_period(row.date, start, end):
            continue
        reason = _reason(row)
        if reason is None:
            key = series_id(clinic_id, row.name, row.method or "", row.unit or "")
            groups.setdefault(key, []).append(row)
            continue
        unmatched.append(
            LabUnmatched(
                analysis_id=row.analysis_id,
                date=row.date,
                branch_id=row.branch_id,
                name=row.name.strip(),
                method=(row.method or "").strip() or None,
                unit=(row.unit or "").strip() or None,
                value_text=(row.value or "").strip(),
                reason=reason,
                document_id=row.document_id,
            )
        )
    series = []
    for key, group in groups.items():
        group.sort(key=lambda r: (r.date, r.analysis_id))
        first = group[0]
        series.append(
            LabSeries(
                id=key,
                name=first.name.strip(),
                method=(first.method or "").strip(),
                unit=(first.unit or "").strip(),
                points=[_point(r) for r in group],
            )
        )
    series.sort(key=lambda s: (normalize(s.name), normalize(s.method), normalize(s.unit)))
    unmatched.sort(key=lambda u: (u.date, u.analysis_id))
    return LabSeriesList(source_available=available, series=series, incomparable=unmatched)


# ---------- объяснение по правилам ----------

_MONTHS = {
    "ru": (
        "января", "февраля", "марта", "апреля", "мая", "июня",
        "июля", "августа", "сентября", "октября", "ноября", "декабря",
    ),
    "kk": (
        "қаңтар", "ақпан", "наурыз", "сәуір", "мамыр", "маусым",
        "шілде", "тамыз", "қыркүйек", "қазан", "қараша", "желтоқсан",
    ),
}  # fmt: skip


def day_text(day: date, language: Language, with_year: bool = False) -> str:
    """«20 ноября»; год — только если точки периода из разных лет («20 ноября 2025»)."""
    text = f"{day.day} {_MONTHS[language][day.month - 1]}"
    if not with_year:
        return text
    return f"{day.year} ж. {text}" if language == "kk" else f"{text} {day.year}"


def amount(value: Decimal, like: str) -> str:
    """Число без хвостовых нулей; запятая — если отчёт пишет числа через запятую."""
    text = format(value.normalize(), "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text.replace(".", ",") if "," in like else text


def _measurements(n: int) -> str:
    if n % 10 == 1 and n % 100 != 11:
        return "измерение"
    if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14):
        return "измерения"
    return "измерений"


def _unit(text: str, unit: str) -> str:
    return f"{text} {unit}".strip()


def _dot(text: str) -> str:
    """Конец предложения: единицы вроде «усл. ед.» уже заканчиваются точкой."""
    return text if text.endswith(".") else f"{text}."


def _values(point: LabPoint) -> tuple[Decimal, Decimal, Decimal]:
    value, low, high = number(point.value), number(point.low), number(point.high)
    if value is None or low is None or high is None:
        raise ValueError("несопоставимая точка в ряду")
    return value, low, high


def _like(*points: LabPoint) -> str:
    return " ".join(f"{p.value} {p.low} {p.high}" for p in points)


def _changed(points: Sequence[LabPoint], unit: str, language: Language, year: bool) -> str:
    if len(points) < 2:
        if language == "kk":
            return "Таңдалған кезеңде бір ғана өлшем бар, салыстыратын нәтиже жоқ."
        return "В выбранном периоде одно измерение — сравнивать не с чем."
    first, previous, last = points[0], points[-2], points[-1]
    values = [_values(point)[0] for point in points]
    a, p, b = values[0], values[-2], values[-1]
    n = len(points)
    when = day_text(previous.date, language, year)
    like = _like(*points)
    diff = _unit(amount(abs(b - p), like), unit)
    # Промежуточные значения вне отрезка «первое — последнее»: иначе 5 → 20 → 5 выглядит
    # как «не изменился».
    low, high = min(values), max(values)
    swing = low < min(a, b) or high > max(a, b)
    lowest, highest = amount(low, like), _unit(amount(high, like), unit)
    if language == "kk":
        if b == a:
            text = f"{n} өлшемде алғашқы және соңғы нәтижелер тең: {_dot(_unit(last.value, unit))}"
            if not swing:
                text = f"Көрсеткіш {n} өлшемде өзгерген жоқ: {_dot(_unit(last.value, unit))}"
        else:
            trend = "жоғарылады" if b > a else "төмендеді"
            text = (
                f"Көрсеткіш {n} өлшемде {trend}: алғашқысы — {_unit(first.value, unit)}, "
                f"соңғысы — {_dot(_unit(last.value, unit))}"
            )
        if swing:
            text += f" Кезең ішінде мәндер {lowest} мен {highest} аралығында болды."
        if b == p:
            return f"{text} Соңғы нәтиже {when} күнгі нәтижеге тең."
        side = "жоғары" if b > p else "төмен"
        return f"{text} Соңғы нәтиже {when} күнгі нәтижеден {diff} {_dot(side)}"
    if b == a:
        same = "показатель не изменился" if not swing else "первый и последний результаты равны"
        text = f"За {n} {_measurements(n)} {same}: {_dot(_unit(last.value, unit))}"
    else:
        trend = "повысился" if b > a else "снизился"
        text = (
            f"За {n} {_measurements(n)} показатель {trend} "
            f"с {first.value} до {_dot(_unit(last.value, unit))}"
        )
    if swing:
        text += f" В этом периоде значения были от {lowest} до {_dot(highest)}"
    if b == p:
        return f"{text} Последний результат равен результату от {_dot(when)}"
    side = "выше" if b > p else "ниже"
    return f"{text} Последний результат на {diff} {side} результата от {_dot(when)}"


def _report(points: Sequence[LabPoint], unit: str, language: Language, year: bool) -> str:
    last = points[-1]
    value, low, high = _values(last)
    when = day_text(last.date, language, year)
    earlier = [day_text(p.date, language, year) for p in points[:-1] if p.position != "within"]
    above = _unit(amount(value - high, _like(last)), unit)
    below = _unit(amount(low - value, _like(last)), unit)
    if language == "kk":
        text = f"{when} күнгі есепте {last.low}–{_unit(last.high, unit)} аралығы көрсетілген."
        text += {
            "above": f" Соңғы нәтиже жоғарғы шектен {above} жоғары.",
            "below": f" Соңғы нәтиже төменгі шектен {below} төмен.",
            "within": " Соңғы нәтиже көрсетілген аралықта.",
        }[last.position]
        if earlier:
            text += f" Өз есебіндегі аралықтан тыс нәтижелер: {_dot(', '.join(earlier))}"
        return text
    text = f"В отчёте от {when} указан диапазон от {last.low} до {_dot(_unit(last.high, unit))}"
    text += {
        "above": f" Последний результат выше верхней границы на {_dot(above)}",
        "below": f" Последний результат ниже нижней границы на {_dot(below)}",
        "within": " Последний результат в пределах указанного диапазона.",
    }[last.position]
    if earlier:
        text += f" Вне диапазона своего отчёта были и результаты от {_dot(', '.join(earlier))}"
    return text


_QUESTIONS = {
    "ru": (
        "Как вы оцениваете изменение показателя с учётом моих назначений? "
        "Нужно ли повторить анализ и когда?"
    ),
    "kk": (
        "Менің тағайындауларымды ескеріп, көрсеткіштің өзгерісін қалай бағалайсыз? "
        "Талдауды қайта тапсыру керек пе және қашан?"
    ),
}
_QUESTIONS_ONE = {
    "ru": (
        "Как вы оцениваете этот результат с учётом моих назначений? "
        "Нужно ли повторить анализ и когда?"
    ),
    "kk": (
        "Менің тағайындауларымды ескеріп, бұл нәтижені қалай бағалайсыз? "
        "Талдауды қайта тапсыру керек пе және қашан?"
    ),
}


def explain_rules(series: LabSeries, language: Language) -> list[LabSection]:
    """Три раздела по точкам ряда (ряд уже отфильтрован по периоду и не пуст)."""
    points = series.points
    questions = (_QUESTIONS if len(points) > 1 else _QUESTIONS_ONE)[language]
    year = len({p.date.year for p in points}) > 1
    return [
        LabSection(kind="changed", text=_changed(points, series.unit, language, year)),
        LabSection(kind="report", text=_report(points, series.unit, language, year)),
        LabSection(kind="questions", text=questions),
    ]


# ---------- запрос и ответ «Объяснить изменения» ----------

Source = Literal["rules", "ai"]


class ExplainRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    series_id: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{16}$")]
    date_from: date | None = None
    date_to: date | None = None
    language: Language = "ru"
    ai_consent: StrictBool = False

    @model_validator(mode="after")
    def ordered(self) -> Self:
        if self.date_from and self.date_to and self.date_from > self.date_to:
            raise ValueError("date_from позже date_to")
        return self


class LabExplanation(BaseModel):
    series_id: str
    language: Language
    source: Source
    sections: list[LabSection]
    point_ids: list[str]
    notice: str
