from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response
from fastapi.responses import JSONResponse

from app.api.dependencies import IdempotencyKey, MyDoc, require_role
from app.api.errors import ERRORS
from app.api.routes.patient import attachment
from app.integrations.mydoc.client import InvalidVisitTransitionError, ProtocolValidationError
from app.integrations.mydoc.models import RequestContext
from app.services.doctor import (
    Appointment,
    DoctorService,
    PatientChart,
    Protocol,
    ProtocolInput,
    ProtocolTemplate,
    SignatureInput,
    VisitStatus,
)
from app.services.patient import Document

router = APIRouter(prefix="/doctor", tags=["Врач"])

ScheduleContext = Annotated[RequestContext, Depends(require_role("doctor", "schedule"))]
StatusContext = Annotated[RequestContext, Depends(require_role("doctor", "visit_status"))]
ChartContext = Annotated[RequestContext, Depends(require_role("doctor", "chart"))]
ProtocolContext = Annotated[RequestContext, Depends(require_role("doctor", "protocols"))]


@router.get("/schedule", operation_id="schedule", response_model=list[Appointment])
async def schedule(ctx: ScheduleContext, client: MyDoc, day: Annotated[date, Query(alias="date")]):
    return await client.doctor_schedule(ctx, day)


@router.patch(
    "/visits/{visit_id}/status", operation_id="setVisitStatus", response_model=Appointment
)
async def set_visit_status(
    ctx: StatusContext, client: MyDoc, visit_id: str, data: VisitStatus, key: IdempotencyKey
):
    try:
        return await DoctorService(client, ctx).set_status(visit_id, data.status, key)
    except InvalidVisitTransitionError:
        return JSONResponse(
            {
                "error": {
                    "code": "validation_error",
                    "message": "Такой переход недоступен. Обновите расписание.",
                }
            },
            status_code=422,
        )


@router.get("/patients/{patient_id}/chart", operation_id="chart", response_model=PatientChart)
async def chart(ctx: ChartContext, client: MyDoc, patient_id: str):
    return await client.patient_chart(ctx, patient_id)


@router.get(
    "/patients/{patient_id}/documents/{document_id}/download",
    operation_id="downloadChartDocument",
    response_class=Response,
    responses={
        200: {
            "content": {
                "application/octet-stream": {"schema": {"type": "string", "format": "binary"}}
            }
        }
    },
)
async def download_chart_document(
    ctx: ChartContext, client: MyDoc, patient_id: str, document_id: str
) -> Response:
    metadata, content = await client.download_chart_document(ctx, patient_id, document_id)
    return Response(
        content,
        media_type="application/octet-stream",
        headers={
            "Content-Disposition": attachment(Document(**metadata), document_id),
            "Cache-Control": "no-store",
        },
    )


@router.get("/templates", operation_id="templates", response_model=list[ProtocolTemplate])
async def templates(ctx: ProtocolContext, client: MyDoc):
    return await client.protocol_templates(ctx)


@router.get("/visits/{visit_id}/protocol", operation_id="protocol", response_model=Protocol)
async def protocol(ctx: ProtocolContext, client: MyDoc, visit_id: str):
    return await client.get_protocol(ctx, visit_id)


@router.put("/visits/{visit_id}/protocol", operation_id="saveProtocol", response_model=Protocol)
async def save_protocol(
    ctx: ProtocolContext, client: MyDoc, visit_id: str, data: ProtocolInput, key: IdempotencyKey
):
    try:
        return await DoctorService(client, ctx).save(visit_id, data, key)
    except ProtocolValidationError as exc:
        if not exc.missing_fields:
            raise
        code = exc.code
        status, message = ERRORS[code]
        return JSONResponse(
            {"error": {"code": code, "message": message, "missing_fields": exc.missing_fields}},
            status_code=status,
        )


@router.post(
    "/visits/{visit_id}/protocol/sign", operation_id="signProtocol", response_model=Protocol
)
async def sign_protocol(
    ctx: ProtocolContext, client: MyDoc, visit_id: str, data: SignatureInput, key: IdempotencyKey
):
    return await DoctorService(client, ctx).sign(visit_id, data, key)


@router.post(
    "/visits/{visit_id}/protocol/publish", operation_id="publishProtocol", response_model=Protocol
)
async def publish_protocol(ctx: ProtocolContext, client: MyDoc, visit_id: str, key: IdempotencyKey):
    return await DoctorService(client, ctx).publish(visit_id, key)
