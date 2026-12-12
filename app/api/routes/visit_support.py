"""Подготовка, анкета, вопросы и проверка понимания назначений."""

from fastapi import APIRouter, Depends

from app.api.dependencies import CurrentContext, IdempotencyKey, MyDoc, require_role
from app.domain.visit_support import SupportCommand, VisitSupport

router = APIRouter()
shared = APIRouter(tags=["Визит"])


@shared.get(
    "/visits/{visit_id}/support", summary="Подготовка, состояние, вопросы и ожидаемая задержка"
)
async def get_support(ctx: CurrentContext, client: MyDoc, visit_id: str) -> VisitSupport:
    return await client.visit_support(ctx, visit_id)


@shared.post("/visits/{visit_id}/support", summary="Обновить подготовку или ответить на вопрос")
async def post_support(
    ctx: CurrentContext, client: MyDoc, visit_id: str, body: SupportCommand, key: IdempotencyKey
) -> VisitSupport:
    return await client.update_support(ctx, visit_id, body, key)


router.include_router(
    shared, prefix="/patient", dependencies=[Depends(require_role("patient", "visits"))]
)
router.include_router(
    shared, prefix="/doctor", dependencies=[Depends(require_role("doctor", "chart"))]
)
