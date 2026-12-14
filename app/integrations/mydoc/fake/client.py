"""Демо-клиент. Один экземпляр на приложение, отдельный экземпляр на тест."""

import secrets
import sys
from collections.abc import AsyncIterator
from dataclasses import replace
from datetime import date, datetime, time
from time import monotonic

from app.domain import follow_up as care
from app.domain.digitization import Digitization, ReviewDigitization
from app.domain.lab_trends import LabValues
from app.integrations.mydoc.client import (
    AccessDeniedError,
    InvalidCredentialsError,
    MyDocValidationError,
    NotFoundError,
    SlotTakenError,
    UploadResult,
)
from app.integrations.mydoc.models import (
    Access,
    Booking,
    BranchAccess,
    Clinic,
    ClinicAccess,
    ContextOverview,
    Doctor,
    FamilyProfile,
    Guardianship,
    RequestContext,
    Role,
    RoleAccess,
    Service,
    SignatureImages,
    Slot,
    VisitOptions,
    VisitSummary,
)

from . import finance, patient, uploads
from .care_commands import CareCabinet
from .check_ins import dispatch_due
from .clinic_care import ClinicCareMixin
from .doctor import DoctorCabinet, templates
from .faults import mis_call
from .identity import IdentityMixin
from .intake import IntakeMixin
from .opinions import OpinionsMixin
from .patient import DEMO_VISITS
from .planner import FakePlannerMixin
from .sharing import SharingMixin
from .store import ALMATY, DemoStore
from .visit_support import VisitSupportMixin
from .voice import VoiceMixin

CODE_TTL = 180


