"""Сопровождение после приёма. Диалог и проверка результата независимы."""

from datetime import date, datetime, time, timedelta
from hashlib import sha256
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.domain.drug_check import DrugCard

Identifier = Annotated[str, StringConstraints(min_length=1, max_length=160, pattern=r"^\S+$")]
Text = Annotated[str, StringConstraints(min_length=1, max_length=4000)]
Topic = Literal["recommendation", "prescription", "result", "change"]
CaseStatus = Literal["new", "in_progress", "waiting_patient", "resolved"]
TaskStatus = Literal["active", "awaiting_result", "pending_review", "clarification", "completed"]
Decision = Literal["accepted", "clarification"]
Queue = Literal["pending_review", "overdue", "due_soon", "completed", "active", "archived"]
Barrier = Literal["cost", "time", "distance", "external_lab", "unclear", "change"]
Step = Literal[
    "compare_prices",
    "find_slots",
    "branches",
    "submit_result",
    "ask_doctor",
    "request_change",
    "contact_clinic",
]
NEXT_STEP: dict[Barrier, Step] = {
    "cost": "compare_prices",
    "time": "find_slots",
    "distance": "branches",
    "external_lab": "submit_result",
    "unclear": "ask_doctor",
    "change": "request_change",
}


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, frozen=True)


class TrackPrescription(Input):
    """Врач явно указывает назначение из публикации, срок и условия контроля."""

    prescription: Text
    drug: DrugCard | None = None
    due_date: date
    requires_result: bool
    service_id: Identifier | None = None
    repeat_count: int = Field(default=1, ge=1, le=90, strict=True)
    interval_days: int = Field(default=1, ge=1, le=365, strict=True)

    @model_validator(mode="after")
    def date_range(self) -> Self:
        try:
            self.due_date + timedelta(days=(self.repeat_count - 1) * self.interval_days)
        except OverflowError as exc:
            raise ValueError("Последняя дата не входит в календарь") from exc
        return self


class PublishPrescription(TrackPrescription):
    expected_version: int = Field(ge=1, strict=True)
    confirmed: bool = Field(strict=True)
    preview_id: str = Field(pattern=r"^[a-f0-9]{64}$")


class ReminderPreference(Input):
    enabled: bool = Field(strict=True)
    at: time

    @model_validator(mode="after")
    def local_time(self) -> Self:
        if self.at.tzinfo or self.at.second or self.at.microsecond:
            raise ValueError("Укажите местное время филиала с точностью до минуты")
        return self


class ClaimReminder(Input):
    event_id: Identifier


class ScheduleCheckIn(Input):
    """Пустая дата означает «сейчас», иначе время местное для филиала."""

    text: Text
    day: date | None = None
    at: time = time(9)

    @model_validator(mode="after")
    def local_time(self) -> Self:
        if self.day is None and "at" in self.model_fields_set:
            raise ValueError("Для отложенного сообщения выберите дату")
        if self.at.tzinfo or self.at.second or self.at.microsecond:
            raise ValueError("Нужно местное время с точностью до минуты")
        return self


class ReplyCheckIn(Input):
    text: Text


class LinkVisit(Input):
    sequence: int = Field(ge=1, strict=True)
    visit_id: Identifier


class PaymentConsent(Input):
    confirmed: bool = Field(strict=True)
    amount: str = Field(pattern=r"^[1-9]\d{0,7}$")
    policy_version: int = Field(ge=1, strict=True)


class CompleteTask(Input):
    pass


class ReportBarrier(Input):
    reason: Barrier


class SendMessage(Input):
    text: Text | None = None
    document_ids: tuple[Identifier, ...] = Field(default=(), max_length=5)

    @model_validator(mode="after")
    def content(self) -> Self:
        if not (self.text or self.document_ids) or len(set(self.document_ids)) != len(
            self.document_ids
        ):
            raise ValueError("Нужен текст или уникальные вложения")
        return self


