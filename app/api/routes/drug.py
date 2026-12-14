"""Разовая сверка фото с карточкой из МИС. Фото не загружается в документы."""

from datetime import datetime
from functools import lru_cache
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Request, Response

from app.ai.factory import build_provider
from app.ai.providers.base import LLMProvider
from app.api.dependencies import MyDoc, require_role
from app.core.config import get_settings
from app.domain.drug_check import DrugDraft, Scan
from app.domain.follow_up import Identifier, Input, Task, Text
from app.integrations.mydoc.client import (
    AccessDeniedError,
    MyDocValidationError,
    NotFoundError,
    StateConflictError,
)
from app.integrations.mydoc.models import RequestContext
from app.services.drug import DrugResult, describe, extract
from app.services.multipart import read_media, throttle
from app.services.uploads import MAX_BYTES, UnsupportedFileType, detect_type

router = APIRouter(tags=["Проверка лекарства"])
Patient = Annotated[RequestContext, Depends(require_role("patient", "drug_scan"))]
Doctor = Annotated[RequestContext, Depends(require_role("doctor", "drug_scan"))]


@lru_cache
def drug_provider() -> LLMProvider | None:
    settings = get_settings()
    return build_provider(settings) if settings.allow_external_medical_ai else None


Reader = Annotated[LLMProvider | None, Depends(drug_provider)]


class DrugText(Input):
    text: Text


@router.post("/doctor/prescriptions/parse-drug", operation_id="parseDrug")
async def parse_drug(
    body: DrugText, ctx: Doctor, provider: Reader, response: Response
) -> DrugDraft:
    if not {"care", "protocols"}.issubset(ctx.features):
        raise AccessDeniedError
    response.headers["Cache-Control"] = "no-store"
    return await extract(provider, DrugDraft, body.text)


PHOTO_BODY = {
    "requestBody": {
        "required": True,
        "content": {
            "multipart/form-data": {
                "schema": {
                    "type": "object",
                    "required": ["photo"],
                    "properties": {
                        "photo": {"type": "string", "format": "binary"},
                        "language": {"type": "string", "enum": ["ru", "kk"]},
                    },
                },
            }
        },
    }
}


async def prescription(ctx: RequestContext, client: MyDoc, task_id: str) -> Task:
    if "care" not in ctx.features:
        raise AccessDeniedError
    rows = await client.clinic_history(ctx, task_id)
    task = next((row for row in rows if row.id == task_id), None)
    if (
        not task
        or task.patient_id != ctx.user_id
        or task.clinic_id != ctx.clinic_id
        or task.branch_id != ctx.branch_id
    ):
        raise AccessDeniedError
    if not task.is_current:
        raise StateConflictError
    if not task.drug:
        raise NotFoundError
    return task


@router.post("/patient/prescriptions/{id}/scan", operation_id="scanDrug", openapi_extra=PHOTO_BODY)
async def scan_drug(
    id: Identifier,
    request: Request,
    response: Response,
    ctx: Patient,
    client: MyDoc,
    provider: Reader,
) -> DrugResult:
    task = await prescription(ctx, client, id)
    throttle(request, ctx.user_id, "drug_scan", 10)
    photo, mime, language = await read_media(request, "photo", MAX_BYTES)
    try:
        if mime not in ("image/png", "image/jpeg") or mime != detect_type(photo[:256]):
            raise MyDocValidationError
    except UnsupportedFileType:
        raise MyDocValidationError from None
    scan = await extract(provider, Scan, photo, mime)
    # За время распознавания врач мог заменить назначение или клиника отозвать доступ.
    current = await prescription(ctx, client, id)
    if current.version != task.version or current.drug != task.drug or not current.drug:
        raise StateConflictError
    today = datetime.now(ZoneInfo("Asia/Almaty")).date()
    response.headers["Cache-Control"] = "no-store"
    return describe(current.drug, scan, today, current.doctor_name, language)
