"""Врачебные редакции и доступные клинике агрегаты. Хранимые данные принадлежат МИС."""

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel

from app.domain.follow_up import Barrier, ContactPolicy


class PolicyView(BaseModel):
    version: int
    policy: ContactPolicy


class RevisionPreview(BaseModel):
    preview_id: str
    series_id: str
    expected_version: int
    current_prescription: str
    proposed_prescription: str
    scheduled_dates: list[date]
    replaced_task_ids: list[str]
    completed_count: int
    pending_reviews: int


class Reminder(BaseModel):
    event_id: str
    task_id: str
    scheduled_at: datetime
    ready: bool
    text: str = "У вас есть задача в MyDoc."
    text_kk: str = "MyDoc-та тапсырмаңыз бар."


class ConsultationPayment(BaseModel):
    id: str
    case_id: str
    amount: str
    status: Literal["paid"] = "paid"
    demo: bool = True
    policy_version: int
    paid_at: datetime


class CareReport(BaseModel):
    """None — недостаточная выборка или нет знаменателя. Доли от 0 до 1."""

    start: date
    end: date
    minimum_patients: int
    suppressed: bool
    tasks_due: int | None = None
    marked_by_patient: int | None = None
    accepted_by_doctor: int | None = None
    on_time_share: float | None = None
    received: int | None = None
    reviewed: int | None = None
    mean_review_minutes: float | None = None
    barriers: dict[Barrier, int] | None = None
    repeat_suggested: int | None = None
    repeat_completed_share: float | None = None
