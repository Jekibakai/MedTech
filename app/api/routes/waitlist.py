"""Лист ожидания на более раннее время (6.3)."""

from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response

from app.api.dependencies import IdempotencyKey, MyDoc, require_role
from app.core.config import get_settings
from app.domain.follow_up import Identifier
from app.domain.waitlist import JoinWaitlist, WaitlistEntry
from app.integrations.mydoc.models import RequestContext
from app.services.patient import Visit
from app.services.waitlist import WaitlistService, WaitlistStore

router = APIRouter(prefix="/patient/waitlist", tags=["Лист ожидания"])
Patient = Annotated[RequestContext, Depends(require_role("patient", "booking"))]


def get_waitlist(request: Request) -> WaitlistStore:
    """Одна очередь на процесс шлюза; создаётся при первом обращении."""
    store = getattr(request.app.state, "waitlist", None)
    if store is None:
        ttl = timedelta(minutes=get_settings().waitlist_offer_ttl_minutes)
        store = request.app.state.waitlist = WaitlistStore(ttl=ttl)
    return store


Store = Annotated[WaitlistStore, Depends(get_waitlist)]


@router.get("", operation_id="waitlist", summary="Мои записи в листе ожидания")
async def entries(ctx: Patient, client: MyDoc, store: Store) -> list[WaitlistEntry]:
    return await WaitlistService(client, ctx, store).entries()


@router.post("", operation_id="joinWaitlist", summary="Встать в лист ожидания")
async def join(
    ctx: Patient, client: MyDoc, store: Store, body: JoinWaitlist, key: IdempotencyKey
) -> WaitlistEntry:
    return await WaitlistService(client, ctx, store).join(body, key)


@router.delete(
    "/{entry_id}", operation_id="leaveWaitlist", status_code=204, summary="Выйти из листа"
)
async def leave(entry_id: Identifier, ctx: Patient, client: MyDoc, store: Store) -> Response:
    await WaitlistService(client, ctx, store).leave(entry_id)
    return Response(status_code=204)


@router.post(
    "/offers/{offer_id}/accept",
    operation_id="acceptWaitlistOffer",
    response_model=Visit,
    summary="Согласиться на перенос",
)
async def accept(
    offer_id: Identifier, ctx: Patient, client: MyDoc, store: Store, key: IdempotencyKey
) -> Visit:
    return await WaitlistService(client, ctx, store).accept(offer_id, key)


@router.post(
    "/offers/{offer_id}/decline",
    operation_id="declineWaitlistOffer",
    summary="Оставить прежнее время",
)
async def decline(offer_id: Identifier, ctx: Patient, client: MyDoc, store: Store) -> WaitlistEntry:
    return await WaitlistService(client, ctx, store).decline(offer_id)
