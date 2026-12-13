"""Расчёт прогноза лаборатории и распределение мест без обращения к МИС."""

from datetime import date, datetime, time, timedelta
from itertools import combinations
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.integrations.mydoc.models import Slot


class Rule(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    source: str = Field(default="Арай", min_length=1, max_length=80)
    valid_from: date = date(2026, 12, 1)
    valid_to: date = date(2026, 12, 31)
    unit: Literal["hours", "working_days", "calendar_days"] = "hours"
    start: Literal["finish", "collection"] = "finish"
    duration: int | None = Field(default=24, ge=0, le=365)
    upper: int | None = Field(default=None, ge=0, le=365)
    cutoff: time | None = None
    publication: time | None = None
    closed: list[date] | None = Field(default=None, max_length=366)
    exclude_collection: bool = True
    transfer_minutes: int = Field(default=0, ge=0, le=1440)
    publication_minutes: int = Field(default=0, ge=0, le=1440)
    buffer_minutes: int = Field(default=0, ge=0, le=1440)
    preparation_known: bool = True
    allow_late: bool = False
    expected_version: int = Field(default=3, ge=0)

    @model_validator(mode="after")
    def validate_period(self):
        if self.valid_from > self.valid_to:
            raise ValueError("period")
        if self.upper is not None and (self.duration is None or self.duration > self.upper):
            raise ValueError("duration")
        if any(t and t.tzinfo for t in (self.cutoff, self.publication)):
            raise ValueError("local time")
        return self


def ready(rule: Rule, slot: Slot, duration: int) -> datetime | None:
    """Для рабочих дней нужен явный календарь. Суббота и воскресенье закрыты."""
    start = slot.start
    if rule.start == "finish":
        start += timedelta(minutes=slot.duration_minutes)
    start += timedelta(minutes=rule.transfer_minutes)
    if rule.cutoff and start.time() > rule.cutoff:
        start = (start + timedelta(days=1)).replace(hour=0, minute=0, second=0)
    if rule.unit == "hours":
        end = start + timedelta(hours=duration)
    else:
        if not rule.publication or (rule.unit == "working_days" and rule.closed is None):
            return None

        def open_day(day):
            return rule.unit == "calendar_days" or (
                day.weekday() < 5 and day not in (rule.closed or ())
            )

        day = start.date()
        if not rule.exclude_collection and open_day(day):
            duration = max(0, duration - 1)
        while duration > 0 or not open_day(day):
            day += timedelta(days=1)
            if open_day(day):
                duration = max(0, duration - 1)
        end = datetime.combine(day, rule.publication, tzinfo=start.tzinfo)
        if end < start:
            return None
    return end + timedelta(minutes=rule.publication_minutes)


def forecast(rule: Rule, slot: Slot, deadline: datetime | None) -> dict:
    result = dict(
        slot_id=slot.id,
        start=slot.start.isoformat(),
        duration=slot.duration_minutes,
        price=int(slot.price) if slot.price is not None else None,
        ready_at=None,
        ready_from=None,
        ready_to=None,
        margin_minutes=None,
        state="unknown",
        reason="missing_rule",
    )
    if not rule.valid_from <= slot.start.date() <= rule.valid_to or rule.duration is None:
        return result
    early = ready(rule, slot, rule.duration)
    late = ready(rule, slot, rule.upper if rule.upper is not None else rule.duration)
    if not early or not late:
        return result | {"reason": "calendar"}
    if early == late:
        result.update(ready_at=late.isoformat())
    else:
        result.update(ready_from=early.isoformat(), ready_to=late.isoformat())
    if deadline is None:
        return result | {"reason": "deadline"}
    due = deadline - timedelta(minutes=rule.buffer_minutes)
    result.update(margin_minutes=int((due - late).total_seconds() // 60))
    if not rule.preparation_known:
        return result | {"reason": "preparation"}
    if late <= due:
        return result | {"state": "fits", "reason": "within_deadline"}
    if early > due:
        return result | {"state": "late", "reason": "after_deadline"}
    return result | {"reason": "uncertain"}


def end(slot: Slot) -> datetime:
    return slot.start + timedelta(minutes=slot.duration_minutes)


def overlaps(a: Slot, b: Slot) -> bool:
    return a.start < end(b) and b.start < end(a)


def conflicts(a: Slot, b: Slot) -> bool:
    # У процедурного кабинета ID ресурса совпадает с ID сотрудника.
    return a.id == b.id or (a.doctor_id == b.doctor_id and overlaps(a, b))


def allocate(candidates: dict[str, list[Slot]], greedy: bool = False) -> dict[str, Slot]:
    """Порядок словаря — приоритет, порядок списка — предпочтения.

    Увеличивающие пути оставляют ранее обслуженных в подборе. У конфликтующих
    ресурсов одна из двух вершин обязательно исключена. Ветвимся только на
    фактических конфликтах в максимальном паросочетании (малые выдачи демо).
    """
    if greedy:
        selected = {}
        for req, slots in candidates.items():
            for slot in slots:
                if not any(conflicts(slot, s) for s in selected.values()):
                    selected[req] = slot
                    break
        return selected

    def score(result):
        return (
            len(result),
            [req in result for req in candidates],
            [-options.index(result[req]) for req, options in candidates.items() if req in result],
        )

    def solve(skip: set[str]):
        owners: dict[Slot, str] = {}

        def augment(req: str, seen: set[Slot]):
            for slot in sorted(candidates[req], key=lambda s: s in owners):
                if slot in seen or slot.id in skip:
                    continue
                seen.add(slot)
                if slot not in owners or augment(owners[slot], seen):
                    owners[slot] = req
                    return True
            return False

        for req in candidates:
            augment(req, set())
        for a, b in combinations(owners, 2):
            if conflicts(a, b):
                return max(solve(skip | {a.id}), solve(skip | {b.id}), key=score)
        return {req: slot for slot, req in owners.items()}

    return solve(set())
