import mimetypes
import re
from datetime import date
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, TypeAdapter

from app.ai.factory import build_provider
from app.ai.providers.base import LLMProvider
from app.api.dependencies import IdempotencyKey, MyDoc, require_role
from app.api.errors import ERRORS, error
from app.core.config import get_settings
from app.domain.lab_trends import ExplainRequest, LabExplanation, LabSeriesList
from app.integrations.mydoc.client import AccessDeniedError
from app.integrations.mydoc.models import Doctor, FamilyProfile, RequestContext, Service, Slot
from app.services import angime
from app.services.doctor import Analysis
from app.services.family import ChildSummary, child_service, child_summary
from app.services.lab_trends import LabTrendsService
from app.services.patient import BookingPreview, Document, Entry, Home, PatientService, Visit
from app.services.waitlist import WaitChoice, WaitStatus

router = APIRouter(prefix="/patient", tags=["Пациент"])

BookingContext = Annotated[RequestContext, Depends(require_role("patient", "booking"))]
VisitsContext = Annotated[RequestContext, Depends(require_role("patient", "visits"))]
HistoryContext = Annotated[RequestContext, Depends(require_role("patient", "history"))]
AnalysesContext = Annotated[RequestContext, Depends(require_role("patient", "analyses"))]
DocumentsContext = Annotated[RequestContext, Depends(require_role("patient", "documents"))]


class SlotChoice(BaseModel):
    slot_id: str


def slot_taken(slots: list[Slot]) -> JSONResponse:
    status, message = ERRORS["slot_taken"]
    alternatives = TypeAdapter(list[Slot]).dump_python(slots, mode="json")
    return JSONResponse(
        {"error": {"code": "slot_taken", "message": message, "alternatives": alternatives}},
        status_code=status,
    )


@router.get("/home", operation_id="patientHome")
async def home(ctx: VisitsContext, client: MyDoc) -> Home:
    return await PatientService(client, ctx).home()


@router.get("/services", operation_id="services")
async def services(ctx: BookingContext, client: MyDoc, q: str = "") -> list[Service]:
    return await client.patient_services(ctx, q)


@router.get("/doctors", operation_id="doctors")
async def doctors(ctx: BookingContext, client: MyDoc, service_id: str) -> list[Doctor]:
    return await client.patient_doctors(ctx, service_id)


@router.get("/dates", operation_id="availableDates", response_model=list[date])
async def dates(
    ctx: BookingContext,
    client: MyDoc,
    service_id: str,
    doctor_id: str,
    date_from: date,
    date_to: date,
) -> list[date] | JSONResponse:
    if date_to < date_from:
        return error("validation_error")
    return await PatientService(client, ctx).dates(service_id, doctor_id, date_from, date_to)


@router.get("/slots", operation_id="availableSlots")
async def available_slots(
    ctx: BookingContext,
    client: MyDoc,
    service_id: str,
    doctor_id: str,
    day: Annotated[date, Query(alias="date")],
) -> list[Slot]:
    return await PatientService(client, ctx).slots(service_id, doctor_id, day, day)


@router.get("/slots/{slot_id}", operation_id="previewSlot", response_model=BookingPreview)
async def preview(
    ctx: BookingContext, client: MyDoc, slot_id: str
) -> BookingPreview | JSONResponse:
    result = await PatientService(client, ctx).preview(slot_id)
    return slot_taken(result) if isinstance(result, list) else result


@router.post("/bookings/confirm", operation_id="confirmBooking", response_model=Visit)
async def confirm(
    request: Request, ctx: BookingContext, client: MyDoc, data: SlotChoice, key: IdempotencyKey
) -> Visit | JSONResponse:
    result = await PatientService(client, ctx).confirm(data.slot_id, key)
    if isinstance(result, list):
        return slot_taken(result)
    # Диалог Angime получает итог «записан» только по ответу МИС (отчёт панели, стр. 17).
    angime.inbox_of(request.app.state).booked(
        ctx.clinic_id, ctx.branch_id, ctx.user_id, data.slot_id, result.id
    )
    return result


@router.get("/bookings/status", operation_id="bookingStatus", response_model=Visit)
async def booking_status(ctx: BookingContext, client: MyDoc, key: IdempotencyKey) -> Visit:
    return await PatientService(client, ctx).status(key)


@router.get("/visits", operation_id="visits")
async def visits(ctx: VisitsContext, client: MyDoc, status: str | None = None) -> list[Visit]:
    return await PatientService(client, ctx).visits(status)


@router.get("/visits/{visit_id}", operation_id="visit")
async def visit(ctx: VisitsContext, client: MyDoc, visit_id: str) -> Visit:
    return await PatientService(client, ctx).visit(await client.patient_visit(ctx, visit_id))


@router.post("/visits/{visit_id}/cancel", operation_id="cancelVisit")
async def cancel(ctx: VisitsContext, client: MyDoc, visit_id: str, key: IdempotencyKey) -> Visit:
    return await PatientService(client, ctx).change_visit(visit_id, key)


@router.post("/visits/{visit_id}/reschedule", operation_id="rescheduleVisit", response_model=Visit)
async def reschedule(
    request: Request,
    ctx: VisitsContext,
    client: MyDoc,
    visit_id: str,
    data: SlotChoice,
    key: IdempotencyKey,
) -> Visit | JSONResponse:
    result = await PatientService(client, ctx).reschedule(visit_id, data.slot_id, key)
    if isinstance(result, list):
        return slot_taken(result)
    alerts = getattr(request.app.state, "alerts", None)
    if alerts is not None:
        alerts.waitlist.accepted(ctx, visit_id, data.slot_id)
    return result


