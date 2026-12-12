"""Планирование за один приезд и проверка записей в личном кабинете."""

from typing import Annotated

from fastapi import APIRouter, Depends

from app.api.dependencies import IdempotencyKey, MyDoc, require_role
from app.domain.planner import (
    DuplicateCheck,
    DuplicateResult,
    PlanConfirmation,
    PlanOutcome,
    PlanQuery,
    PlanSearch,
)
from app.integrations.mydoc.models import RequestContext
from app.services.planner import PlannerService

router = APIRouter(prefix="/patient/planner", tags=["За один приезд"])
Patient = Annotated[RequestContext, Depends(require_role("patient", "booking"))]


@router.post("/check", summary="Проверить похожие записи и пересечения")
async def check_duplicates(ctx: Patient, client: MyDoc, body: DuplicateCheck) -> DuplicateResult:
    return await client.planner_check(ctx, body)


@router.post("/search", summary="Найти до трёх маршрутов в одном филиале")
async def search_plans(ctx: Patient, client: MyDoc, body: PlanQuery) -> PlanSearch:
    return await client.planner_search(ctx, body)


@router.post("/confirm", summary="Подтвердить условия и записаться на недостающие процедуры")
async def confirm_plan(
    ctx: Patient, client: MyDoc, body: PlanConfirmation, key: IdempotencyKey
) -> PlanOutcome:
    return await PlannerService(client, ctx).confirm(body, key)


@router.get("/status", summary="Сверить состояние плана по ключу без новых записей")
async def plan_status(ctx: Patient, client: MyDoc, key: IdempotencyKey) -> PlanOutcome:
    return await PlannerService(client, ctx).status(key)
