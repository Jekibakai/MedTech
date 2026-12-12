from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse

from app.api.dependencies import IdempotencyKey, MyDoc, require_role
from app.api.errors import ERRORS
from app.integrations.mydoc.client import ProtocolValidationError
from app.integrations.mydoc.models import RequestContext
from app.services.doctor import (
    Appointment,
    DoctorService,
    PatientChart,
    Protocol,
    ProtocolInput,
    ProtocolTemplate,
)

router = APIRouter(prefix="/doctor", tags=["Врач"])

ScheduleContext = Annotated[RequestContext, Depends(require_role("doctor", "schedule"))]
ChartContext = Annotated[RequestContext, Depends(require_role("doctor", "chart"))]
ProtocolContext = Annotated[RequestContext, Depends(require_role("doctor", "protocols"))]


@router.get("/schedule", operation_id="schedule", response_model=list[Appointment])
async def schedule(ctx: ScheduleContext, client: MyDoc, day: Annotated[date, Query(alias="date")]):
    return await client.doctor_schedule(ctx, day)


@router.get("/patients/{patient_id}/chart", operation_id="chart", response_model=PatientChart)
async def chart(ctx: ChartContext, client: MyDoc, patient_id: str):
    return await client.patient_chart(ctx, patient_id)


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
    "/visits/{visit_id}/protocol/publish", operation_id="publishProtocol", response_model=Protocol
)
async def publish_protocol(ctx: ProtocolContext, client: MyDoc, visit_id: str, key: IdempotencyKey):
    return await DoctorService(client, ctx).publish(visit_id, key)
