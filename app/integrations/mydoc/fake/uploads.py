"""Хранилище файлов в демо-МИС. Данные живут до перезапуска процесса."""

from collections.abc import AsyncIterator
from dataclasses import dataclass
from hashlib import sha256
from typing import TYPE_CHECKING
from uuid import uuid4

from app.integrations.mydoc.client import (
    AccessDeniedError,
    MyDocValidationError,
    NotFoundError,
    UploadResult,
)
from app.integrations.mydoc.models import RequestContext

from . import patient

if TYPE_CHECKING:
    from .store import DemoStore


@dataclass(frozen=True, slots=True)
class StoredUpload:
    patient_id: str
    result: UploadResult
    body: bytes


def status(store: "DemoStore", ctx: RequestContext, key: str) -> UploadResult:
    patient.check_access(store, ctx, "documents")
    doc_id = store.upload_keys.get((ctx.user_id, key))
    if doc_id is None:
        raise NotFoundError
    item = store.uploads[doc_id]
    doc = item.result.document
    if doc["clinic_id"] != ctx.clinic_id or doc["branch_id"] != ctx.branch_id:
        raise AccessDeniedError
    return item.result


async def save(
    store: "DemoStore", ctx: RequestContext, key: str, media_type: str, chunks: AsyncIterator[bytes]
) -> UploadResult:
    patient.check_access(store, ctx, "documents")
    data = bytearray()
    async for chunk in chunks:
        data.extend(chunk)
    # Права могли отозвать, а параллельный запрос — завершить загрузку с этим ключом.
    # От повторной проверки до записи нет await.
    patient.check_access(store, ctx, "documents")
    digest = sha256(data).hexdigest()
    if (ctx.user_id, key) in store.upload_keys:
        previous = status(store, ctx, key)
        if previous.sha256 != digest:
            raise MyDocValidationError
        return previous
    doc = {
        "id": f"upload-{uuid4()}",
        "clinic_id": ctx.clinic_id,
        "branch_id": ctx.branch_id,
        "date": store.now.date(),
        "visit_id": None,
        "name": "Файл пациента",
        "kind": "upload",
        "media_type": media_type,
    }
    result = UploadResult(doc, digest)
    store.uploads[doc["id"]] = StoredUpload(ctx.user_id, result, bytes(data))
    store.upload_keys[ctx.user_id, key] = doc["id"]
    return result
