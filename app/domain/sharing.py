"""Один QR открывает одному врачу один документ, без доступа к карте."""

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.domain.follow_up import Identifier, Input


class ShareRecipient(BaseModel, frozen=True):
    doctor_id: str
    doctor: str
    specialty: str
    clinic_id: str
    clinic: str
    branch_id: str
    branch: str


class CreateShare(Input):
    document_id: Identifier
    doctor_id: Identifier
    branch_id: Identifier
    minutes: Literal[15, 30, 60] = 30


class ClaimShare(Input):
    token: str = Field(pattern=r"^MD1-[A-Z2-7]{24}$", repr=False)


class DocumentShare(BaseModel, frozen=True):
    id: str
    recipient: ShareRecipient
    patient_name: str
    clinic: str
    name: str
    date: date
    media_type: str
    status: Literal["pending", "active", "expired", "revoked"]
    expires_at: datetime
    claimed_at: datetime | None
    opened_at: datetime | None
    revoked_at: datetime | None


class IssuedShare(BaseModel):
    share: DocumentShare
    token: str = Field(repr=False)
