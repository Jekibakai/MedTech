from fastapi import APIRouter

from app.api.dependencies import CurrentAccess, CurrentContext, MyDoc
from app.integrations.mydoc.models import Access, ContextOverview

router = APIRouter(prefix="/context", tags=["Контекст"])


@router.get("", summary="Получить роли, клиники, филиалы и функции из МИС")
async def available_contexts(access: CurrentAccess) -> Access:
    return access


@router.get("/current", summary="Проверить выбор и получить доступные услуги и приёмы")
async def current_context(ctx: CurrentContext, client: MyDoc) -> ContextOverview:
    """Выбор действует только в этом запросе. Повторяйте три заголовка в кабинете."""
    return await client.context_overview(ctx)
