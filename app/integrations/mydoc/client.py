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

from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import date, time
from typing import Protocol

from app.domain import follow_up as care
from app.domain.digitization import Digitization, ReviewDigitization
from app.domain.identity import FirstLogin, FirstLoginResult, Profile, ProfileUpdate
from app.domain.lab_trends import LabValues
from app.domain.opinions import (
    Opinion,
    OpinionAnswer,
    OpinionConsent,
    OpinionSupplement,
    RequestOpinion,
    Specialist,
)
from app.domain.visit_support import SupportCommand, VisitSupport
from app.integrations.mydoc.clinic_care import ClinicCareClient
from app.integrations.mydoc.intake import IntakeClient
from app.integrations.mydoc.models import (
    Access,
    Booking,
    Clinic,
    ContextOverview,
    Doctor,
    FamilyProfile,
    Guardianship,
    RequestContext,
    Role,
    Service,
    SignatureImages,
    Slot,
    VisitOptions,
)
from app.integrations.mydoc.planner import PlannerClient
from app.integrations.mydoc.sharing import SharingClient
from app.integrations.mydoc.voice import VoiceClient


class MyDocError(Exception):
    """Ошибка МИС. `code` — короткий код без внутренних деталей."""

    code = "mydoc_error"


class InvalidCredentialsError(MyDocError):
    code = "invalid_credentials"


class NotFoundError(MyDocError):
    code = "not_found"


class AccessDeniedError(MyDocError):
    code = "access_denied"


class MyDocValidationError(MyDocError):
    code = "validation_error"


class InvalidVisitTransitionError(MyDocValidationError):
    pass


class ProtocolValidationError(MyDocValidationError):
    def __init__(self, missing_fields: list[str] | None = None):
        self.missing_fields = missing_fields or []
        super().__init__()


class StateConflictError(MyDocError):
    code = "state_conflict"


class SlotTakenError(MyDocError):
    code = "slot_taken"


class UnavailableError(MyDocError):
    """Ответ от MyDoc не получен: перед повтором — проверить статус операции."""

    code = "mydoc_unavailable"


@dataclass(frozen=True, slots=True)
class UploadResult:
    document: dict
    sha256: str


