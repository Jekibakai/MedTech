"""Доступ представителя. Профиль родителя не заменяет карту ребёнка."""

from datetime import timedelta

from pydantic import BaseModel

from app.integrations.mydoc.client import AccessDeniedError, MyDocClient
from app.integrations.mydoc.models import RequestContext
from app.services.patient import BookingPreview, Document, PatientService, Visit


class ChildSummary(BaseModel):
    appointments: list[Visit]
    documents: list[Document]
    slots: list[BookingPreview]


async def child_service(client: MyDocClient, parent: RequestContext, child_id: str, feature: str):
    ctx = await client.family_context(parent, child_id)
    if (ctx.user_id, ctx.role, ctx.clinic_id, ctx.branch_id) != (
        child_id,
        "patient",
        parent.clinic_id,
        parent.branch_id,
    ) or feature not in ctx.features:
        raise AccessDeniedError
    return PatientService(client, ctx)


async def child_summary(client: MyDocClient, parent: RequestContext, child_id: str):
    service = await child_service(client, parent, child_id, "visits")
    ctx = service.ctx
    visits = [
        v
        for v in await service.visits(None)
        if v.slot.branch_id == ctx.branch_id and v.status in ("created", "confirmed")
    ]
    documents = []
    if "documents" in ctx.features:
        documents = [
            d
            for d in await service.documents(None)
            if d.branch_id == ctx.branch_id and d.media_type == "text/plain"
        ]
    slots = []
    if "booking" in ctx.features:
        candidates = await client.free_slots(
            query="",
            clinic_id=ctx.clinic_id,
            branch_id=ctx.branch_id,
            day_from=client.now.date(),
            day_to=client.now.date() + timedelta(days=30),
        )
        for slot in sorted(candidates, key=lambda s: s.start)[:20]:
            if (
                slot.start <= client.now
                or slot.branch_id != ctx.branch_id
                or slot.clinic_id != ctx.clinic_id
            ):
                continue
            details = await service.preview(slot.id)
            if isinstance(details, BookingPreview):
                slots.append(details)
    return ChildSummary(appointments=visits, documents=documents, slots=slots)
