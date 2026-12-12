from typing import Annotated

from fastapi import APIRouter, Depends

from app.api.dependencies import IdempotencyKey, MyDoc, require_role
from app.integrations.mydoc.models import RequestContext
from app.services.payments import Payment, PaymentRequest, PaymentService

router = APIRouter(prefix="/patient/payments", tags=["Пациент"])
PaymentContext = Annotated[RequestContext, Depends(require_role("patient", "payments"))]


@router.get("", operation_id="payments")
async def payments(ctx: PaymentContext, client: MyDoc) -> list[Payment]:
    return await PaymentService(client, ctx).history()


@router.post("", operation_id="createPayment")
async def create_payment(
    ctx: PaymentContext, client: MyDoc, data: PaymentRequest, key: IdempotencyKey
) -> Payment:
    return await PaymentService(client, ctx).create(data.visit_id, key)


@router.get("/status", operation_id="paymentStatus")
async def payment_status(ctx: PaymentContext, client: MyDoc, key: IdempotencyKey) -> Payment:
    return await PaymentService(client, ctx).status(key)
