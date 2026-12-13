"""Подбор в одном филиале. Цены, ресурсы и правила всегда приходят из МИС."""

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Annotated, Literal, Self
from uuid import uuid4
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.integrations.mydoc.models import Booking, Slot

Identifier = Annotated[str, StringConstraints(min_length=1, max_length=160, pattern=r"^\S+$")]
Match = Literal["order", "code", "name"]
ALMATY = ZoneInfo("Asia/Almaty")


class PlannerInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)


class PlanQuery(PlannerInput):
    service_ids: tuple[Identifier, ...] = Field(min_length=2, max_length=5)
    date_from: date
    date_to: date
    morning_only: bool = False
    max_total: int | None = Field(None, ge=0, le=100000000, strict=True)
    max_break: int | None = Field(None, ge=0, le=1440, strict=True)
    earliest_start: time | None = None
    latest_end: time | None = None
    preferred_end: time | None = None
    priority: Literal["duration", "price"] = "duration"

    @model_validator(mode="after")
    def check_query(self) -> Self:
        if not 0 <= (self.date_to - self.date_from).days < 31:
            raise ValueError("Укажите период от 1 до 31 дня")
        if len(set(self.service_ids)) != len(self.service_ids):
            raise ValueError("Выберите разные услуги")
        for t in (self.earliest_start, self.latest_end, self.preferred_end):
            if t and (t.tzinfo or t.second or t.microsecond):
                raise ValueError("Требуется локальное время с точностью до минуты")
        if self.earliest_start and self.latest_end and self.earliest_start >= self.latest_end:
            raise ValueError("Время окончания должно быть позже начала")
        return self


class PlanStep(BaseModel):
    slot_id: str
    service_id: str
    service: str
    doctor_id: str
    doctor: str
    room: str
    start: datetime
    end: datetime
    price: str | None
    visit_id: str | None
    break_minutes: int
    transfer_minutes: int


class VisitPlan(BaseModel):
    plan_id: str
    clinic_id: str
    branch_id: str
    steps: list[PlanStep]
    duration_minutes: int
    total_price: str | None
    new_price: str | None
    meets_preference: bool
    partial_possible: bool


class PlanSearch(BaseModel):
    plans: list[VisitPlan]
    timezone: str
    morning_start: time
    morning_end: time
    reason: Literal["no_combination"] | None = None


class PlanConfirmation(PlannerInput):
    plan_id: Identifier
    reuse_visit_ids: tuple[Identifier, ...] = Field(default=(), max_length=5)
    allow_partial: bool = Field(default=False, strict=True)


class PlanOutcome(BaseModel):
    plan_id: str
    status: Literal["completed", "changed", "partial", "pending"]
    visit_ids: list[str]
    created_visit_ids: list[str]
    remaining_slot_ids: list[str]
    alternatives: list[VisitPlan] = Field(default_factory=list)


class DuplicateCheck(PlannerInput):
    slot_id: Identifier
    cross_clinic: bool = Field(default=False, strict=True)
    task_id: Identifier | None = None


class VisitWarning(BaseModel):
    visit_id: str
    clinic_id: str
    branch_id: str
    clinic: str
    branch: str
    start: datetime
    service: str
    doctor: str
    price: str | None
    can_reschedule: bool
    match: Match | None
    overlap: bool


class DuplicateResult(BaseModel):
    scope: Literal["clinic", "authorized"]
    warnings: list[VisitWarning]


@dataclass
class BranchRules:
    timezone: ZoneInfo = ALMATY
    morning_start: time = time(6)
    morning_end: time = time(12)
    default_transfer: int = 15
    rooms: dict[str, str] = field(default_factory=dict)
    transfers: dict[tuple[str, str], int] = field(default_factory=dict)
    must_precede: set[tuple[str, str]] = field(default_factory=set)
    blocked_slots: set[str] = field(default_factory=set)
    windows: dict[str, tuple[time, time]] = field(default_factory=dict)

    def room(self, slot: Slot) -> str:
        return self.rooms.get(slot.service_id, slot.doctor_id)

    def transfer(self, left: Slot, right: Slot) -> int:
        pair = (self.room(left), self.room(right))
        return self.transfers.get(pair, self.default_transfer)


def end(slot: Slot) -> datetime:
    return slot.start + timedelta(minutes=slot.duration_minutes)


def overlaps(left: Slot, right: Slot) -> bool:
    return left.start < end(right) and right.start < end(left)


@dataclass
class Inventory:
    branch_id: str
    rules: BranchRules
    now: datetime
    services: dict[str, str]
    doctors: dict[str, str]
    slots: list[Slot]
    visits: list[Booking]


@dataclass(frozen=True)
class Candidate:
    slot: Slot
    visit_id: str | None


def allowed(q: PlanQuery, inventory: Inventory, candidate: Candidate) -> bool:
    s = candidate.slot
    rules = inventory.rules
    start = s.start.astimezone(rules.timezone)
    finish = end(s).astimezone(rules.timezone)
    if (
        s.service_id not in q.service_ids
        or s.service_id not in inventory.services
        or s.branch_id != inventory.branch_id
        or s.doctor_id not in inventory.doctors
        or s.id in rules.blocked_slots
        or s.duration_minutes <= 0
        or s.start <= inventory.now
        or not q.date_from <= start.date() <= q.date_to
        or start.date() != finish.date()
    ):
        return False
    if q.morning_only and not (
        start.time() >= rules.morning_start and finish.time() <= rules.morning_end
    ):
        return False
    if q.earliest_start and start.time() < q.earliest_start:
        return False
    if q.latest_end and finish.time() > q.latest_end:
        return False
    if window := rules.windows.get(s.service_id):
        if start.time() < window[0] or finish.time() > window[1]:
            return False
    for b in inventory.visits:
        if candidate.visit_id == b.id:
            continue
        other = b.slot
        if overlaps(s, other):
            return False
        if s.branch_id == other.branch_id:
            first, second = sorted((s, other), key=lambda x: x.start)
            if end(first) + timedelta(minutes=rules.transfer(first, second)) > second.start:
                return False
    return True


