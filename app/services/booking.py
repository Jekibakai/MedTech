"""Подтверждение записи по кнопке «Подтвердить запись» (ТЗ стр. 3, 12, 14).

Запись создаёт MyDoc, а не ИИ. Правила (systemPatterns.md):
- ключ идемпотентности задаёт приложение — один на нажатие, повтор с тем же ключом не
  создаёт второй визит;
- ответа от MyDoc нет → сначала спросить статус операции по ключу, и только если записи
  нет — сообщить «ответ не получен» (приложение повторит с тем же ключом);
- слот занят → обновлённые варианты на тот же день, чтобы пациент выбрал другой.
"""

from dataclasses import dataclass
from datetime import date, timedelta

from app.integrations.mydoc.client import MyDocClient, SlotTakenError, UnavailableError
from app.integrations.mydoc.models import Booking, Slot

MAX_ALTERNATIVES = 5


@dataclass(frozen=True, slots=True)
class BookingOutcome:
    status: str  # booked | slot_taken | unavailable
    booking: Booking | None = None
    alternatives: tuple[Slot, ...] = ()


class BookingService:
    def __init__(self, client: MyDocClient) -> None:
        self._client = client

    async def confirm(
        self, *, patient_id: str, slot_id: str, idempotency_key: str, query: str, day: date
    ) -> BookingOutcome:
        """`query` и `day` — услуга и дата выбранного варианта: по ним ищутся замены."""
        try:
            booking = await self._client.create_booking(
                patient_id=patient_id, slot_id=slot_id, idempotency_key=idempotency_key
            )
        except SlotTakenError:
            alternatives = await self._alternatives(slot_id, query, day)
            return BookingOutcome("slot_taken", alternatives=alternatives)
        except UnavailableError:
            try:
                found = await self._client.find_booking(
                    patient_id=patient_id, idempotency_key=idempotency_key
                )
            except UnavailableError:
                found = None
            if found is not None:
                return BookingOutcome("booked", found)
            return BookingOutcome("unavailable")
        return BookingOutcome("booked", booking)

    async def _alternatives(self, slot_id: str, query: str, day: date) -> tuple[Slot, ...]:
        """Обновлённое расписание: свободное время в тот же день и следующие два дня."""
        slots = await self._client.free_slots(
            query=query, day_from=day, day_to=day + timedelta(days=2)
        )
        return tuple(s for s in slots if s.id != slot_id)[:MAX_ALTERNATIVES]
