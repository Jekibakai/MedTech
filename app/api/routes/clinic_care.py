"""Сопровождение. Редакции, календарь, политика общения и отчёты клиники."""

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends

from app.api.dependencies import CurrentContext, IdempotencyKey, MyDoc, require_role
from app.api.routes.follow_up import Doctor, Patient, PatientChat
from app.domain import clinic_care as clinic
from app.domain import follow_up as care
from app.integrations.mydoc.models import RequestContext
from app.services.follow_up import FollowUpService

router = APIRouter(tags=["Клиника и календарь"])
Manager = Annotated[RequestContext, Depends(require_role("doctor", "clinic_settings"))]
Reporting = Annotated[RequestContext, Depends(require_role("doctor", "clinic_reports"))]
Payments = Annotated[RequestContext, Depends(require_role("patient", "payments"))]


@router.post(
    "/doctor/tasks/{task_id}/revisions/preview", summary="Проверить будущую редакцию без сохранения"
)
async def preview_revision(
    task_id: care.Identifier, body: care.TrackPrescription, ctx: Doctor, client: MyDoc
) -> clinic.RevisionPreview:
    return await client.clinic_preview(ctx, task_id, body)


@router.post(
    "/doctor/tasks/{task_id}/revisions/publish", summary="Подтвердить редакцию и обновить календарь"
)
async def publish_revision(
    task_id: care.Identifier,
    body: care.PublishPrescription,
    ctx: Doctor,
    client: MyDoc,
    key: IdempotencyKey,
) -> care.Receipt:
    return await FollowUpService(client, ctx).execute(key, task_id, body)


@router.get(
    "/patient/tasks/{task_id}/history",
    dependencies=[Depends(require_role("patient", "care"))],
    summary="Редакции и выполненные задачи",
)
@router.get(
    "/doctor/tasks/{task_id}/history",
    dependencies=[Depends(require_role("doctor", "care"))],
    summary="История контроля назначения",
)
async def care_history(
    task_id: care.Identifier, ctx: CurrentContext, client: MyDoc
) -> list[care.Task]:
    return await client.clinic_history(ctx, task_id)


@router.post("/patient/tasks/{task_id}/reminders", summary="Настроить время для всего назначения")
async def set_reminder(
    task_id: care.Identifier,
    body: care.ReminderPreference,
    ctx: Patient,
    client: MyDoc,
    key: IdempotencyKey,
) -> care.Receipt:
    return await FollowUpService(client, ctx).execute(key, task_id, body)


@router.get("/patient/reminders", summary="Неотправленные напоминания филиала")
async def reminders(ctx: Patient, client: MyDoc) -> list[clinic.Reminder]:
    return await client.clinic_reminders(ctx)


@router.post(
    "/patient/reminders/{task_id}/claim", summary="Получить право показать одно уведомление"
)
async def claim_reminder(
    task_id: care.Identifier,
    body: care.ClaimReminder,
    ctx: Patient,
    client: MyDoc,
    key: IdempotencyKey,
) -> care.Receipt:
    return await FollowUpService(client, ctx).execute(key, task_id, body)


@router.get("/doctor/contact-policy", summary="Условия обращений в выбранном филиале")
async def contact_policy(ctx: Manager, client: MyDoc) -> clinic.PolicyView:
    return await client.clinic_policy(ctx)


@router.post("/doctor/contact-policy", summary="Сохранить условия обращений в филиале")
async def update_policy(
    body: care.UpdateContactPolicy, ctx: Manager, client: MyDoc, key: IdempotencyKey
) -> care.Receipt:
    return await FollowUpService(client, ctx).execute(key, ctx.branch_id, body)


@router.get("/doctor/care-report", summary="Обезличенная статистика филиала за период")
async def care_report(start: date, end: date, ctx: Reporting, client: MyDoc) -> clinic.CareReport:
    return await client.clinic_report(ctx, start, end)


@router.get("/patient/consultation-payments", summary="Подтверждённые демо-оплаты консультаций")
async def consultation_payments(ctx: Payments, client: MyDoc) -> list[clinic.ConsultationPayment]:
    return await client.clinic_payments(ctx)


@router.post(
    "/patient/cases/{case_id}/repeat-visits", summary="Связать запись с предложением врача"
)
async def link_repeat_visit(
    case_id: care.Identifier,
    body: care.LinkVisit,
    ctx: PatientChat,
    client: MyDoc,
    key: IdempotencyKey,
) -> care.Receipt:
    return await FollowUpService(client, ctx).execute(key, case_id, body)
