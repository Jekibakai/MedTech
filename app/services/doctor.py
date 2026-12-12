"""Кабинет врача. Состояние визита и результаты операций остаются в МИС."""

from base64 import b64decode
from binascii import crc32
from dataclasses import dataclass
from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field

from app.integrations.mydoc.client import MyDocClient, ProtocolValidationError, UnavailableError
from app.integrations.mydoc.models import RequestContext, SignatureImages, Slot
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


class VisitStatus(BaseModel):
    status: str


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
    signed: bool = False


MAX_PNG_BYTES = 1024 * 1024
PngBase64 = Annotated[str, Field(max_length=4 * ((MAX_PNG_BYTES + 2) // 3), repr=False)]


def _decode_png(value: str) -> bytes:
    try:
        raw = b64decode(value, validate=True)
    except ValueError:
        raise ProtocolValidationError from None
    # Проверяем структуру и контрольные суммы блоков без распаковки пикселей.
    if len(raw) > MAX_PNG_BYTES or not raw.startswith(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"):
        raise ProtocolValidationError
    offset = 8
    has_data = False
    while offset + 12 <= len(raw):
        length = int.from_bytes(raw[offset : offset + 4])
        kind = raw[offset + 4 : offset + 8]
        end = offset + 8 + length
        if end + 4 > len(raw) or crc32(raw[offset + 4 : end]) != int.from_bytes(raw[end : end + 4]):
            raise ProtocolValidationError
        offset = end + 4
        if kind == b"IDAT" and length:
            has_data = True
        if kind == b"IEND":
            if has_data and length == 0 and offset == len(raw):
                return raw
            break
    raise ProtocolValidationError


class SignatureInput(BaseModel):
    signature_png: PngBase64
    stamp_png: PngBase64

    def images(self) -> SignatureImages:
        return SignatureImages(_decode_png(self.signature_png), _decode_png(self.stamp_png))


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

    async def set_status(self, visit_id: str, status: str, key: str) -> dict:
        # Даже если и ответ, и первая проверка потеряны, повтор начинается с чтения.
        previous = await self.client.find_visit_status_operation(self.ctx, visit_id, status, key)
        if previous:
            return previous
        try:
            return await self.client.set_visit_status(self.ctx, visit_id, status, key)
        except UnavailableError:
            result = await self.client.find_visit_status_operation(self.ctx, visit_id, status, key)
            if result is None:
                raise
            return result

    async def sign(self, visit_id: str, data: SignatureInput, key: str) -> dict:
        images = data.images()
        try:
            return await self.client.sign_protocol(self.ctx, visit_id, images, key)
        except UnavailableError:
            result = await self.client.find_signature_operation(self.ctx, visit_id, images, key)
            if result is None:
                raise
            return result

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