@router.get("/history", operation_id="history")
async def history(ctx: HistoryContext, client: MyDoc, visit_id: str | None = None) -> list[Entry]:
    return await PatientService(client, ctx).history(visit_id)


@router.get("/analyses", operation_id="analyses", response_model=list[Analysis])
async def analyses(ctx: AnalysesContext, client: MyDoc) -> list[dict]:
    return await client.patient_analyses(ctx)


def lab_provider() -> LLMProvider | None:
    """Модель создаётся только для объяснения с согласием пациента."""
    return build_provider(get_settings())


@router.get("/analyses/series", operation_id="analysisSeries")
async def analysis_series(
    ctx: AnalysesContext,
    client: MyDoc,
    date_from: date | None = None,
    date_to: date | None = None,
) -> LabSeriesList:
    if date_from and date_to and date_from > date_to:
        raise RequestValidationError([{"loc": ("query", "date_from"), "msg": "period"}])
    return await LabTrendsService(client, ctx).series(date_from, date_to)


@router.post("/analyses/explain", operation_id="explainAnalysisSeries")
async def explain_analysis_series(
    ctx: AnalysesContext, client: MyDoc, body: ExplainRequest
) -> LabExplanation:
    factory = lab_provider if get_settings().allow_external_medical_ai else None
    return await LabTrendsService(client, ctx, factory).explain(body)


@router.get("/documents", operation_id="documents")
async def documents(
    ctx: DocumentsContext, client: MyDoc, visit_id: str | None = None
) -> list[Document]:
    return await PatientService(client, ctx).documents(visit_id)


@router.get(
    "/documents/{document_id}/download",
    operation_id="downloadDocument",
    response_class=Response,
    responses={
        200: {
            "headers": {
                "X-Clinic-Id": {"schema": {"type": "string"}},
                "X-Branch-Id": {"schema": {"type": "string"}},
                "X-Document-Date": {"schema": {"type": "string", "format": "date"}},
            },
            "content": {
                "application/octet-stream": {"schema": {"type": "string", "format": "binary"}}
            },
        }
    },
)
async def download(ctx: DocumentsContext, client: MyDoc, document_id: str) -> Response:
    content = await client.download_document(ctx, document_id)
    docs = await PatientService(client, ctx).documents(None)
    doc = next((d for d in docs if d.id == document_id), None)
    if doc is None or doc.clinic_id != ctx.clinic_id:
        return error("access_denied")
    return Response(
        content,
        media_type="application/octet-stream",
        headers={
            "Content-Disposition": attachment(doc, document_id),
            "Cache-Control": "no-store",
            "X-Clinic-Id": doc.clinic_id,
            "X-Branch-Id": doc.branch_id,
            "X-Document-Date": doc.date.isoformat(),
        },
    )


def attachment(doc: Document, document_id: str) -> str:
    """Имя файла для телефона: кириллица — в filename* (RFC 6266), латиница — запасное имя."""
    extension = mimetypes.guess_extension(doc.media_type) or ""
    if doc.media_type == "image/heic":
        extension = ".heic"  # В slim-образе может не быть системного mime.types.
    fallback = re.sub(r"[^A-Za-z0-9._-]", "_", document_id) + extension
    name = f"{doc.name} {doc.date.isoformat()}{extension}"
    return f"attachment; filename=\"{fallback}\"; filename*=UTF-8''{quote(name)}"


@router.get("/visits/{visit_id}/waitlist", operation_id="waitStatus")
async def wait_status(
    request: Request, ctx: VisitsContext, client: MyDoc, visit_id: str
) -> WaitStatus:
    return await request.app.state.alerts.waitlist.status(client, ctx, visit_id)


@router.put("/visits/{visit_id}/waitlist", operation_id="waitChoice")
async def wait_choice(
    request: Request, ctx: VisitsContext, client: MyDoc, visit_id: str, data: WaitChoice
) -> WaitStatus:
    return await request.app.state.alerts.waitlist.status(client, ctx, visit_id, data)


@router.get("/family", operation_id="familyProfiles")
async def family_profiles(ctx: VisitsContext, client: MyDoc) -> list[FamilyProfile]:
    return await client.family_profiles(ctx)


@router.get("/family/{child_id}", operation_id="childSummary")
async def family_summary(ctx: VisitsContext, client: MyDoc, child_id: str) -> ChildSummary:
    return await child_summary(client, ctx, child_id)


@router.get("/family/{child_id}/documents/{document_id}", operation_id="childDocument")
async def child_document(
    ctx: DocumentsContext, client: MyDoc, child_id: str, document_id: str
) -> str:
    service = await child_service(client, ctx, child_id, "documents")
    if not any(
        d.id == document_id and d.branch_id == ctx.branch_id and d.media_type == "text/plain"
        for d in await service.documents(None)
    ):
        raise AccessDeniedError
    return (await client.download_document(service.ctx, document_id)).decode("utf-8")


@router.post("/family/{child_id}/booking", operation_id="childBooking", response_model=Visit)
async def child_booking(
    ctx: BookingContext, client: MyDoc, child_id: str, data: SlotChoice, key: IdempotencyKey
) -> Visit | JSONResponse:
    service = await child_service(client, ctx, child_id, "booking")
    result = await service.confirm(data.slot_id, key)
    return slot_taken(result) if isinstance(result, list) else result


@router.get("/family/{child_id}/booking", operation_id="childBookingStatus")
async def child_booking_status(
    ctx: BookingContext, client: MyDoc, child_id: str, key: IdempotencyKey
) -> Visit:
    service = await child_service(client, ctx, child_id, "booking")
    visit = await service.status(key)
    if visit.slot.branch_id != ctx.branch_id:
        raise AccessDeniedError
    return visit
