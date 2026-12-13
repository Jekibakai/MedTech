"""Кабинеты пациента и врача. У чата Angime отдельный маршрут и права."""

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.api.dependencies import CurrentContext, IdempotencyKey, MyDoc, require_role
from app.domain import follow_up as care
from app.integrations.mydoc.models import RequestContext
from app.services.follow_up import FollowUpService

router = APIRouter()
patient = APIRouter(prefix="/patient", tags=["План лечения"])
doctor = APIRouter(prefix="/doctor", tags=["Контроль лечения"])
Patient = Annotated[RequestContext, Depends(require_role("patient", "care"))]
PatientBooking = Annotated[RequestContext, Depends(require_role("patient", "booking"))]
Doctor = Annotated[RequestContext, Depends(require_role("doctor", "care"))]
PatientChat = Annotated[RequestContext, Depends(require_role("patient", "messages"))]
DoctorChat = Annotated[RequestContext, Depends(require_role("doctor", "messages"))]


@patient.get("/plans", summary="Планы по завершённым визитам")
async def patient_plans(
    ctx: Patient, client: MyDoc, visit_id: care.Identifier | None = None
) -> list[care.Plan]:
    return await FollowUpService(client, ctx).plans(visit_id)


@patient.get("/tasks", summary="Задачи пациента, фильтр по дате срока")
async def patient_tasks(ctx: Patient, client: MyDoc, day: date | None = None) -> list[care.Task]:
    return [t for t in await client.care_tasks(ctx) if day is None or t.due_date == day]


@patient.get(
    "/tasks/{task_id}/options",
    operation_id="taskServiceOptions",
    summary="Где сдать контрольный анализ в клинике контекста",
)
async def task_options(
    task_id: care.Identifier, ctx: PatientBooking, client: MyDoc
) -> list[care.ServiceOption]:
    return await client.care_task_options(ctx, task_id)


@patient.post("/tasks/{task_id}/completion", summary="Отметить выполнение")
async def complete_task(
    task_id: care.Identifier, ctx: Patient, client: MyDoc, key: IdempotencyKey
) -> care.Receipt:
    return await FollowUpService(client, ctx).execute(key, task_id, care.CompleteTask())


@patient.post(
    "/tasks/{task_id}/barriers", summary="Указать причину затруднения и получить варианты"
)
async def report_barrier(
    task_id: care.Identifier,
    body: care.ReportBarrier,
    ctx: Patient,
    client: MyDoc,
    key: IdempotencyKey,
) -> care.Receipt:
    return await FollowUpService(client, ctx).execute(key, task_id, body)


@patient.post("/tasks/{task_id}/submissions", summary="Передать документ врачу на проверку")
async def submit_result(
    task_id: care.Identifier,
    body: care.SubmitResult,
    ctx: Patient,
    client: MyDoc,
    key: IdempotencyKey,
) -> care.Receipt:
    return await FollowUpService(client, ctx).execute(key, task_id, body)


@patient.get("/contact-options", summary="Врачи завершённых визитов и условия общения")
async def contacts(
    ctx: PatientChat,
    client: MyDoc,
    visit_id: care.Identifier | None = None,
    task_id: care.Identifier | None = None,
    analysis_id: care.Identifier | None = None,
) -> list[care.Contact]:
    return await client.care_contacts(ctx, visit_id, task_id, analysis_id)


@patient.post("/cases", summary="Создать обращение с первым сообщением")
async def open_case(
    body: care.OpenCase, ctx: PatientChat, client: MyDoc, key: IdempotencyKey
) -> care.Receipt:
    return await FollowUpService(client, ctx).execute(key, body.visit_id, body)


@doctor.post("/visits/{visit_id}/tasks", summary="Поставить опубликованное назначение на контроль")
async def track_prescription(
    visit_id: care.Identifier,
    body: care.TrackPrescription,
    ctx: Doctor,
    client: MyDoc,
    key: IdempotencyKey,
) -> care.Receipt:
    return await FollowUpService(client, ctx).execute(key, visit_id, body)


@doctor.get("/follow-ups", summary="Мои пациенты на контроле")
async def follow_ups(
    ctx: Doctor, client: MyDoc, queue: care.Queue | None = None
) -> list[care.Task]:
    return await FollowUpService(client, ctx).queue(queue)