def price(path: tuple[Candidate, ...]) -> Decimal | None:
    total = Decimal(0)
    for leg in path:
        if leg.slot.price is None:
            return None
        total += leg.slot.price
    return total


def rank(q: PlanQuery, rules: BranchRules, path: tuple[Candidate, ...]) -> tuple:
    first = path[0].slot.start
    finish = end(path[-1].slot)
    late = (
        q.preferred_end is not None and finish.astimezone(rules.timezone).time() > q.preferred_end
    )
    amount = price(path)
    cost = (amount is None, amount or Decimal(0))
    duration = finish - first
    primary = (cost, duration) if q.priority == "price" else (duration, cost)
    return late, *primary, first, tuple(c.slot.id for c in path)


def present(q: PlanQuery, inventory: Inventory, path: tuple[Candidate, ...]) -> VisitPlan:
    rules = inventory.rules
    steps = []
    previous = None
    for leg in path:
        slot = leg.slot
        steps.append(
            PlanStep(
                slot_id=slot.id,
                service_id=slot.service_id,
                service=inventory.services[slot.service_id],
                doctor_id=slot.doctor_id,
                doctor=inventory.doctors[slot.doctor_id],
                room=rules.room(slot),
                start=slot.start.astimezone(rules.timezone),
                end=end(slot).astimezone(rules.timezone),
                price=str(slot.price) if slot.price is not None else None,
                visit_id=leg.visit_id,
                break_minutes=(
                    int((slot.start - end(previous)).total_seconds() // 60) if previous else 0
                ),
                transfer_minutes=rules.transfer(previous, slot) if previous else 0,
            )
        )
        previous = slot
    new = tuple(c for c in path if c.visit_id is None)
    total = price(path)
    additional = price(new)
    return VisitPlan(
        plan_id=str(uuid4()),
        clinic_id=path[0].slot.clinic_id,
        branch_id=path[0].slot.branch_id,
        steps=steps,
        duration_minutes=int((steps[-1].end - steps[0].start).total_seconds() // 60),
        total_price=str(total) if total is not None else None,
        new_price=str(additional) if additional is not None else None,
        meets_preference=q.preferred_end is None or steps[-1].end.time() <= q.preferred_end,
        partial_possible=len(new) > 1,
    )


def optimize(
    q: PlanQuery, inventory: Inventory, *, only_slots: set[str] | None = None
) -> list[VisitPlan]:
    """Кратчайшие пути по времени. Состояние — последняя процедура и набор уже пройденных.

    Для каждого состояния хватает трёх лучших префиксов с известной и неизвестной
    ценой и трёх наиболее коротких на случай, если следующий шаг не имеет цены.
    """
    rules = inventory.rules
    by_day: dict[date, list[Candidate]] = defaultdict(list)
    # Если услуга уже забронирована на выбранное число, предлагаем сохранить её.
    fixed = {
        (b.slot.start.astimezone(rules.timezone).date(), b.slot.service_id)
        for b in inventory.visits
        if b.slot.branch_id == inventory.branch_id and b.slot.service_id in q.service_ids
    }
    candidates = [
        Candidate(b.slot, b.id) for b in inventory.visits if b.slot.branch_id == inventory.branch_id
    ]
    for s in inventory.slots:
        if (s.start.astimezone(rules.timezone).date(), s.service_id) not in fixed:
            candidates.append(Candidate(s, None))
    for c in candidates:
        if only_slots is not None and c.slot.id not in only_slots:
            continue
        if allowed(q, inventory, c):
            by_day[c.slot.start.astimezone(rules.timezone).date()].append(c)
    results = []
    selected = frozenset(q.service_ids)
    dependencies = {
        s: frozenset(a for a, b in rules.must_precede if b == s and a in selected) for s in selected
    }
    for legs in by_day.values():
        if not selected.issubset(c.slot.service_id for c in legs):
            continue
        prefixes = []
        for leg in sorted(legs, key=lambda c: c.slot.start):
            service = leg.slot.service_id
            groups = defaultdict(list)
            if not dependencies[service]:
                groups[frozenset((service,))].append((leg,))
            for seen, path in prefixes:
                if service in seen or not dependencies[service] <= seen:
                    continue
                last = path[-1].slot
                if end(last) + timedelta(minutes=rules.transfer(last, leg.slot)) > leg.slot.start:
                    continue
                if q.max_break is not None and leg.slot.start - end(last) > timedelta(
                    minutes=q.max_break
                ):
                    continue
                groups[seen | {service}].append((*path, leg))
            for seen, paths in groups.items():
                if q.max_total is not None:
                    paths = [
                        p for p in paths if (cost := price(p)) is not None and cost <= q.max_total
                    ]
                best = sorted(paths, key=lambda p: rank(q, rules, p))[:3]
                if seen == selected:
                    results.extend(best)
                    continue
                # Если будущая цена неизвестна, порядок будет зависеть лишь от длительности.
                shortest = sorted(
                    paths, key=lambda p: (-p[0].slot.start.timestamp(), tuple(c.slot.id for c in p))
                )[:3]
                # A longer prefix may be the only affordable one after the last step.
                if q.max_total is not None:
                    prefixes.extend((seen, p) for p in paths)
                else:
                    prefixes.extend((seen, p) for p in dict.fromkeys(best + shortest))
    return [
        present(q, inventory, path) for path in sorted(results, key=lambda p: rank(q, rules, p))[:3]
    ]
