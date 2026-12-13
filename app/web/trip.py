"""W07. Перебор коротких маршрутов по вымышленной МИС одного города."""

from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from app.domain.planner import ALMATY, BranchRules, Identifier, PlannerInput, end
from app.integrations.mydoc.fake import FakeMyDocClient
from app.integrations.mydoc.models import Slot

Minutes = Annotated[int, Field(ge=0, le=720)]
Place = Annotated[str, Field(min_length=1, max_length=80)]


class TripQuery(PlannerInput):
    city: Literal["Петропавловск"] = "Петропавловск"
    day: date
    origin: Place
    destination: Place
    transport: Literal["bus", "taxi", "car", "walk"]
    arrival: time
    departure: time
    reserve: Minutes
    to_first: Minutes | None = None
    between: Minutes | None = None
    to_stop: Minutes | None = None
    travel_cost: int | None = Field(None, ge=0, le=1000000)
    service_ids: tuple[Identifier, ...] = Field(min_length=1, max_length=5)
    sort: Literal["time", "price", "changes"] = "time"

    @model_validator(mode="after")
    def constraints(self) -> Self:
        for value in self.arrival, self.departure:
            if value.tzinfo or value.second or value.microsecond:
                raise ValueError("Укажите местное время с точностью до минуты")
        if self.arrival >= self.departure:
            raise ValueError("Проверьте время обратной поездки")
        if len(set(self.service_ids)) != len(self.service_ids):
            raise ValueError("Выберите разные услуги")
        return self


def seed_trip(client: FakeMyDocClient) -> None:
    """Второй филиал в сценарии из §11. Существующее окно не перезаписываем."""
    slot_id = "s-arai-north-1222-1000"
    if not any(s.id == slot_id for s in client.slots):
        client.slots.append(
            Slot(
                slot_id,
                "arai",
                "arai-north",
                "erlan",
                "arai-therapist",
                datetime(2026, 12, 22, 10, tzinfo=ALMATY),
                30,
                Decimal(12000),
            )
        )


def route(query: TripQuery, slots: list[Slot], rules: dict[str, BranchRules]) -> dict:
    """На каждом этапе считаем свободные минуты до следующего ограничения."""
    cursor = datetime.combine(query.day, query.arrival, ALMATY)
    previous = None
    transfers = 0
    steps = []
    ordered = sorted(slots, key=lambda s: s.start)
    constraints = set()
    for slot in ordered:
        branch = rules.get(slot.branch_id)
        if not branch or slot.id in branch.blocked_slots or slot.duration_minutes <= 0:
            return {"reason": "no_slots"}
        constraints.update(branch.must_precede)
        window = branch.windows.get(slot.service_id)
        if window and (slot.start.time() < window[0] or end(slot).time() > window[1]):
            return {"reason": "preparation"}
    seen = set()
    for slot in ordered:
        if any((slot.service_id, earlier) in constraints for earlier in seen):
            return {"reason": "order"}
        seen.add(slot.service_id)
        if previous is None:
            travel = query.to_first
        elif previous.branch_id == slot.branch_id:
            travel = rules[slot.branch_id].transfer(previous, slot)
        else:
            transfers += 1
            travel = query.between
        if travel is None:
            return {"reason": "missing_travel"}
        # В демо время регистрации учитывает подготовку в кабинете.
        check_in = 15 if slot.service_id.endswith("-lab") else 10
        earliest = cursor + timedelta(minutes=travel + check_in)
        margin = (slot.start - earliest) // timedelta(minutes=1)
        if margin < 0:
            return {"reason": "visit", "at": slot.start.strftime("%H:%M"), "margin_minutes": margin}
        cursor = end(slot)
        previous = slot
        steps.append(
            {
                "slot_id": slot.id,
                "service_id": slot.service_id,
                "doctor_id": slot.doctor_id,
                "branch_id": slot.branch_id,
                "start": slot.start.isoformat(),
                "end": cursor.isoformat(),
                "travel": travel,
                "registration": check_in,
                "earliest": earliest.strftime("%H:%M"),
                "price": str(slot.price) if slot.price is not None else None,
            }
        )
    if query.to_stop is None:
        return {"reason": "missing_travel"}
    at_stop = cursor + timedelta(minutes=query.to_stop)
    limit = datetime.combine(query.day, query.departure, ALMATY)
    margin = (limit - at_stop) // timedelta(minutes=1) - query.reserve
    total = sum((s.price or Decimal(0)) for s in slots)
    return {
        "reason": "return" if margin < 0 else None,
        "steps": steps,
        "changes": transfers,
        "at_stop": at_stop.strftime("%H:%M"),
        "margin_minutes": margin,
        "total": str(total) if all(s.price is not None for s in slots) else None,
        "travel_cost": query.travel_cost,
    }
