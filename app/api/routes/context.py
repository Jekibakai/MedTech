from fastapi import APIRouter, Request

from app.api.dependencies import BearerToken, CurrentAccess, CurrentContext, MyDoc
from app.integrations.mydoc.models import Access, ContextOverview
from app.services.notifications import Options, Preference

router = APIRouter(prefix="/context", tags=["Контекст"])


@router.get(
    "",
    operation_id="available_contexts",
    summary="Получить роли, клиники, филиалы и функции из МИС",
)
async def available_contexts(access: CurrentAccess) -> Access:
    return access


@router.get(
    "/current",
    operation_id="current_context",
    summary="Проверить выбор и получить доступные услуги и приёмы",
)
async def current_context(ctx: CurrentContext, client: MyDoc) -> ContextOverview:
    """Выбор действует только в этом запросе. Повторяйте три заголовка в кабинете."""
    return await client.context_overview(ctx)


@router.get("/notifications", operation_id="notificationOptions")
async def notification_options(
    request: Request, ctx: CurrentContext, token: BearerToken
) -> Options:
    return request.app.state.alerts.options(ctx, token)


@router.put("/notifications", operation_id="setNotifications")
async def set_notifications(
    request: Request, ctx: CurrentContext, token: BearerToken, client: MyDoc, body: Preference
) -> Options:
    return await request.app.state.alerts.subscribe(client, ctx, token, body)
