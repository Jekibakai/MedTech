"""Второе мнение. Состав передаваемых данных фиксируется до согласия."""

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.domain.follow_up import Identifier, Input, Text

Payer = Literal["clinic", "patient"]
AnswerKind = Literal["conclusion", "more_data", "in_person"]


class Specialist(BaseModel):
    id: str
    name: str
    specialty: str
    clinic_id: str
    clinic: str
    branch_id: str
    fee: str
    hours: int


class RequestOpinion(Input):
    visit_id: Identifier
    case_id: Identifier | None = None
    specialist_id: Identifier
    question: Text
    payer: Payer
    document_ids: tuple[Identifier, ...] = Field(min_length=1, max_length=5)


class OpinionConsent(Input):
    accept: bool = Field(strict=True)
    accepted_fee: str | None = None


class OpinionAnswer(Input):
    kind: AnswerKind
    text: Text
    version: int = Field(ge=1, strict=True)


class OpinionSupplement(Input):
    text: Text
    document_ids: tuple[Identifier, ...] = Field(default=(), max_length=5)
    version: int = Field(ge=1, strict=True)


class OpinionFile(BaseModel):
    id: str
    name: str
    date: date


class OpinionNote(BaseModel):
    kind: Literal["conclusion", "more_data", "in_person", "supplement"]
    text: str
    at: datetime


class Opinion(BaseModel):
    id: str
    case_id: str
    visit_id: str
    patient_name: str
    doctor_name: str
    clinic: str
    specialist: Specialist
    question: str
    files: list[OpinionFile]
    payer: Payer
    patient_fee: str
    status: Literal["pending", "declined", "review", "more_data", "conclusion", "in_person"]
    accepted_at: datetime | None = None
    due_at: datetime | None = None
    notes: list[OpinionNote] = Field(default_factory=list)
    version: int = 1