class MyDocClient(
    SharingClient, VoiceClient, IntakeClient, PlannerClient, ClinicCareClient, Protocol
):
    async def family_profiles(self, ctx: RequestContext) -> list[FamilyProfile]: ...

    async def family_context(self, ctx: RequestContext, child_id: str) -> RequestContext: ...

    async def opinion_specialists(self, ctx: RequestContext) -> list[Specialist]: ...

    async def opinions(self, ctx: RequestContext) -> list[Opinion]: ...

    async def change_opinion(
        self,
        ctx: RequestContext,
        opinion_id: str | None,
        cmd: RequestOpinion | OpinionConsent | OpinionAnswer | OpinionSupplement,
        key: str,
    ) -> Opinion: ...

    async def opinion_file(
        self, ctx: RequestContext, opinion_id: str, document_id: str
    ) -> tuple[dict, bytes]: ...

    async def authenticate(self, role: Role, phone: str, password: str) -> str:
        """Вернуть идентификатор пользователя МИС."""
        ...

    async def request_doctor_code(self, phone: str) -> int:
        """Срок действия кода в секундах."""
        ...

    async def verify_doctor_code(self, phone: str, code: str) -> str: ...

    # 2.6 Первый вход пациента: поиск карты по ИИН и создание учётной записи в МИС.
    async def first_login(self, cmd: FirstLogin, key: str) -> FirstLoginResult: ...

    # 2.7 Профиль пациента. Изменять можно только поля из Profile.editable.
    async def patient_profile(self, ctx: RequestContext) -> Profile: ...

    async def update_profile(self, ctx: RequestContext, cmd: ProfileUpdate) -> Profile: ...

    async def access(self, user_id: str) -> Access: ...

    async def guardianships(self, user_id: str) -> list[Guardianship]:
        """Дети, чьим законным представителем МИС считает пользователя (6.7, Q-28)."""
        ...

    async def context_overview(self, context: RequestContext) -> ContextOverview: ...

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

    # Кабинет пациента (A2)
    async def patient_services(self, ctx: RequestContext, query: str) -> list[Service]: ...

    async def patient_slot(self, ctx: RequestContext, slot_id: str) -> Slot:
        """Условия слота, включая занятый, для проверки филиала и поиска замены."""
        ...

    async def patient_home(self, ctx: RequestContext) -> dict: ...

    async def patient_doctors(self, ctx: RequestContext, service_id: str) -> list[Doctor]: ...

    async def patient_visits(self, ctx: RequestContext) -> list[Booking]: ...

    async def patient_visit(self, ctx: RequestContext, visit_id: str) -> Booking: ...

    async def visit_options(self, ctx: RequestContext, booking: Booking) -> VisitOptions:
        """Период и разрешённые действия по часам и правилам МИС."""
        ...

    async def find_visit_operation(
        self, ctx: RequestContext, visit_id: str, slot_id: str | None, idempotency_key: str
    ) -> Booking | None:
        """Статус по ключу и исходному запросу. slot_id=None означает отмену."""
        ...

    async def cancel_visit(
        self, ctx: RequestContext, visit_id: str, idempotency_key: str
    ) -> Booking: ...

    async def reschedule_visit(
        self, ctx: RequestContext, visit_id: str, slot_id: str, idempotency_key: str
    ) -> Booking: ...

    async def patient_history(self, ctx: RequestContext) -> list[dict]: ...

    async def patient_analyses(self, ctx: RequestContext) -> list[dict]: ...

    async def patient_lab_values(self, ctx: RequestContext) -> LabValues:
        """Показатели из отчётов лабораторий клиники (6.5), права — как у analyses."""
        ...

    async def patient_documents(self, ctx: RequestContext) -> list[dict]: ...

    async def download_document(self, ctx: RequestContext, document_id: str) -> bytes: ...

    async def digitizations(self, ctx: RequestContext, patient_id: str) -> list[Digitization]: ...

    async def save_digitization(self, ctx: RequestContext, draft: Digitization) -> Digitization: ...

    async def review_digitization(
        self, ctx: RequestContext, document_id: str, data: ReviewDigitization
    ) -> Digitization: ...

    async def upload_status(self, ctx: RequestContext, idempotency_key: str) -> UploadResult:
        """Результат в исходном контексте. NotFoundError, только если записи нет."""
        ...

    async def upload_file(
        self,
        ctx: RequestContext,
        idempotency_key: str,
        media_type: str,
        chunks: AsyncIterator[bytes],
    ) -> UploadResult:
        """МИС фиксирует файл и ключ атомарно после успешного завершения потока (Q-15)."""
        ...

    async def patient_bonuses(self, ctx: RequestContext) -> dict: ...

    async def patient_payments(self, ctx: RequestContext) -> list[dict]: ...

    async def create_payment(
        self, ctx: RequestContext, visit_id: str, idempotency_key: str
    ) -> dict: ...

    async def payment_status(self, ctx: RequestContext, idempotency_key: str) -> dict:
        """NotFoundError только при отсутствии платежа. Нет ответа — UnavailableError."""
        ...

    # Кабинет врача (A3)
    async def find_protocol_operation(
        self, ctx: RequestContext, visit_id: str, action: str, idempotency_key: str
    ) -> dict | None:
        """Результат сохранения или публикации по ключу после потери ответа."""
        ...

    async def doctor_schedule(self, ctx: RequestContext, day: date) -> list[dict]: ...

    async def set_visit_status(
        self, ctx: RequestContext, visit_id: str, status: str, idempotency_key: str
    ) -> dict: ...

    async def patient_chart(self, ctx: RequestContext, patient_id: str) -> dict: ...

    async def protocol_templates(self, ctx: RequestContext) -> list[dict]: ...

    async def get_protocol(self, ctx: RequestContext, visit_id: str) -> dict: ...

    async def save_protocol(
        self,
        ctx: RequestContext,
        visit_id: str,
        template_id: str,
        fields: dict[str, str],
        idempotency_key: str,
    ) -> dict: ...

    async def publish_protocol(
        self, ctx: RequestContext, visit_id: str, idempotency_key: str
    ) -> dict: ...

    async def find_visit_status_operation(
        self, ctx: RequestContext, visit_id: str, status: str, idempotency_key: str
    ) -> dict | None: ...

    async def download_chart_document(
        self, ctx: RequestContext, patient_id: str, document_id: str
    ) -> tuple[dict, bytes]: ...

    async def sign_protocol(
        self, ctx: RequestContext, visit_id: str, images: SignatureImages, idempotency_key: str
    ) -> dict: ...

    async def find_signature_operation(
        self, ctx: RequestContext, visit_id: str, images: SignatureImages, idempotency_key: str
    ) -> dict | None: ...

    # Сопровождение. Все чтения и команды проверяют участника в контексте МИС.
    async def care_tasks(self, ctx: RequestContext) -> list[care.Task]: ...

    async def care_contacts(
        self,
        ctx: RequestContext,
        visit_id: str | None,
        task_id: str | None,
        analysis_id: str | None,
    ) -> list[care.Contact]: ...

    async def care_cases(self, ctx: RequestContext, case_id: str | None) -> list[care.Case]: ...

    async def care_messages(
        self, ctx: RequestContext, case_id: str, after: int, limit: int
    ) -> care.Messages: ...

    async def care_status(
        self, ctx: RequestContext, key: str, fingerprint: str | None = None
    ) -> care.Receipt | None: ...

    async def care_task_options(
        self, ctx: RequestContext, task_id: str
    ) -> list[care.ServiceOption]:
        """Где сдать контрольный анализ (6.6) в клинике контекста: филиалы, цены, время."""
        ...

    async def apply_care(
        self, ctx: RequestContext, key: str, target: str, command: care.Command
    ) -> care.Receipt: ...

    async def visit_support(self, ctx: RequestContext, visit_id: str) -> VisitSupport: ...

    async def update_support(
        self, ctx: RequestContext, visit_id: str, cmd: SupportCommand, key: str
    ) -> VisitSupport: ...
