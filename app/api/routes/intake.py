"""Анкета пациента к визиту и сводка для врача (6.4)."""

from fastapi import APIRouter, Depends

from app.ai.factory import build_provider
from app.ai.providers.base import LLMProvider
from app.api.dependencies import CurrentContext, IdempotencyKey, MyDoc, require_role
from app.core.config import get_settings
from app.domain.follow_up import Identifier
from app.domain.intake import Intake, IntakeInput
from app.services.intake import IntakeService

router = APIRouter(tags=["Анкета"])
PatientVisit = Depends(require_role("patient", "visits"))
DoctorChart = Depends(require_role("doctor", "chart"))


def intake_provider() -> LLMProvider | None:
    """Модель создаётся только при отправке с согласием пациента, не на каждый запрос."""
    return build_provider(get_settings())


@router.get(
    "/patient/visits/{visit_id}/intake",
    summary="Отправленная анкета пациента",
    dependencies=[PatientVisit],
)
async def patient_intake(visit_id: Identifier, ctx: CurrentContext, client: MyDoc) -> Intake:
    return await IntakeService(client, ctx).get(visit_id)


@router.post(
    "/patient/visits/{visit_id}/intake",
    summary="Отправить анкету врачу",
    dependencies=[PatientVisit],
)
async def submit_intake(
    visit_id: Identifier,
    body: IntakeInput,
    ctx: CurrentContext,
    client: MyDoc,
    key: IdempotencyKey,
) -> Intake:
    factory = intake_provider if get_settings().allow_external_medical_ai else None
    return await IntakeService(client, ctx, factory).submit(visit_id, body, key)


@router.get(
    "/doctor/visits/{visit_id}/intake",
    summary="Анкета и сводка к приёму",
    dependencies=[DoctorChart],
)
async def doctor_intake(visit_id: Identifier, ctx: CurrentContext, client: MyDoc) -> Intake:
    return await IntakeService(client, ctx).get(visit_id)