class OpenCase(SendMessage):
    visit_id: Identifier
    topic: Topic
    task_id: Identifier | None = None
    analysis_id: Identifier | None = None
    payment: PaymentConsent | None = None

    @model_validator(mode="after")
    def source(self) -> Self:
        if self.topic == "change" and not self.task_id:
            raise ValueError("Выберите назначение")
        return self


class SubmitResult(Input):
    document_id: Identifier
    text: Text | None = None


class ReadMessages(Input):
    through: int = Field(ge=1, strict=True)


class CaseAction(Input):
    action: Literal["take", "request_documents", "suggest_visit", "resolve"]
    version: int = Field(ge=1, strict=True)
    text: Text | None = None
    service_id: Identifier | None = None

    @model_validator(mode="after")
    def valid_action(self) -> Self:
        if (self.action == "suggest_visit") != bool(self.service_id):
            raise ValueError("Услуга требуется только для повторного визита")
        if self.action == "request_documents" and not self.text:
            raise ValueError("Уточните, какой документ нужен")
        return self


class ReviewDecision(Input):
    decision: Decision
    comment: Text | None = None

    @model_validator(mode="after")
    def explain(self) -> Self:
        if self.decision == "clarification" and not self.comment:
            raise ValueError("Опишите, что требуется уточнить")
        return self


class ContactPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    days: Literal[7, 14] = 14
    timezone: Literal[
        "Asia/Almaty",
        "Asia/Aqtau",
        "Asia/Aqtobe",
        "Asia/Atyrau",
        "Asia/Oral",
        "Asia/Qostanay",
        "Asia/Qyzylorda",
    ] = "Asia/Almaty"
    start: time = time(9)
    end: time = time(18)
    response_hours: int = Field(default=8, ge=1, le=72)
    accepting_new: bool = True
    allow_replies: bool = True
    allow_requested_files_after_expiry: bool = False
    fee: str = Field(default="0", pattern=r"^(0|[1-9]\d{0,7})$")

    @model_validator(mode="after")
    def check_hours(self) -> Self:
        if self.start.tzinfo or self.end.tzinfo or self.start >= self.end:
            raise ValueError("Укажите местные часы работы филиала")
        if self.start.second or self.end.second or self.start.microsecond or self.end.microsecond:
            raise ValueError("Некорректный рабочий интервал")
        return self

    def expected_at(self, now: datetime) -> datetime:
        """Демо работает ежедневно. Считаем только рабочие часы филиала."""
        remaining = timedelta(hours=self.response_hours)
        while True:
            start = datetime.combine(now.date(), self.start, now.tzinfo)
            end = datetime.combine(now.date(), self.end, now.tzinfo)
            now = max(now, start)
            if now + remaining <= end:
                return now + remaining
            remaining -= max(end - now, timedelta())
            now = start + timedelta(days=1)


class UpdateContactPolicy(Input):
    expected_version: int = Field(ge=1, strict=True)
    policy: ContactPolicy


Command = (
    TrackPrescription
    | PublishPrescription
    | ReminderPreference
    | ClaimReminder
    | ScheduleCheckIn
    | ReplyCheckIn
    | UpdateContactPolicy
    | LinkVisit
    | CompleteTask
    | ReportBarrier
    | SendMessage
    | OpenCase
    | SubmitResult
    | ReadMessages
    | CaseAction
    | ReviewDecision
)


class Source(BaseModel):
    visit_id: str
    clinic_name: str
    clinic_id: str
    branch_id: str
    patient_id: str
    patient_name: str
    doctor_id: str
    doctor_name: str


class Contact(Source):
    policy: ContactPolicy
    policy_version: int
    expires_at: datetime
    expected_reply_at: datetime
    available: bool
    reason: Literal["expired", "paused", "unavailable"] | None
    free: bool = True
    warning: str = "Чат не предназначен для экстренной помощи."


