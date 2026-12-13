"""Кабинет пациента. Все данные и статус подтверждения приходят из МИС."""

from dataclasses import dataclass
from datetime import date, timedelta

from app.integrations.mydoc.client import (
    AccessDeniedError,
    MyDocClient,
    NotFoundError,
    SlotTakenError,
    UnavailableError,
)
from app.integrations.mydoc.models import Booking, RequestContext, Slot, VisitOptions
from app.services.booking import MAX_ALTERNATIVES, BookingService


@dataclass(frozen=True, slots=True)
class BookingPreview:
    slot: Slot
    clinic: str
    branch: str
    address: str
    doctor: str
    service: str


@dataclass(frozen=True, slots=True)
class Visit:
    id: str
    slot: Slot
    status: str
    clinic: str
    branch: str
    address: str
    doctor: str
    service: str
    can_cancel: bool
    can_reschedule: bool


@dataclass(frozen=True, slots=True)
class Home:
    next_visit: Visit | None


@dataclass(frozen=True, slots=True)
class Entry:
    visit_id: str
    clinic_id: str
    branch_id: str
    date: date
    doctor: str
    conclusion: str | None
    recommendations: list[str]
    prescriptions: list[str]
    document_ids: list[str]


@dataclass(frozen=True, slots=True)
class Document:
    id: str
    clinic_id: str
    branch_id: str
    date: date
    visit_id: str | None
    name: str
    kind: str
    media_type: str


@dataclass
class PatientService:
    client: MyDocClient
    ctx: RequestContext

    def _in_branch(self, slot: Slot) -> bool:
        return slot.clinic_id == self.ctx.clinic_id and slot.branch_id == self.ctx.branch_id

    async def _details(self, slot: Slot) -> BookingPreview:
        """Визит может быть в другом филиале той же клиники: адрес — его филиала."""
        if slot.clinic_id != self.ctx.clinic_id:
            raise AccessDeniedError
        doctor = await self.client.get_doctor(slot.doctor_id)
        service = await self.client.get_service(slot.service_id)
        for clinic in await self.client.patient_clinics(self.ctx.user_id):
            if clinic.id == slot.clinic_id:
                for branch in clinic.branches:
                    if branch.id == slot.branch_id:
                        return BookingPreview(
                            slot,
                            clinic.name,
                            branch.name,
                            branch.address,
                            doctor.name,
                            service.name,
                        )
        raise AccessDeniedError

    async def visit(self, booking: Booking, options: VisitOptions | None = None) -> Visit:
        if booking.patient_id != self.ctx.user_id:
            raise AccessDeniedError
        options = options or await self.client.visit_options(self.ctx, booking)
        info = await self._details(booking.slot)
        return Visit(
            booking.id,
            booking.slot,
            booking.status,
            info.clinic,
            info.branch,
            info.address,
            info.doctor,
            info.service,
            can_cancel=options.can_cancel,
            can_reschedule=options.can_reschedule,
        )

    async def home(self) -> Home:
        booking = (await self.client.patient_home(self.ctx))["next_visit"]
        return Home(await self.visit(booking) if booking else None)

    async def visits(self, status: str | None) -> list[Visit]:
        result = []
        for booking in await self.client.patient_visits(self.ctx):
            options = await self.client.visit_options(self.ctx, booking)
            if (
                status is None
                or booking.status == status
                or (status == "upcoming" and options.upcoming)
                or (status == "past" and options.past)
            ):
                result.append(await self.visit(booking, options))
        return result

    async def change_visit(self, visit_id: str, key: str, slot_id: str | None = None) -> Visit:
        async def lookup() -> Booking | None:
            return await self.client.find_visit_operation(self.ctx, visit_id, slot_id, key)

        previous = await lookup()
        if previous:
            return await self.visit(previous)
        try:
            if slot_id is None:
                booking = await self.client.cancel_visit(self.ctx, visit_id, key)
            else:
                booking = await self.client.reschedule_visit(self.ctx, visit_id, slot_id, key)
        except UnavailableError:
            booking = await lookup()
            if booking is None:
                raise
        return await self.visit(booking)

    async def reschedule(self, visit_id: str, slot_id: str, key: str) -> Visit | list[Slot]:
        try:
            return await self.change_visit(visit_id, key, slot_id)
        except SlotTakenError:
            slot = await self.client.patient_slot(self.ctx, slot_id)
            return await self._alternatives(slot)

    async def dates(self, service_id: str, doctor_id: str, start: date, end: date) -> list[date]:
        """Дни с окнами. Настоящая МИС отдаёт их одним запросом (``available_dates``)."""
        lister = getattr(self.client, "available_dates", None)
        if lister is not None and getattr(self.client, "is_live", lambda _: False)(self.ctx):
            await self._check_doctor(service_id, doctor_id)
            return await lister(self.ctx, service_id, doctor_id, start, end)
        slots = await self.slots(service_id, doctor_id, start, end)
        return sorted({s.start.date() for s in slots})

    async def _check_doctor(self, service_id: str, doctor_id: str) -> None:
        doctors = await self.client.patient_doctors(self.ctx, service_id)
        if not any(d.id == doctor_id for d in doctors):
            raise AccessDeniedError

    async def slots(self, service_id: str, doctor_id: str, start: date, end: date) -> list[Slot]:
        await self._check_doctor(service_id, doctor_id)
        live = getattr(self.client, "service_slots", None)
        if live is not None and getattr(self.client, "is_live", lambda _: False)(self.ctx):
            return await live(self.ctx, service_id, doctor_id, start, end)
        slots = await self.client.free_slots(
            query="",
            day_from=start,
            day_to=end,
            clinic_id=self.ctx.clinic_id,
            branch_id=self.ctx.branch_id,
            doctor_id=doctor_id,
        )
        return [s for s in slots if s.service_id == service_id]

    async def preview(self, slot_id: str) -> BookingPreview | list[Slot]:
        slot = await self.client.patient_slot(self.ctx, slot_id)
        available = await self.client.get_slot(slot_id)
        if available is not None:
            return await self._details(available)
        return await self._alternatives(slot)

    async def _alternatives(self, slot: Slot) -> list[Slot]:
        day = slot.start.date()
        slots = await self.slots(slot.service_id, slot.doctor_id, day, day + timedelta(days=2))
        return [s for s in slots if s.id != slot.id and self._in_branch(s)][:MAX_ALTERNATIVES]

    async def status(self, key: str) -> Visit:
        found = await self.client.find_booking(patient_id=self.ctx.user_id, idempotency_key=key)
        if found is None:
            raise NotFoundError
        return await self.visit(found)

    async def confirm(self, slot_id: str, key: str) -> Visit | list[Slot]:
        result = await BookingService(self.client).confirm(
            patient_id=self.ctx.user_id, slot_id=slot_id, idempotency_key=key, ctx=self.ctx
        )
        if result.status == "slot_taken":
            return [s for s in result.alternatives if self._in_branch(s)]
        if result.booking is None:
            raise UnavailableError
        return await self.visit(result.booking)

    async def history(self, visit_id: str | None) -> list[Entry]:
        if visit_id is not None:
            await self.client.patient_visit(self.ctx, visit_id)
        return [
            Entry(**row)
            for row in await self.client.patient_history(self.ctx)
            if visit_id is None or row["visit_id"] == visit_id
        ]

    async def documents(self, visit_id: str | None) -> list[Document]:
        if visit_id is not None:
            await self.client.patient_visit(self.ctx, visit_id)
        return [
            Document(**row)
            for row in await self.client.patient_documents(self.ctx)
            if visit_id is None or row["visit_id"] == visit_id
        ]
