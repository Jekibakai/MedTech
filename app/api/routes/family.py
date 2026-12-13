"""Семейный кабинет (6.7): список детей, чьи данные может открыть представитель."""

from typing import Annotated

from fastapi import APIRouter, Depends

from app.api.dependencies import CurrentAccess, MyDoc, require_role
from app.integrations.mydoc.models import RequestContext
from app.services.family import FamilyMember, members

router = APIRouter(prefix="/patient", tags=["Семья"])
# С X-Patient-Id этот путь закрыт (не в белом списке представителя): список — только свой.
Patient = Annotated[RequestContext, Depends(require_role("patient"))]


@router.get("/family", operation_id="family", summary="Дети и права представителя")
async def family(ctx: Patient, access: CurrentAccess, client: MyDoc) -> list[FamilyMember]:
    return await members(client, access)