class Review(BaseModel):
    id: str
    task_id: str
    version: int
    case_id: str | None
    document_id: str
    submitted_at: datetime
    text: str | None
    decision: Decision | None = None
    reviewed_at: datetime | None = None
    reviewer_id: str | None = None
    comment: str | None = None


class CheckInSlot(BaseModel):
    id: str
    start: datetime
    price: str | None


class CheckIn(BaseModel):
    scheduled_at: datetime
    text: str
    case_id: str | None = None
    cancelled: bool = False
    reply: str | None = None
    draft: str | None = None
    preference: Literal["morning", "afternoon"] | None = None
    question: str | None = None
    service_id: str | None = None
    slots: list[CheckInSlot] = Field(default_factory=list)
    booking_id: str | None = None
    booking_at: datetime | None = None
    booking_status: str | None = None


class Task(Source):
    drug: DrugCard | None = None
    id: str
    protocol_id: str
    prescription: str
    version: int
    is_current: bool
    service_id: str | None
    requires_result: bool
    due_date: date
    days_left: int
    queue: Queue
    status: TaskStatus
    marked_at: datetime | None
    barrier: Barrier | None
    reviews: list[Review]
    case_ids: list[str]
    can_submit: bool
    can_complete: bool
    can_report_barrier: bool
    reminders_active: bool
    reminders_enabled: bool
    series_id: str
    published_at: datetime
    reminder_time: time
    repeat_count: int
    interval_days: int
    occurrence: int
    check_in: CheckIn | None = None


class Plan(BaseModel):
    visit_id: str
    tasks: list[Task]


class Message(BaseModel):
    sequence: int
    author: Literal["patient", "doctor", "angime"]
    sent_at: datetime
    text: str | None = None
    document_ids: tuple[str, ...] = ()
    audio_id: str | None = None
    existing_visit_ids: tuple[str, ...] = ()
    event: Literal[
        "message",
        "check_in",
        "submission",
        "decision",
        "request_documents",
        "suggest_visit",
        "resolve",
        "take",
        "voice",
    ] = "message"
    review_id: str | None = None
    decision: Decision | None = None
    service_id: str | None = None


class Messages(BaseModel):
    items: list[Message]
    next_after: int | None


class Case(Source):
    id: str
    topic: Topic
    task_id: str | None
    analysis_id: str | None
    prescription: str | None
    prescription_version: int | None
    prescription_current: bool | None
    status: CaseStatus
    version: int
    last_message_at: datetime
    unread: int
    expected_reply_at: datetime | None
    can_reply: bool
    can_send_requested_file: bool
    can_open_chart: bool
    check_in: CheckIn | None = None


class ServiceOption(BaseModel):
    clinic_id: str
    clinic: str
    branch_id: str
    branch: str
    address: str
    service_id: str
    price: str | None
    slot_ids: list[str]
    starts: list[datetime]


class Receipt(BaseModel):
    """Снимок исхода команды для восстановления по ключу."""

    task_id: str | None = None
    case_id: str | None = None
    review_id: str | None = None
    sequence: int | None = None
    task_status: TaskStatus | None = None
    case_status: CaseStatus | None = None
    version: int | None = None
    next_step: Step | None = None
    options: list[ServiceOption] = Field(default_factory=list)
    task_ids: list[str] = Field(default_factory=list)
    event_id: str | None = None
    payment_id: str | None = None
    payment_status: Literal["paid"] | None = None
    linked_visit_id: str | None = None


def queue_for(status: TaskStatus, days_left: int) -> Queue:
    if status in ("pending_review", "completed"):
        return status
    if days_left < 0:
        return "overdue"
    return "due_soon" if days_left <= 2 else "active"


def fingerprint(target: str, command: Command) -> str:
    payload = f"{type(command).__name__}\0{target}\0{command.model_dump_json()}"
    return sha256(payload.encode()).hexdigest()
