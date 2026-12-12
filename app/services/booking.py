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

from app.integrations.mydoc.client import (
    AccessDeniedError,
    MyDocClient,
    MyDocValidationError,
    SlotTakenError,
    UnavailableError,
)
from app.integrations.mydoc.models import Booking, RequestContext, Slot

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
        self,
        *,
        patient_id: str,
        slot_id: str,
        idempotency_key: str,
        ctx: RequestContext | None = None,
        query: str = "",
        day: date | None = None,
    ) -> BookingOutcome:
        """В кабинете условия слота берём из МИС, в чате по query и day ищем замены."""
        if ctx and (ctx.user_id != patient_id or ctx.role != "patient"):
            raise AccessDeniedError

        async def lookup() -> Booking | None:
            booking = await self._client.find_booking(
                patient_id=patient_id, idempotency_key=idempotency_key
            )
            if booking is not None:
                if booking.patient_id != patient_id:
                    raise AccessDeniedError
                if ctx and (booking.slot.clinic_id, booking.slot.branch_id) != (
                    ctx.clinic_id,
                    ctx.branch_id,
                ):
                    raise AccessDeniedError
                if booking.slot.id != slot_id:
                    raise MyDocValidationError
            return booking

        # При повторе слот может уже отсутствовать в расписании.
        try:
            existing = await lookup()
        except UnavailableError:
            return BookingOutcome("unavailable")
        if existing:
            return BookingOutcome("booked", existing)

        slot = await self._client.patient_slot(ctx, slot_id) if ctx else None
        try:
            booking = await self._client.create_booking(
                patient_id=patient_id, slot_id=slot_id, idempotency_key=idempotency_key
            )
        except SlotTakenError:
            if slot:
                day = slot.start.date()
                query = (await self._client.get_service(slot.service_id)).name
            if day is None:
                return BookingOutcome("slot_taken")
            slots = await self._client.free_slots(
                query=query,
                day_from=day,
                day_to=day + timedelta(days=2),
                clinic_id=ctx.clinic_id if ctx else None,
                branch_id=ctx.branch_id if ctx else None,
            )
            alternatives = tuple(
                s
                for s in slots
                if s.id != slot_id and (not slot or s.service_id == slot.service_id)
            )
            return BookingOutcome("slot_taken", alternatives=alternatives[:MAX_ALTERNATIVES])
        except UnavailableError:
            try:
                booking = await lookup()
            except UnavailableError:
                return BookingOutcome("unavailable")
            if booking is None:
                return BookingOutcome("unavailable")
        return BookingOutcome("booked", booking)
