"""Хранилище файлов в демо-МИС. Данные живут до перезапуска процесса."""

from collections.abc import AsyncIterator
from dataclasses import dataclass, replace
from hashlib import sha256
from typing import TYPE_CHECKING
from uuid import uuid4

from app.domain.digitization import Digitization, ReviewDigitization
from app.integrations.mydoc.client import (
    AccessDeniedError,
    MyDocValidationError,
    NotFoundError,
    UploadResult,
)
from app.integrations.mydoc.models import RequestContext

from . import patient
from .doctor import DoctorCabinet

if TYPE_CHECKING:
    from .store import DemoStore


@dataclass(frozen=True, slots=True)
class StoredUpload:
    patient_id: str
    result: UploadResult
    body: bytes
    digitization: Digitization | None = None


def digitizations(store: "DemoStore", ctx: RequestContext, patient_id: str) -> list[Digitization]:
    if ctx.role == "doctor":
        docs = DoctorCabinet(store, ctx, "chart").chart(patient_id)["documents"]
    else:
        patient.check_access(store, ctx, "documents")
        if patient_id != ctx.user_id:
            raise AccessDeniedError
        docs = [doc for doc, _ in patient.documents(store, ctx)]

    # Compute duplicate links within the caller's *current* visibility only.
    seen_hashes = {}
    seen_studies = {}
    rows = []
    for doc in docs:
        if doc["kind"] != "upload":
            continue
        item = store.uploads[doc["id"]]
        row = item.digitization
        if not row:
            continue
        duplicate = seen_hashes.get(item.result.sha256)
        seen_hashes.setdefault(item.result.sha256, doc["id"])
        if row.study_date and row.clinic and row.name:
            key = (row.study_date, row.clinic.casefold(), row.name.casefold())
            duplicate = duplicate or seen_studies.get(key)
            seen_studies.setdefault(key, doc["id"])
        rows.append(row.model_copy(update={"duplicate_of": duplicate}))
    return sorted(rows, key=lambda row: str(row.study_date or ""), reverse=True)


def save_digitization(
    store: "DemoStore",
    ctx: RequestContext,
    document_id: str,
    data: Digitization | ReviewDigitization,
) -> Digitization:
    # Recheck access after OCR. One extraction per upload, retries preserve patient edits.
    patient.check_access(store, ctx, "documents")
    if not any(
        doc["id"] == document_id and doc["kind"] == "upload"
        for doc, _ in patient.documents(store, ctx)
    ):
        raise NotFoundError
    upload = store.uploads[document_id]
    current = upload.digitization
    if isinstance(data, ReviewDigitization):
        if not current:
            raise NotFoundError
        if (
            any(r.page > current.page_count for r in data.results)
            or data.study_date > store.now.date()
        ):
            raise MyDocValidationError
        saved = current.model_copy(
            update={
                "study_date": data.study_date,
                "clinic": data.clinic,
                "name": data.name,
                "results": data.results,
                "check": [],
                "reviewed": True,
            }
        )
    else:
        saved = current or data
    doc = {**upload.result.document, "name": saved.name or "Файл пациента"}
    if saved.study_date:
        doc["date"] = saved.study_date
    store.uploads[document_id] = replace(
        upload, digitization=saved, result=replace(upload.result, document=doc)
    )
    return next(d for d in digitizations(store, ctx, ctx.user_id) if d.document_id == document_id)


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
