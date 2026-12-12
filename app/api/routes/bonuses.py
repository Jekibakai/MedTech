from typing import Annotated

from fastapi import APIRouter, Depends

from app.api.dependencies import MyDoc, require_role
from app.integrations.mydoc.models import RequestContext
from app.services.bonuses import Bonuses, get_bonuses

router = APIRouter(prefix="/patient", tags=["Пациент"])
BonusContext = Annotated[RequestContext, Depends(require_role("patient", "bonuses"))]


@router.get("/bonuses", operation_id="bonuses")
async def bonuses(ctx: BonusContext, client: MyDoc) -> Bonuses:
    return await get_bonuses(client, ctx)
