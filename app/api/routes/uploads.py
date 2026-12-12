"""Один файл в теле запроса. Разбор multipart мог бы создать временный файл на диске."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request

from app.api.dependencies import IdempotencyKey, MyDoc, require_role
from app.integrations.mydoc.models import RequestContext
from app.services.patient import Document
from app.services.uploads import UploadService

router = APIRouter(prefix="/patient/uploads", tags=["Пациент"])
UploadContext = Annotated[RequestContext, Depends(require_role("patient", "documents"))]


@router.post(
    "",
    operation_id="uploadFile",
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "application/octet-stream": {"schema": {"type": "string", "format": "binary"}}
            },
        }
    },
)
async def upload_file(
    request: Request, ctx: UploadContext, client: MyDoc, key: IdempotencyKey
) -> Document:
    return await UploadService(client, ctx).upload(
        key, request.stream(), request.headers.get("content-length")
    )


@router.get("/status", operation_id="uploadStatus")
async def upload_status(ctx: UploadContext, client: MyDoc, key: IdempotencyKey) -> Document:
    return await UploadService(client, ctx).status(key)
