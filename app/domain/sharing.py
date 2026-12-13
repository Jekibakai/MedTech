"""Один QR открывает одному врачу один или два документа, без доступа к карте."""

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
    second_document_id: Identifier | None = None
    doctor_id: Identifier
    branch_id: Identifier
    minutes: Literal[15, 30, 60] = 30


class ClaimShare(Input):
    token: str = Field(pattern=r"^MD1-[A-Z2-7]{24}$", repr=False)


class SharedFile(BaseModel, frozen=True):
    name: str
    date: date
    media_type: str
    opened_at: datetime | None


class DocumentShare(SharedFile, frozen=True):
    second: SharedFile | None = None
    id: str
    recipient: ShareRecipient
    patient_name: str
    clinic: str
    status: Literal["pending", "active", "expired", "revoked"]
    expires_at: datetime
    claimed_at: datetime | None
    revoked_at: datetime | None


class IssuedShare(BaseModel):
    share: DocumentShare
    token: str = Field(repr=False)