class FakeMyDocClient(
    SharingMixin,
    OpinionsMixin,
    IdentityMixin,
    VoiceMixin,
    FakePlannerMixin,
    VisitSupportMixin,
    IntakeMixin,
    ClinicCareMixin,
    DemoStore,
):
    @classmethod
    def with_visits(cls) -> "FakeMyDocClient":
        client = cls()
        for patient_id, slot_id in DEMO_VISITS:
            slot = next(s for s in client.slots if s.id == slot_id)
            client.taken.add(slot_id)
            client.bookings.append(
                Booking(f"visit-{slot_id}", slot, patient_id, "confirmed", slot_id)
            )
        patient.seed_history(client)
        past = next(b.slot for b in client.bookings if b.id == "visit-past-s-arai-1216-1030")
        child_slot = replace(past, id="past-child", start=past.start.replace(hour=9))
        client.bookings.append(
            Booking("child-checkup", child_slot, "amina", "completed", "past-child")
        )
        client.patient_files["child-note"] = (
            "child-checkup",
            "certificate",
            "Справка · Амина",
            "Плановый осмотр завершён. Жоспарлы тексеру аяқталды.",
        )
        client.care.seed()
        client.support.seed(client.bookings)
        finance.seed(client)
        return client

    @mis_call
    async def family_profiles(self, ctx: RequestContext) -> list[FamilyProfile]:
        patient.check_access(self, ctx, "visits")
        return list(self.representatives.get((ctx.user_id, ctx.clinic_id, ctx.branch_id), ()))

    @mis_call
    async def family_context(self, ctx: RequestContext, child_id: str) -> RequestContext:
        profiles = await self.family_profiles(ctx)
        if not any(p.id == child_id and p.verified for p in profiles):
            raise AccessDeniedError
        grants = self.grants.get(child_id, {}).get("patient", {}).get(ctx.branch_id, ())
        features = tuple(
            f for f in grants if f in ctx.features and f in {"booking", "visits", "documents"}
        )
        if "visits" not in features:
            raise AccessDeniedError
        return replace(ctx, user_id=child_id, features=features)

    def _account(self, role: Role, phone: str) -> tuple[str, str]:
        account = self.accounts.get(phone)
        if not account or not self.grants.get(account[0], {}).get(role):
            raise InvalidCredentialsError
        return account

    @mis_call
    async def authenticate(self, role: Role, phone: str, password: str) -> str:
        user_id, expected = self._account(role, phone)
        if not secrets.compare_digest(password.encode(), expected.encode()):
            raise InvalidCredentialsError
        return user_id

    @mis_call
    async def request_doctor_code(self, phone: str) -> int:
        # Одинаковый ответ для всех номеров, даже если врача нет в МИС.
        try:
            self._account("doctor", phone)
        except InvalidCredentialsError:
            return CODE_TTL
        code = f"{secrets.randbelow(1000000):06d}"
        self.codes[phone] = (code, monotonic() + CODE_TTL, 5)
        if self.show_codes:
            # Без номера телефона. Настоящая МИС отправит код в WhatsApp.
            print(f"[FakeMyDoc] Код врача для входа: {code}", file=sys.stderr, flush=True)
        return CODE_TTL

    @mis_call
    async def verify_doctor_code(self, phone: str, code: str) -> str:
        user_id, _ = self._account("doctor", phone)
        challenge = self.codes.pop(phone, None)
        if not challenge:
            raise InvalidCredentialsError
        expected, deadline, attempts = challenge
        if monotonic() >= deadline:
            raise InvalidCredentialsError
        if not secrets.compare_digest(code, expected):
            if attempts > 1:
                self.codes[phone] = (expected, deadline, attempts - 1)
            raise InvalidCredentialsError
        return user_id

    def _features(self, branch: str, grants: tuple[str, ...]) -> tuple[str, ...]:
        disabled = set()
        for feature, required, enabled in (
            ("drug_scan", "care", self.drug_scan_branches),
            ("voice_angime", "chat", self.voice_angime_branches),
        ):
            if required not in grants or (enabled is not None and branch not in enabled):
                disabled.add(feature)
        return tuple(item for item in grants if item not in disabled)

    @mis_call
    async def access(self, user_id: str) -> Access:
        roles = []
        for role, grants in self.grants.get(user_id, {}).items():
            clinics = []
            for clinic in self.clinics:
                branches = tuple(
                    BranchAccess(
                        b.id, b.clinic_id, b.name, b.address, self._features(b.id, grants[b.id])
                    )
                    for b in clinic.branches
                    if grants.get(b.id)
                )
                if branches:
                    clinics.append(ClinicAccess(clinic.id, clinic.name, branches))
            if clinics:
                roles.append(RoleAccess(role, tuple(clinics)))
        if not roles:
            raise AccessDeniedError
        return Access(user_id, tuple(roles))

    @mis_call
    async def guardianships(self, user_id: str) -> list[Guardianship]:
        return list(self.guardians.get(user_id, ()))

    @mis_call
    async def context_overview(self, context: RequestContext) -> ContextOverview:
        services = []
        visits = []
        if "booking" in context.features:
            services = await self.search_services(context.clinic_id, "")
        for booking in self.bookings:
            slot = booking.slot
            if context.role == "patient":
                # Визиты пациента — по клинике, расписание врача — по филиалу.
                if (
                    "visits" not in context.features
                    or booking.patient_id != context.user_id
                    or not patient.in_clinic(self, context, slot, "visits")
                ):
                    continue
            elif (
                "schedule" not in context.features
                or slot.doctor_id != context.user_id
                or not patient.in_branch(context, slot)
            ):
                continue
            visits.append(VisitSummary(booking.id, slot, booking.status))
        return ContextOverview(context, services, visits)

    @mis_call
    async def patient_clinics(self, patient_id: str) -> list[Clinic]:
        grants = self.grants.get(patient_id, {}).get("patient", {})
        clinics = []
        for clinic in self.clinics:
            branches = tuple(b for b in clinic.branches if grants.get(b.id))
            if branches:
                clinics.append(replace(clinic, branches=branches))
        return clinics

    def _patient_can(self, patient_id: str, slot: Slot, feature: str) -> bool:
        grants = self.grants.get(patient_id, {}).get("patient", {})
        return feature in grants.get(slot.branch_id, ())

    @mis_call
    async def search_services(self, clinic_id: str | None, query: str) -> list[Service]:
        words = query.casefold().split()
        return [
            s
            for s in self.services
            if (clinic_id is None or s.clinic_id == clinic_id)
            and (not words or any(w in s.name.casefold() or w in s.specialty for w in words))
        ]

    @mis_call
    async def get_doctor(self, doctor_id: str) -> Doctor:
        for doctor in self.doctors:
            if doctor.id == doctor_id:
                return doctor
        raise NotFoundError(doctor_id)

    @mis_call
    async def get_service(self, service_id: str) -> Service:
        for service in self.services:
            if service.id == service_id:
                return service
        raise NotFoundError(service_id)

    @mis_call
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

    @mis_call
    async def get_slot(self, slot_id: str) -> Slot | None:
        if slot_id in self.taken:
            return None
        return next((s for s in self.slots if s.id == slot_id), None)

    @mis_call
    async def create_booking(
        self, *, patient_id: str, slot_id: str, idempotency_key: str
    ) -> Booking:
        existing = self._existing_booking(patient_id, idempotency_key)
        if existing is not None:
            if existing.slot.id != slot_id:
                raise MyDocValidationError
            return existing
        slot = await self.get_slot(slot_id)
        if slot is None:
            raise SlotTakenError(slot_id)
        if not self._patient_can(patient_id, slot, "booking"):
            raise AccessDeniedError
        booking = Booking(
            f"b-{len(self.bookings) + 1}", slot, patient_id, "created", idempotency_key
        )
        self.bookings.append(booking)
        self.taken.add(slot_id)
        if callback := getattr(self, "on_booking", None):
            callback(slot.branch_id)
        return booking

    @mis_call
    async def find_booking(self, *, patient_id: str, idempotency_key: str) -> Booking | None:
        return self._existing_booking(patient_id, idempotency_key)

    def _existing_booking(self, patient_id: str, idempotency_key: str) -> Booking | None:
        for booking in self.bookings:
            if booking.patient_id == patient_id and booking.idempotency_key == idempotency_key:
                if not self._patient_can(patient_id, booking.slot, "booking"):
                    raise AccessDeniedError
                return booking
        return None

    @mis_call
    async def patient_bookings(self, patient_id: str) -> list[Booking]:
        return [
            b
            for b in self.bookings
            if b.patient_id == patient_id and self._patient_can(patient_id, b.slot, "visits")
        ]

    def take(self, slot_id: str) -> None:
        """Тест: слот занял кто-то другой."""
        self.taken.add(slot_id)

    def move(self, slot_id: str, start: datetime) -> None:
        """Тест: администратор перенёс время."""
        self.slots = [replace(s, start=start) if s.id == slot_id else s for s in self.slots]
        # Визит содержит неизменяемый снимок слота. Обновляем обе стороны переноса.
        moved = next((s for s in self.slots if s.id == slot_id), None)
        if moved:
            for i, booking in enumerate(self.bookings):
                if booking.slot.id == slot_id and booking.status in {"created", "confirmed"}:
                    self.bookings[i] = replace(booking, slot=moved)

    # Кабинет пациента (A2)
    @mis_call
    async def patient_services(self, ctx: RequestContext, query: str) -> list[Service]:
        patient.check_access(self, ctx, "booking")
        ids = {s.service_id for s in self.slots if patient.in_branch(ctx, s)}
        return [s for s in await self.search_services(ctx.clinic_id, query) if s.id in ids]

    @mis_call
    async def patient_slot(self, ctx: RequestContext, slot_id: str) -> Slot:
        patient.check_access(self, ctx, "booking")
        slot = next((s for s in self.slots if s.id == slot_id), None)
        if slot is None:
            raise NotFoundError
        if not patient.in_branch(ctx, slot):
            raise AccessDeniedError
        return slot

    @mis_call
    async def patient_home(self, ctx: RequestContext) -> dict:
        if ctx.role == "patient":
            upcoming = (
                b
                for b in await self.patient_visits(ctx)
                if b.status in {"created", "confirmed"} and b.slot.start > self.now
            )
            return {"next_visit": min(upcoming, key=lambda b: b.slot.start, default=None)}
        raise NotImplementedError

    @mis_call
    async def patient_doctors(self, ctx: RequestContext, service_id: str) -> list[Doctor]:
        if ctx.role == "patient":
            patient.check_access(self, ctx, "booking")
            if (await self.get_service(service_id)).clinic_id != ctx.clinic_id:
                raise AccessDeniedError
            ids = {
                s.doctor_id
                for s in self.slots
                if patient.in_branch(ctx, s) and s.service_id == service_id
            }
            return [
                d
                for d in self.doctors
                if d.id in ids and d.clinic_id == ctx.clinic_id and ctx.branch_id in d.branch_ids
            ]
        raise NotImplementedError

    @mis_call
    async def patient_visits(self, ctx: RequestContext) -> list[Booking]:
        if ctx.role == "patient":
            patient.check_access(self, ctx, "visits")
            return patient.visits(self, ctx)
        raise NotImplementedError

    @mis_call
    async def patient_visit(self, ctx: RequestContext, visit_id: str) -> Booking:
        if ctx.role == "patient":
            patient.check_access(self, ctx, "visits")
            return patient.visit(self, ctx, visit_id)
        raise NotImplementedError

    @mis_call
    async def visit_options(self, ctx: RequestContext, booking: Booking) -> VisitOptions:
        return patient.visit_options(self, ctx, booking)

    @mis_call
    async def find_visit_operation(
        self, ctx: RequestContext, visit_id: str, slot_id: str | None, idempotency_key: str
    ) -> Booking | None:
        return patient.find_operation(self, ctx, visit_id, slot_id, idempotency_key)

    @mis_call
    async def cancel_visit(
        self, ctx: RequestContext, visit_id: str, idempotency_key: str
    ) -> Booking:
        if ctx.role == "patient":
            return await patient.change_visit(self, ctx, visit_id, None, idempotency_key)
        raise NotImplementedError

    @mis_call
    async def reschedule_visit(
        self, ctx: RequestContext, visit_id: str, slot_id: str, idempotency_key: str
    ) -> Booking:
        if ctx.role == "patient":
            return await patient.change_visit(self, ctx, visit_id, slot_id, idempotency_key)
        raise NotImplementedError

    @mis_call
    async def patient_history(self, ctx: RequestContext) -> list[dict]:
        if ctx.role == "patient":
            patient.check_access(self, ctx, "history")
            return patient.history(self, ctx)
        raise NotImplementedError

    @mis_call
    async def patient_analyses(self, ctx: RequestContext) -> list[dict]:
        if ctx.role == "patient":
            patient.check_access(self, ctx, "analyses")
            return patient.analyses(self, ctx)
        raise NotImplementedError

    @mis_call
    async def patient_lab_values(self, ctx: RequestContext) -> LabValues:
        if ctx.role == "patient":
            patient.check_access(self, ctx, "analyses")
            return LabValues(True, tuple(patient.lab_values(self, ctx)))
        raise NotImplementedError

    @mis_call
    async def patient_documents(self, ctx: RequestContext) -> list[dict]:
        if ctx.role == "patient":
            patient.check_access(self, ctx, "documents")
            return [doc for doc, _ in patient.documents(self, ctx)]
        raise NotImplementedError

    @mis_call
    async def download_document(self, ctx: RequestContext, document_id: str) -> bytes:
        if ctx.role == "patient":
            patient.check_access(self, ctx, "documents")
            return patient.download(self, ctx, document_id)
        raise NotImplementedError

    @mis_call
    async def digitizations(self, ctx: RequestContext, patient_id: str) -> list[Digitization]:
        return uploads.digitizations(self, ctx, patient_id)

    @mis_call
    async def save_digitization(self, ctx: RequestContext, draft: Digitization) -> Digitization:
        return uploads.save_digitization(self, ctx, draft.document_id, draft)

    @mis_call
    async def review_digitization(
        self, ctx: RequestContext, document_id: str, data: ReviewDigitization
    ) -> Digitization:
        return uploads.save_digitization(self, ctx, document_id, data)

    @mis_call
    async def upload_status(self, ctx: RequestContext, idempotency_key: str) -> UploadResult:
        return uploads.status(self, ctx, idempotency_key)

    @mis_call
    async def upload_file(
        self,
        ctx: RequestContext,
        idempotency_key: str,
        media_type: str,
        chunks: AsyncIterator[bytes],
    ) -> UploadResult:
        return await uploads.save(self, ctx, idempotency_key, media_type, chunks)

    @mis_call
    async def patient_bonuses(self, ctx: RequestContext) -> dict:
        return finance.bonuses(self, ctx)

    @mis_call
    async def patient_payments(self, ctx: RequestContext) -> list[dict]:
        return finance.history(self, ctx)

    @mis_call
    async def create_payment(
        self, ctx: RequestContext, visit_id: str, idempotency_key: str
    ) -> dict:
        return finance.create(self, ctx, visit_id, idempotency_key)

    @mis_call
    async def payment_status(self, ctx: RequestContext, idempotency_key: str) -> dict:
        return finance.status(self, ctx, idempotency_key)

    # Кабинет врача (A3)
    @mis_call
    async def find_protocol_operation(
        self, ctx: RequestContext, visit_id: str, action: str, idempotency_key: str
    ) -> dict | None:
        return DoctorCabinet(self, ctx, "protocols").find(visit_id, action, idempotency_key)

    @mis_call
    async def doctor_schedule(self, ctx: RequestContext, day: date) -> list[dict]:
        if ctx.role == "doctor":
            return DoctorCabinet(self, ctx, "schedule").schedule(day)
        raise NotImplementedError

    @mis_call
    async def set_visit_status(
        self, ctx: RequestContext, visit_id: str, status: str, idempotency_key: str
    ) -> dict:
        if ctx.role == "doctor":
            return DoctorCabinet(self, ctx, "visit_status").set_status(
                visit_id, status, idempotency_key
            )
        raise NotImplementedError

    @mis_call
    async def patient_chart(self, ctx: RequestContext, patient_id: str) -> dict:
        if ctx.role == "doctor":
            return DoctorCabinet(self, ctx, "chart").chart(patient_id)
        raise NotImplementedError

    @mis_call
    async def protocol_templates(self, ctx: RequestContext) -> list[dict]:
        if ctx.role == "doctor":
            DoctorCabinet(self, ctx, "protocols")
            return templates()
        raise NotImplementedError

    @mis_call
    async def get_protocol(self, ctx: RequestContext, visit_id: str) -> dict:
        if ctx.role == "doctor":
            return DoctorCabinet(self, ctx, "protocols").read(visit_id)
        raise NotImplementedError

    @mis_call
    async def save_protocol(
        self,
        ctx: RequestContext,
        visit_id: str,
        template_id: str,
        fields: dict[str, str],
        idempotency_key: str,
    ) -> dict:
        if ctx.role == "doctor":
            return DoctorCabinet(self, ctx, "protocols").save(
                visit_id, template_id, fields, idempotency_key
            )
        raise NotImplementedError

    @mis_call
    async def publish_protocol(
        self, ctx: RequestContext, visit_id: str, idempotency_key: str
    ) -> dict:
        if ctx.role == "doctor":
            return DoctorCabinet(self, ctx, "protocols").publish(visit_id, idempotency_key)
        raise NotImplementedError

    @mis_call
    async def find_visit_status_operation(
        self, ctx: RequestContext, visit_id: str, status: str, idempotency_key: str
    ) -> dict | None:
        return DoctorCabinet(self, ctx, "visit_status").find_status(
            visit_id, status, idempotency_key
        )

    @mis_call
    async def download_chart_document(
        self, ctx: RequestContext, patient_id: str, document_id: str
    ) -> tuple[dict, bytes]:
        return DoctorCabinet(self, ctx, "chart").download(patient_id, document_id)

    @mis_call
    async def sign_protocol(
        self, ctx: RequestContext, visit_id: str, images: SignatureImages, idempotency_key: str
    ) -> dict:
        return DoctorCabinet(self, ctx, "protocols").sign(visit_id, images, idempotency_key)

    @mis_call
    async def find_signature_operation(
        self, ctx: RequestContext, visit_id: str, images: SignatureImages, idempotency_key: str
    ) -> dict | None:
        return DoctorCabinet(self, ctx, "protocols").find_signature(
            visit_id, images, idempotency_key
        )

    @mis_call
    async def care_tasks(self, ctx: RequestContext) -> list[care.Task]:
        dispatch_due(self)
        return CareCabinet(self, ctx).tasks()

    @mis_call
    async def care_contacts(
        self,
        ctx: RequestContext,
        visit_id: str | None,
        task_id: str | None,
        analysis_id: str | None,
    ) -> list[care.Contact]:
        return CareCabinet(self, ctx).contacts(visit_id, task_id, analysis_id)

    @mis_call
    async def care_cases(self, ctx: RequestContext, case_id: str | None) -> list[care.Case]:
        dispatch_due(self)
        return CareCabinet(self, ctx).cases(case_id)

    @mis_call
    async def care_messages(
        self, ctx: RequestContext, case_id: str, after: int, limit: int
    ) -> care.Messages:
        return CareCabinet(self, ctx).messages(case_id, after, limit)

    @mis_call
    async def care_status(
        self, ctx: RequestContext, key: str, fingerprint: str | None = None
    ) -> care.Receipt | None:
        return CareCabinet(self, ctx).status(key, fingerprint)

    @mis_call
    async def care_task_options(
        self, ctx: RequestContext, task_id: str
    ) -> list[care.ServiceOption]:
        return CareCabinet(self, ctx).control_options(task_id)

    @mis_call
    async def apply_care(
        self, ctx: RequestContext, key: str, target: str, command: care.Command
    ) -> care.Receipt:
        return CareCabinet(self, ctx).apply(key, target, command)
