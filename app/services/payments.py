"""Платёж создаётся только после проверки ключа в МИС. В шлюзе нет копии статуса."""

from dataclasses import dataclass
from datetime import date
from typing import Literal

from pydantic import AnyUrl, BaseModel

from app.integrations.mydoc.client import (
    AccessDeniedError,
    MyDocClient,
    MyDocValidationError,
    NotFoundError,
    UnavailableError,
)
from app.integrations.mydoc.models import Amount, RequestContext


class PaymentRequest(BaseModel):
    visit_id: str


class Payment(BaseModel):
    id: str
    visit_id: str
    clinic_id: str
    branch_id: str
    date: date
    amount: Amount
    prepaid: Amount
    status: Literal["pending", "paid", "failed", "refunded"]
    checkout_url: AnyUrl | None
    document_ids: list[str]


@dataclass
class PaymentService:
    client: MyDocClient
    ctx: RequestContext

    def _payment(self, row: dict) -> Payment:
        result = Payment.model_validate(row)
        # Платежи — по клинике (CLAUDE.md, правило 3); branch_id показывает, где оплачено.
        if result.clinic_id != self.ctx.clinic_id:
            raise AccessDeniedError
        return result

    async def history(self) -> list[Payment]:
        return [self._payment(row) for row in await self.client.patient_payments(self.ctx)]

    async def status(self, key: str) -> Payment:
        return self._payment(await self.client.payment_status(self.ctx, key))

    async def _find(self, key: str) -> Payment | None:
        try:
            return await self.status(key)
        except NotFoundError:
            return None

    async def create(self, visit_id: str, key: str) -> Payment:
        payment = await self._find(key)
        if payment is None:
            try:
                payment = self._payment(await self.client.create_payment(self.ctx, visit_id, key))
            except UnavailableError:
                # Ответ мог потеряться уже после создания. Второй POST здесь недопустим.
                payment = await self._find(key)
                if payment is None:
                    raise
        if payment.visit_id != visit_id:
            raise MyDocValidationError
        return payment
