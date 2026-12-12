"""Кнопка «Подтвердить запись»: без дублей, с заменой занятого времени (ТЗ стр. 3, 12)."""

from dataclasses import dataclass
from datetime import date

from app.integrations.mydoc.client import UnavailableError
from app.integrations.mydoc.fake import FakeMyDocClient
from app.services.booking import BookingService

DAY = date(2026, 12, 16)


async def confirm(client: FakeMyDocClient, key: str = "k-1", slot: str = "s-arai-1216-1030"):
    return await BookingService(client).confirm(
        patient_id="aliya", slot_id=slot, idempotency_key=key, query="терапевт", day=DAY
    )


async def test_booking_is_created_once_per_key() -> None:
    client = FakeMyDocClient()
    first = await confirm(client)
    again = await confirm(client)  # повторное нажатие после обрыва связи
    assert first.status == again.status == "booked"
    assert first.booking == again.booking and len(client.bookings) == 1
    assert client.calls.count("create_booking") == 1


async def test_taken_slot_returns_fresh_alternatives() -> None:
    client = FakeMyDocClient()
    client.take("s-arai-1216-1030")
    outcome = await confirm(client)
    assert outcome.status == "slot_taken" and outcome.booking is None
    ids = [s.id for s in outcome.alternatives]
    assert "s-arai-1216-1030" not in ids and "s-samal-1216-1130" in ids


@dataclass
class FlakyClient(FakeMyDocClient):
    """MyDoc создал запись, но ответ потерялся."""

    lost: bool = True

    async def create_booking(self, *, patient_id: str, slot_id: str, idempotency_key: str):
        booking = await super().create_booking(
            patient_id=patient_id, slot_id=slot_id, idempotency_key=idempotency_key
        )
        if self.lost:
            raise UnavailableError("timeout")
        return booking


async def test_lost_answer_is_resolved_by_checking_the_status() -> None:
    client = FlakyClient()
    outcome = await confirm(client)
    assert outcome.status == "booked" and len(client.bookings) == 1


async def test_no_answer_and_no_booking_is_reported() -> None:
    class Down(FakeMyDocClient):
        async def create_booking(self, **_: str):
            raise UnavailableError("down")

    outcome = await confirm(Down())
    assert outcome.status == "unavailable"
