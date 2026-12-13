"""Historical documents are indexed in MyDoc. Re-authorize each source page."""

from typing import Annotated

from fastapi import APIRouter, Depends, Response

from app.api.dependencies import MyDoc, require_role
from app.domain.digitization import Digitization, ReviewDigitization
from app.integrations.mydoc.client import NotFoundError
from app.integrations.mydoc.models import RequestContext
from app.services.digitization import digitize, render_page
from app.services.uploads import detect_type

router = APIRouter(tags=["Оцифровка документов"])
Patient = Annotated[RequestContext, Depends(require_role("patient", "documents"))]
Doctor = Annotated[RequestContext, Depends(require_role("doctor", "chart"))]
PATIENT = "/patient/digitizations"
DOCTOR = "/doctor/patients/{patient_id}/digitizations"
PAGE = "/{document_id}/pages/{page}"
IMAGE = {
    200: {
        "content": {
            mime: {"schema": {"type": "string", "format": "binary"}}
            for mime in ("image/jpeg", "image/png")
        }
    }
}


@router.get(PATIENT, operation_id="patientDigitizations")
async def patient_list(ctx: Patient, client: MyDoc) -> list[Digitization]:
    return await client.digitizations(ctx, ctx.user_id)


@router.get(DOCTOR, operation_id="chartDigitizations")
async def doctor_list(ctx: Doctor, client: MyDoc, patient_id: str) -> list[Digitization]:
    return await client.digitizations(ctx, patient_id)


@router.post(PATIENT + "/{document_id}", operation_id="digitizeUpload")
async def extract(ctx: Patient, client: MyDoc, document_id: str) -> Digitization:
    return await digitize(client, ctx, document_id)


@router.patch(PATIENT + "/{document_id}", operation_id="reviewDigitization")
async def review(
    ctx: Patient, client: MyDoc, document_id: str, data: ReviewDigitization
) -> Digitization:
    return await client.review_digitization(ctx, document_id, data)


async def source_page(
    ctx: RequestContext, client: MyDoc, patient_id: str, document_id: str, page: int
) -> Response:
    visible = await client.digitizations(ctx, patient_id)
    if not any(row.document_id == document_id and 1 <= page <= row.page_count for row in visible):
        raise NotFoundError
    if ctx.role == "doctor":
        _, content = await client.download_chart_document(ctx, patient_id, document_id)
    else:
        content = await client.download_document(ctx, document_id)
    image, media_type = await render_page(content, detect_type(content[:256]), page)
    return Response(
        image,
        media_type=media_type,
        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
    )


@router.get(
    PATIENT + PAGE, operation_id="patientSourcePage", response_class=Response, responses=IMAGE
)
async def patient_page(ctx: Patient, client: MyDoc, document_id: str, page: int) -> Response:
    return await source_page(ctx, client, ctx.user_id, document_id, page)


@router.get(DOCTOR + PAGE, operation_id="chartSourcePage", response_class=Response, responses=IMAGE)
async def chart_page(
    ctx: Doctor, client: MyDoc, patient_id: str, document_id: str, page: int
) -> Response:
    return await source_page(ctx, client, patient_id, document_id, page)
