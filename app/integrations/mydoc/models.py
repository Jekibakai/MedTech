"""Данные МИС MyDoc в том виде, в котором ими пользуется шлюз.

Черновик: настоящие поля появятся после получения документации API (Q-01). Шлюз
ничего из этого не хранит — только передаёт между приложением и МИС.
"""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal


@dataclass(frozen=True, slots=True)
class Branch:
    id: str
    clinic_id: str
    name: str
    address: str


@dataclass(frozen=True, slots=True)
class Clinic:
    id: str
    name: str
    branches: tuple[Branch, ...]


@dataclass(frozen=True, slots=True)
class Service:
    id: str
    clinic_id: str
    name: str
    specialty: str
    price: Decimal | None  # None — цену уточняет администратор
    duration_minutes: int


@dataclass(frozen=True, slots=True)
class Doctor:
    id: str
    clinic_id: str
    name: str
    specialty: str
    branch_ids: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Slot:
    id: str
    clinic_id: str
    branch_id: str
    doctor_id: str
    service_id: str
    start: datetime  # с часовым поясом клиники
    duration_minutes: int
    price: Decimal | None


@dataclass(frozen=True, slots=True)
class Booking:
    id: str
    slot: Slot
    patient_id: str
    status: str  # created | confirmed | cancelled | …
    idempotency_key: str
