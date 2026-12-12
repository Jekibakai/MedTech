"""Демо-МИС в памяти: две клиники из ТЗ, пока нет доступа к API MyDoc (Q-01, Q-02).

Данные вымышлены (ТЗ стр. 1): Алия, терапевт Дана Омарова, клиники «Арай» и «Самал»,
16 декабря «Арай» 10:30 и «Самал» 11:30 (дешевле), контрольный анализ 22 декабря 09:00.
Используется в тестах и в локальной разработке (`MYDOC_USE_FAKE=true`).
"""

from dataclasses import dataclass, field, replace
from datetime import date, datetime, time
from decimal import Decimal
from zoneinfo import ZoneInfo

from app.integrations.mydoc.client import NotFoundError, SlotTakenError
from app.integrations.mydoc.models import Booking, Branch, Clinic, Doctor, Service, Slot

ALMATY = ZoneInfo("Asia/Almaty")
YEAR = 2026


def _at(month: int, day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(YEAR, month, day, hour, minute, tzinfo=ALMATY)


def demo_clinics() -> list[Clinic]:
    return [
        Clinic(
            "arai",
            "Арай",
            (Branch("arai-center", "arai", "Центральный филиал", "ул. Абая, 10"),),
        ),
        Clinic(
            "samal",
            "Самал",
            (Branch("samal-main", "samal", "Филиал на Самале", "мкр. Самал-2, 5"),),
        ),
    ]


def demo_services() -> list[Service]:
    return [
        Service("arai-therapist", "arai", "Приём терапевта", "терапевт", Decimal(12000), 30),
        Service("samal-therapist", "samal", "Приём терапевта", "терапевт", Decimal(9000), 30),
        Service("arai-lab", "arai", "Контрольный анализ крови", "анализ", Decimal(4500), 15),
        Service("samal-lab", "samal", "Контрольный анализ крови", "анализ", Decimal(5200), 15),
    ]


def demo_doctors() -> list[Doctor]:
    return [
        Doctor("dana", "arai", "Дана Омарова", "терапевт", ("arai-center",)),
        Doctor("aidos", "samal", "Айдос Серикбаев", "терапевт", ("samal-main",)),
        Doctor("lab-arai", "arai", "Процедурный кабинет", "анализ", ("arai-center",)),
        Doctor("lab-samal", "samal", "Процедурный кабинет", "анализ", ("samal-main",)),
    ]


def demo_slots() -> list[Slot]:
    p = Decimal
    return [
        Slot("s-arai-1216-1030", "arai", "arai-center", "dana", "arai-therapist",
             _at(12, 16, 10, 30), 30, p(12000)),
        Slot("s-arai-1216-1500", "arai", "arai-center", "dana", "arai-therapist",
             _at(12, 16, 15, 0), 30, p(12000)),
        Slot("s-samal-1216-1130", "samal", "samal-main", "aidos", "samal-therapist",
             _at(12, 16, 11, 30), 30, p(9000)),
        Slot("s-arai-1219-1000", "arai", "arai-center", "dana", "arai-therapist",
             _at(12, 19, 10, 0), 30, p(12000)),
        Slot("s-arai-1222-0900", "arai", "arai-center", "lab-arai", "arai-lab",
             _at(12, 22, 9, 0), 15, p(4500)),
        Slot("s-samal-1222-1000", "samal", "samal-main", "lab-samal", "samal-lab",
             _at(12, 22, 10, 0), 15, p(5200)),
    ]  # fmt: skip


@dataclass
class FakeMyDocClient:
    clinics: list[Clinic] = field(default_factory=demo_clinics)
    services: list[Service] = field(default_factory=demo_services)
    doctors: list[Doctor] = field(default_factory=demo_doctors)
    slots: list[Slot] = field(default_factory=demo_slots)
    bookings: list[Booking] = field(default_factory=list)
    taken: set[str] = field(default_factory=set)
    calls: list[str] = field(default_factory=list)

    async def patient_clinics(self, patient_id: str) -> list[Clinic]:
        self.calls.append("patient_clinics")
        return list(self.clinics)

    async def search_services(self, clinic_id: str | None, query: str) -> list[Service]:
        self.calls.append("search_services")
        words = query.casefold().split()
        return [
            s
            for s in self.services
            if (clinic_id is None or s.clinic_id == clinic_id)
            and (not words or any(w in s.name.casefold() or w in s.specialty for w in words))
        ]

    async def get_doctor(self, doctor_id: str) -> Doctor:
        for doctor in self.doctors:
            if doctor.id == doctor_id:
                return doctor
        raise NotFoundError(doctor_id)

    async def get_service(self, service_id: str) -> Service:
        for service in self.services:
            if service.id == service_id:
                return service
        raise NotFoundError(service_id)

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
    ) -> list[Slot]:
        self.calls.append("free_slots")
        services = {s.id for s in await self.search_services(clinic_id, query)}
        found = []
        for slot in self.slots:
            local = slot.start.astimezone(ALMATY)
            if (
                slot.id in self.taken
                or slot.service_id not in services
                or not day_from <= local.date() <= day_to
                or (time_from is not None and local.time() < time_from)
                or (time_to is not None and local.time() > time_to)
                or (branch_id is not None and slot.branch_id != branch_id)
                or (doctor_id is not None and slot.doctor_id != doctor_id)
            ):
                continue
            found.append(slot)
        return sorted(found, key=lambda s: s.start)

    async def get_slot(self, slot_id: str) -> Slot | None:
        self.calls.append("get_slot")
        if slot_id in self.taken:
            return None
        return next((s for s in self.slots if s.id == slot_id), None)

    async def create_booking(
        self, *, patient_id: str, slot_id: str, idempotency_key: str
    ) -> Booking:
        self.calls.append("create_booking")
        existing = await self.find_booking(patient_id=patient_id, idempotency_key=idempotency_key)
        if existing is not None:
            return existing
        slot = await self.get_slot(slot_id)
        if slot is None:
            raise SlotTakenError(slot_id)
        booking = Booking(
            f"b-{len(self.bookings) + 1}", slot, patient_id, "created", idempotency_key
        )
        self.bookings.append(booking)
        self.taken.add(slot_id)
        return booking

    async def find_booking(self, *, patient_id: str, idempotency_key: str) -> Booking | None:
        return next(
            (
                b
                for b in self.bookings
                if b.patient_id == patient_id and b.idempotency_key == idempotency_key
            ),
            None,
        )

    async def patient_bookings(self, patient_id: str) -> list[Booking]:
        return [b for b in self.bookings if b.patient_id == patient_id]

    def take(self, slot_id: str) -> None:
        """Тест: слот занял кто-то другой."""
        self.taken.add(slot_id)

    def move(self, slot_id: str, start: datetime) -> None:
        """Тест: администратор перенёс время."""
        self.slots = [replace(s, start=start) if s.id == slot_id else s for s in self.slots]
