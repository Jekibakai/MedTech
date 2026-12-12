"""Контракт клиента МИС MyDoc.

Методы — то, что нужно сценариям ТЗ; как они ложатся на настоящий API MyDoc, решится
после получения документации (Q-01). До тех пор работает `FakeMyDocClient`.

Правила (systemPatterns.md):
- права проверяет МИС на каждый запрос — клиент передаёт пациента и клинику, а не
  фильтрует данные сам;
- `create_booking` идемпотентна по `idempotency_key`: повтор после обрыва связи
  возвращает уже созданную запись, а не вторую;
- слот перепроверяется прямо перед созданием записи (`SlotTakenError`).
"""

from datetime import date, time
from typing import Protocol

from app.integrations.mydoc.models import Booking, Clinic, Doctor, Service, Slot


class MyDocError(Exception):
    """Ошибка МИС. `code` — короткий код без внутренних деталей."""

    code = "mydoc_error"


class NotFoundError(MyDocError):
    code = "not_found"


class AccessDeniedError(MyDocError):
    code = "access_denied"


class SlotTakenError(MyDocError):
    code = "slot_taken"


class UnavailableError(MyDocError):
    """Ответ от MyDoc не получен: перед повтором — проверить статус операции."""

    code = "mydoc_unavailable"


class MyDocClient(Protocol):
    async def patient_clinics(self, patient_id: str) -> list[Clinic]:
        """Клиники, где у пациента есть записи или медданные, и клиники платформы,
        открытые для записи."""
        ...

    async def search_services(self, clinic_id: str | None, query: str) -> list[Service]: ...

    async def get_doctor(self, doctor_id: str) -> Doctor: ...

    async def get_service(self, service_id: str) -> Service: ...

    async def free_slots(
        self,
        *,
        query: str,
        day_from: date,
        day_to: date,
        time_from: time | None = None,
        time_to: time | None = None,
        clinic_id: str | None = None,
        branch_id: str | None = None,
        doctor_id: str | None = None,
    ) -> list[Slot]: ...

    async def get_slot(self, slot_id: str) -> Slot | None:
        """None — слот уже занят или снят с расписания."""
        ...

    async def create_booking(
        self, *, patient_id: str, slot_id: str, idempotency_key: str
    ) -> Booking: ...

    async def find_booking(self, *, patient_id: str, idempotency_key: str) -> Booking | None:
        """Статус операции после обрыва связи: создана ли запись по этому ключу."""
        ...

    async def patient_bookings(self, patient_id: str) -> list[Booking]: ...
