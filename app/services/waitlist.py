"""Очередь предложений. Место остаётся свободным в МИС до подтверждения переноса."""

import asyncio
from dataclasses import dataclass, field
from time import monotonic

from pydantic import BaseModel

from app.integrations.mydoc.client import (
    AccessDeniedError,
    MyDocClient,
    MyDocError,
    NotFoundError,
    StateConflictError,
)
from app.integrations.mydoc.models import RequestContext
from app.services.auth import select_context
from app.services.patient import PatientService


class WaitStatus(BaseModel):
    joined: bool
    slot_id: str | None = None
    seconds_left: int = 0


class WaitChoice(BaseModel):
    join: bool
    original_slot_id: str


@dataclass
class Entry:
    original: str
    offer: str | None = None
    expires: float = 0
    skipped: set[str] = field(default_factory=set)


class WaitingList:
    def __init__(self):
        self.entries: dict[tuple[str, str, str, str], Entry] = {}
        self.lock = asyncio.Lock()
        # Для отчёта Angime: какие освободившиеся места предлагались и какие заняли из листа.
        self.offered: set[tuple[str, str, str]] = set()
        self.refilled: set[tuple[str, str, str]] = set()

    def accepted(self, ctx: RequestContext, visit_id: str, slot_id: str) -> None:
        """Перенос подтверждён МИС на предложенное из листа место."""
        k = (ctx.user_id, ctx.clinic_id, ctx.branch_id, visit_id)
        entry = self.entries.get(k)
        if entry and entry.offer == slot_id:
            self.refilled.add((ctx.clinic_id, ctx.branch_id, slot_id))
            self.entries.pop(k, None)

    def counts(self, clinic: str, branch: str) -> tuple[int, int]:
        def mine(items: set[tuple[str, str, str]]) -> int:
            return sum(item[:2] == (clinic, branch) for item in items)

        return mine(self.offered), mine(self.refilled)

    async def _candidates(
        self, client: MyDocClient, ctx: RequestContext, visit_id: str, original: str
    ):
        if ctx.role != "patient" or not {"visits", "booking"}.issubset(ctx.features):
            raise AccessDeniedError
        booking = await client.patient_visit(ctx, visit_id)
        slot = booking.slot
        if (booking.patient_id, slot.clinic_id, slot.branch_id) != (
            ctx.user_id,
            ctx.clinic_id,
            ctx.branch_id,
        ):
            raise AccessDeniedError
        if slot.id != original or not (await client.visit_options(ctx, booking)).can_reschedule:
            raise StateConflictError
        service = PatientService(client, ctx)
        available = await service.slots(
            slot.service_id, slot.doctor_id, client.now.date(), slot.start.date()
        )
        return [
            s.id
            for s in sorted(available, key=lambda s: s.start)
            if s.id != original
            and client.now < s.start < slot.start
            and (s.clinic_id, s.branch_id, s.doctor_id, s.service_id)
            == (slot.clinic_id, slot.branch_id, slot.doctor_id, slot.service_id)
        ]

    def _assign(self, k, candidates):
        entry = self.entries[k]
        now = monotonic()
        if entry.offer and now >= entry.expires:
            entry.skipped.add(entry.offer)
            entry.offer = None
        if entry.offer not in candidates:
            entry.offer = None
        if not entry.offer:
            offered = {
                e.offer for key, e in self.entries.items() if key[1:3] == k[1:3] and e.expires > now
            }
            entry.offer = next(
                (s for s in candidates if s not in offered and s not in entry.skipped), None
            )
            entry.expires = now + 600 if entry.offer else 0
            if entry.offer:
                self.offered.add((k[1], k[2], entry.offer))
        return WaitStatus(
            joined=True, slot_id=entry.offer, seconds_left=max(0, int(entry.expires - now))
        )

    async def status(self, client, ctx, visit_id, choice: WaitChoice | None = None):
        k = (ctx.user_id, ctx.clinic_id, ctx.branch_id, visit_id)
        async with self.lock:
            old = self.entries.get(k)
            if choice and not choice.join:
                if old and old.original != choice.original_slot_id:
                    raise StateConflictError
                self.entries.pop(k, None)
                return WaitStatus(joined=False)
            if not old and not choice:
                return WaitStatus(joined=False)
            original = choice.original_slot_id if choice else old.original
            try:
                candidates = await self._candidates(client, ctx, visit_id, original)
            except (AccessDeniedError, NotFoundError, StateConflictError):
                if old and old.original == original:
                    self.entries.pop(k, None)
                raise
            if not old or old.original != original:
                self.entries[k] = Entry(original)
            return self._assign(k, candidates)

    async def refresh(self, client):
        # Не держим блокировку во время фоновых запросов к МИС.
        for k, entry in list(self.entries.items()):
            user, clinic, branch, visit_id = k
            try:
                ctx = select_context(await client.access(user), "patient", clinic, branch)
                candidates = await self._candidates(client, ctx, visit_id, entry.original)
            except (AccessDeniedError, NotFoundError, StateConflictError):
                candidates = None
            except MyDocError:
                continue
            async with self.lock:
                if self.entries.get(k) is entry:
                    if candidates is None:
                        del self.entries[k]
                    else:
                        self._assign(k, candidates)
