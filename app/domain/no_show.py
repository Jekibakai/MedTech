"""Оценка риска неявки. Все суммы в тенге, вероятность и базовая доля от 0 до 1."""

from collections import Counter, deque
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from itertools import groupby
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    prepaid: float = Field(default=0.5, gt=0, le=1)
    confirmed: float = Field(default=0.3, gt=0, le=1)
    recent_change: float = Field(default=1.3, ge=1, le=5)
    off_hours: float = Field(default=1.2, ge=1, le=5)
    yellow: int = Field(default=12, gt=0, lt=100)
    red: int = Field(default=25, gt=0, lt=100)

    @model_validator(mode="after")
    def thresholds(self):
        if self.yellow >= self.red:
            raise ValueError("yellow < red")
        return self


@dataclass(frozen=True)
class Visit:
    start: datetime
    price: float
    lead_days: int | None = None
    primary: bool = False
    prepaid: bool = False
    confirmed: bool = False


@dataclass(frozen=True)
class History:
    visits: int = 0
    missed: int = 0
    recent_change: bool = False

    @property
    def base_rate(self) -> float:
        return self.missed / self.visits if self.visits >= 30 else 0.10


@dataclass(frozen=True)
class Risk:
    probability: float
    expected_loss: float
    color: Literal["green", "yellow", "red"]
    reasons: tuple[str, ...]


def score(
    visit: Visit, history: History, base_rate: float, settings: Settings, language: str = "ru"
) -> Risk:
    kk = language == "kk"
    reasons = []
    p = (history.missed + 3 * base_rate) / (history.visits + 3)
    if history.visits:
        n, m = history.visits, history.missed
        reasons.append(f"{n} қабылдаудың {m} ретіне келмеді" if kk else f"Неявки: {m} из {n}")
    else:
        reasons.append("Филиал бойынша орташа" if kk else "Среднее по филиалу")
    multiplier = 1.0
    if visit.primary:
        multiplier *= 1.11
        reasons.append("Алғашқы қабылдау" if kk else "Первичный приём")
    if (days := visit.lead_days) and days > 0:
        multiplier *= min(1.8, 1.01 ** min(days, 60))
        reasons.append(f"{days} күн бұрын жазылды" if kk else f"До визита при записи: {days} дн.")
    if visit.prepaid:
        multiplier *= settings.prepaid
        reasons.append("Алдын ала төлем" if kk else "Внесена предоплата")
    if visit.confirmed:
        multiplier *= settings.confirmed
        reasons.append("Қабылдау расталды" if kk else "Визит подтверждён")
    if history.recent_change:
        multiplier *= settings.recent_change
        reasons.append("Соңғы 30 күнде жазылым өзгерді" if kk else "Отмена или перенос за 30 дней")
    if visit.start.time() < time(9) or visit.start.time() > time(19):
        multiplier *= settings.off_hours
        reasons.append(f"Қабылдау {visit.start:%H:%M}" if kk else f"Приём в {visit.start:%H:%M}")
    # Эквивалентно odds / (1 + odds), включая вырожденные случаи p=0 и p=1.
    risk = p * multiplier / (1 - p + p * multiplier)
    color = (
        "red"
        if risk * 100 >= settings.red
        else "yellow"
        if risk * 100 >= settings.yellow
        else "green"
    )
    return Risk(risk, visit.price * risk, color, tuple(reasons))


@dataclass(frozen=True)
class Event:
    patient: str
    visit: Visit
    outcome: Literal["arrived", "no_show", "cancelled", "moved"]


@dataclass(frozen=True)
class Analysis:
    branch: History
    patients: dict[str, History]
    red: float | None
    green: float | None
    forecast: float
    actual: int


def analyze(events: list[Event], until: datetime, since: datetime, settings: Settings) -> Analysis:
    """Сравнение с фактом. Сначала прогнозы всех одновременных визитов, затем их исходы."""
    recent = deque()
    attendance, misses = Counter(), Counter()
    changed = {}
    counts, absent = Counter(), Counter()
    total = 0.0
    branch_misses = 0

    def trim(at):
        nonlocal branch_misses
        while recent and recent[0].visit.start < at - timedelta(days=90):
            branch_misses -= recent.popleft().outcome == "no_show"

    def personal(uid, at):
        moved = uid in changed and changed[uid] >= at - timedelta(days=30)
        return History(attendance[uid], misses[uid], moved)

    def percent(color):
        return round(absent[color] * 100 / counts[color], 1) if counts[color] else None

    for at, group in groupby(sorted(events, key=lambda e: e.visit.start), lambda e: e.visit.start):
        if at >= until:
            break
        trim(at)
        base = History(len(recent), branch_misses).base_rate
        batch = list(group)
        for event in batch:
            if at >= since and event.outcome in {"arrived", "no_show"}:
                result = score(event.visit, personal(event.patient, at), base, settings)
                counts[result.color] += 1
                absent[result.color] += event.outcome == "no_show"
                total += result.probability
        for event in batch:
            if event.outcome in {"arrived", "no_show"}:
                recent.append(event)
                attendance[event.patient] += 1
                misses[event.patient] += event.outcome == "no_show"
                branch_misses += event.outcome == "no_show"
            else:
                changed[event.patient] = at
    trim(until)
    return Analysis(
        History(len(recent), branch_misses),
        {user: personal(user, until) for user in attendance.keys() | changed.keys()},
        percent("red"),
        percent("green"),
        round(total, 1),
        sum(absent.values()),
    )