@doctor.post("/tasks/{task_id}/check-in", summary="Поручить Angime уточнить выполнение назначения")
async def schedule_check_in(
    task_id: care.Identifier,
    body: care.ScheduleCheckIn,
    ctx: Doctor,
    client: MyDoc,
    key: IdempotencyKey,
) -> care.Receipt:
    return await FollowUpService(client, ctx).execute(key, task_id, body)


@patient.post("/cases/{case_id}/check-in", summary="Ответить Angime и подготовить вопрос врачу")
async def reply_check_in(
    case_id: care.Identifier,
    body: care.ReplyCheckIn,
    ctx: PatientChat,
    client: MyDoc,
    key: IdempotencyKey,
) -> care.Receipt:
    return await FollowUpService(client, ctx).execute(key, case_id, body)


@doctor.get("/reviews", summary="Задачи с ожидающими проверки результатами")
async def reviews(ctx: Doctor, client: MyDoc) -> list[care.Task]:
    tasks = await FollowUpService(client, ctx).queue("pending_review")
    return sorted(tasks, key=lambda t: t.reviews[-1].submitted_at)


@doctor.post("/reviews/{review_id}/decision", summary="Принять результат или запросить уточнение")
async def decide(
    review_id: care.Identifier,
    body: care.ReviewDecision,
    ctx: Doctor,
    client: MyDoc,
    key: IdempotencyKey,
) -> care.Receipt:
    return await FollowUpService(client, ctx).execute(key, review_id, body)


@doctor.post("/cases/{case_id}/actions", summary="Действие врача по обращению")
async def case_action(
    case_id: care.Identifier,
    body: care.CaseAction,
    ctx: DoctorChat,
    client: MyDoc,
    key: IdempotencyKey,
) -> care.Receipt:
    return await FollowUpService(client, ctx).execute(key, case_id, body)


# Проверка роли на префиксе обязательна также для общих обработчиков.
shared = APIRouter(tags=["Сообщения"])


@shared.get("/cases", summary="Обращения текущего участника")
async def cases(
    ctx: CurrentContext, client: MyDoc, status: care.CaseStatus | None = None
) -> list[care.Case]:
    return [c for c in await client.care_cases(ctx, None) if status is None or c.status == status]


@shared.get("/cases/{case_id}", summary="Карточка обращения")
async def case_details(case_id: care.Identifier, ctx: CurrentContext, client: MyDoc) -> care.Case:
    (case,) = await client.care_cases(ctx, case_id)
    return case


@shared.get("/cases/{case_id}/messages", summary="История после номера сообщения")
async def messages(
    case_id: care.Identifier,
    ctx: CurrentContext,
    client: MyDoc,
    after: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> care.Messages:
    return await client.care_messages(ctx, case_id, after, limit)


@shared.post("/cases/{case_id}/messages", summary="Отправить сообщение")
async def send_message(
    case_id: care.Identifier,
    body: care.SendMessage,
    ctx: CurrentContext,
    client: MyDoc,
    key: IdempotencyKey,
) -> care.Receipt:
    return await FollowUpService(client, ctx).execute(key, case_id, body)


@shared.post("/cases/{case_id}/read", summary="Отметить прочтение до номера сообщения включительно")
async def read_messages(
    case_id: care.Identifier,
    body: care.ReadMessages,
    ctx: CurrentContext,
    client: MyDoc,
    key: IdempotencyKey,
) -> care.Receipt:
    return await FollowUpService(client, ctx).execute(key, case_id, body)


@router.get(
    "/patient/operations/status",
    dependencies=[Depends(require_role("patient"))],
    tags=["План лечения"],
    summary="Проверить операцию пациента по ключу",
)
@router.get(
    "/doctor/operations/status",
    dependencies=[Depends(require_role("doctor"))],
    tags=["Контроль лечения"],
    summary="Проверить операцию врача по ключу",
)
async def care_status(ctx: CurrentContext, client: MyDoc, key: IdempotencyKey) -> care.Receipt:
    return await FollowUpService(client, ctx).status(key)


router.include_router(patient)
router.include_router(doctor)
router.include_router(
    shared, prefix="/patient", dependencies=[Depends(require_role("patient", "messages"))]
)
router.include_router(
    shared, prefix="/doctor", dependencies=[Depends(require_role("doctor", "messages"))]
)
