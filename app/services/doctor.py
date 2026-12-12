"""Кабинет врача. Состояние визита и результаты операций остаются в МИС."""

from dataclasses import dataclass
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel

from app.integrations.mydoc.client import MyDocClient, ProtocolValidationError, UnavailableError
from app.integrations.mydoc.models import RequestContext, Slot
from app.services.patient import Document, Entry


class ProtocolPrefill(BaseModel):
    patient_id: str
    patient_name: str
    doctor_id: str
    doctor_name: str
    clinic_id: str
    clinic_name: str
    branch_id: str


class Appointment(BaseModel):
    slot: Slot
    service: str
    visit_id: str | None
    patient_id: str | None
    patient_name: str | None
    status: str
    allowed_statuses: list[str]
    prefill: ProtocolPrefill | None


class ProtocolField(BaseModel):
    id: str
    label: str
    required: bool
    format: str


class ProtocolTemplate(BaseModel):
    id: str
    name: str
    fields: list[ProtocolField]


class ProtocolInput(BaseModel):
    template_id: str
    fields: dict[str, str]


class Protocol(BaseModel):
    id: str
    visit_id: str
    content: ProtocolInput
    status: Literal["saved", "published"]
    updated_at: datetime
    prefill: ProtocolPrefill


class Analysis(BaseModel):
    id: str
    clinic_id: str
    branch_id: str
    date: date
    name: str
    result: str
    document_ids: list[str]


class PatientChart(BaseModel):
    patient_id: str
    name: str
    history: list[Entry]
    analyses: list[Analysis]
    documents: list[Document]
    protocols: list[Protocol]


@dataclass
class DoctorService:
    client: MyDocClient
    ctx: RequestContext

    async def save(self, visit_id: str, data: ProtocolInput, key: str) -> dict:
        try:
            return await self.client.save_protocol(
                self.ctx, visit_id, data.template_id, data.fields, key
            )
        except UnavailableError:
            result = await self.client.find_protocol_operation(self.ctx, visit_id, "save", key)
            if result is None:
                raise
            if result["content"] != data.model_dump():
                raise ProtocolValidationError from None
            return result

    async def publish(self, visit_id: str, key: str) -> dict:
        try:
            return await self.client.publish_protocol(self.ctx, visit_id, key)
        except UnavailableError:
            result = await self.client.find_protocol_operation(self.ctx, visit_id, "publish", key)
            if result is None:
                raise
            return result
