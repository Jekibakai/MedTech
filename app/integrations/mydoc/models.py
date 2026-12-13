"""Данные МИС MyDoc в том виде, в котором ими пользуется шлюз.

Черновик: настоящие поля появятся после получения документации API (Q-01). Шлюз
ничего из этого не хранит — только передаёт между приложением и МИС.
"""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import Field

Amount = Annotated[str, Field(pattern=r"^-?[0-9]+(\.[0-9]{1,2})?$")]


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
    # Минимум часов до визита, None — действие отключено клиникой.
    cancel_notice_hours: int | None = None
    reschedule_notice_hours: int | None = None


@dataclass(frozen=True, slots=True)
class VisitOptions:
    upcoming: bool
    past: bool
    can_cancel: bool
    can_reschedule: bool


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


type Role = Literal["patient", "doctor"]


@dataclass(frozen=True, slots=True)
class BranchAccess(Branch):
    features: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class ClinicAccess:
    id: str
    name: str
    branches: tuple[BranchAccess, ...]


@dataclass(frozen=True, slots=True)
class RoleAccess:
    role: Role
    clinics: tuple[ClinicAccess, ...]


@dataclass(frozen=True, slots=True)
class Access:
    user_id: str
    roles: tuple[RoleAccess, ...]


@dataclass(frozen=True, slots=True)
class RequestContext:
    user_id: str  # чьи данные: сам пациент или ребёнок в семейном кабинете (6.7)
    role: Role
    clinic_id: str
    branch_id: str
    features: tuple[str, ...]
    # Кто действует: законный представитель, если открыт профиль ребёнка; иначе None.
    acting_user_id: str | None = None


@dataclass(frozen=True, slots=True)
class Guardianship:
    """Связь «законный представитель → ребёнок» из МИС. Без подтверждения — доступа нет."""

    child_id: str
    name: str
    birth_year: int
    verified: bool
    scope: tuple[str, ...]  # функции, которые клиника разрешила представителю


@dataclass(frozen=True, slots=True)
class VisitSummary:
    id: str
    slot: Slot
    status: str


@dataclass(frozen=True, slots=True)
class ContextOverview:
    context: RequestContext
    services: list[Service]
    visits: list[VisitSummary]


@dataclass(frozen=True, slots=True, repr=False)
class SignatureImages:
    signature: bytes
    stamp: bytes


@dataclass(frozen=True, slots=True)
class FamilyProfile:
    id: str
    name: str
    verified: bool
