from typing import Annotated

from fastapi import APIRouter, Depends

from app.api.dependencies import MyDoc, require_role
from app.domain.identity import Profile, ProfileUpdate
from app.integrations.mydoc.models import RequestContext

router = APIRouter(prefix="/patient", tags=["Пациент"])
# Карта пациента одна на платформу MyDoc, поэтому профиль не зависит от выбранной клиники.
# Контекст всё равно обязателен: права роли пациента МИС проверяет на каждый запрос.
PatientContext = Annotated[RequestContext, Depends(require_role("patient"))]


@router.get("/profile", operation_id="patient_profile", summary="Личные и контактные данные")
async def patient_profile(ctx: PatientContext, client: MyDoc) -> Profile:
    """ИИН скрыт, кроме последних 4 цифр. `editable` — поля, которые MyDoc разрешает менять."""
    return await client.patient_profile(ctx)


@router.patch(
    "/profile", operation_id="update_patient_profile", summary="Изменить разрешённые поля профиля"
)
async def update_patient_profile(
    data: ProfileUpdate, ctx: PatientContext, client: MyDoc
) -> Profile:
    """ФИО, ИИН, дату рождения и телефон меняет только регистратура. Поля не из `editable`
    отклоняются (422). `expected_version` устарел — 409, перечитайте профиль. Повтор уже
    применённого изменения после обрыва возвращает текущий профиль."""
    return await client.update_profile(ctx, data)
