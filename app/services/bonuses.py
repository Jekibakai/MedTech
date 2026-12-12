"""Баланс и условия возвращает МИС в выбранном контексте пациента."""

from datetime import date

from pydantic import BaseModel

from app.integrations.mydoc.client import AccessDeniedError, MyDocClient
from app.integrations.mydoc.models import Amount, RequestContext


class BonusEntry(BaseModel):
    branch_id: str
    date: date
    amount: Amount
    expires: date | None


class Bonuses(BaseModel):
    clinic_id: str
    balance: Amount
    terms: str
    history: list[BonusEntry]


async def get_bonuses(client: MyDocClient, ctx: RequestContext) -> Bonuses:
    result = Bonuses.model_validate(await client.patient_bonuses(ctx))
    # Счёт бонусов один на клинику; строки истории могут быть из любого её филиала.
    if result.clinic_id != ctx.clinic_id:
        raise AccessDeniedError
    return result
