"""Лист ожидания (6.3): очередь на шлюзе, время и перенос — только из МИС.

В MyDoc нет листа ожидания и события «освободилось место» (Q-26), поэтому очередь — служебные
данные шлюза в памяти процесса (Q-13): ID визита, слота, услуги и врача, без медданных.
Освободившееся время находим при каждом обращении к очереди: ищем окна раньше текущей записи
и отдаём каждое первому подходящему в очереди. Так одинаково работают демо-МИС и живой MyDoc.
Перенос делает МИС по ключу пациента; прежняя запись действует, пока МИС его не подтвердит.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from itertools import count
from uuid import uuid4
from zoneinfo import ZoneInfo

from app.domain import waitlist as w
from app.integrations.mydoc.client import (
    MyDocClient,
    MyDocValidationError,
    NotFoundError,
    SlotTakenError,
    StateConflictError,
)
from app.integrations.mydoc.models import RequestContext
from app.services.patient import PatientService, Visit

ALMATY = ZoneInfo("Asia/Almaty")
# Сколько ближайших окон смотреть на одну запись очереди за одно обращение.
MAX_CANDIDATES = 10
# Не больше активных записей в очереди на пациента и клинику: каждая — запросы к МИС.
MAX_ACTIVE_ENTRIES = 5


def _now() -> datetime:
    return datetime.now(ALMATY)


@dataclass
class WaitlistStore:
    ttl: timedelta = timedelta(minutes=30)
    clock: Callable[[], datetime] = _now
    entries: dict[str, w.Entry] = field(default_factory=dict)
    joins: dict[tuple[str, str], tuple[tuple[str, bool], str]] = field(default_factory=dict)
    accepts: dict[tuple[str, str], str] = field(default_factory=dict)
    seq: count = field(default_factory=lambda: count(1))


@dataclass
class WaitlistService:
    client: MyDocClient
    ctx: RequestContext
    store: WaitlistStore

    @property
    def patient(self) -> PatientService:
        return PatientService(self.client, self.ctx)

    def _own(self, entry: w.Entry) -> bool:
        return (
            entry.patient_id == self.ctx.user_id
            and entry.clinic_id == self.ctx.clinic_id
            and entry.branch_id == self.ctx.branch_id
        )

    def _mine(self) -> list[w.Entry]:
        return [e for e in self.store.entries.values() if self._own(e)]

    def _by_offer(self, offer_id: str) -> w.Entry:
        for entry in self._mine():
            if entry.offer and entry.offer.id == offer_id:
                return entry
        raise NotFoundError

    async def join(self, cmd: w.JoinWaitlist, key: str) -> w.WaitlistEntry:
        fingerprint = (cmd.visit_id, cmd.any_doctor)
        known = self.store.joins.get((self.ctx.user_id, key))
        if known:
            if known[0] != fingerprint:
                raise MyDocValidationError
            return await self.list_one(known[1])
        booking = await self.client.patient_visit(self.ctx, cmd.visit_id)
        options = await self.client.visit_options(self.ctx, booking)
        if booking.slot.branch_id != self.ctx.branch_id:
            raise NotFoundError
        if booking.status == "cancelled" or not options.upcoming or not options.can_reschedule:
            raise StateConflictError
        current = next(
            (e for e in self._mine() if e.visit_id == booking.id and e.status in w.ACTIVE), None
        )
        if current is None:
            if sum(e.status in w.ACTIVE for e in self._mine()) >= MAX_ACTIVE_ENTRIES:
                raise StateConflictError
            current = w.Entry(
                id=uuid4().hex,
                seq=next(self.store.seq),
                patient_id=self.ctx.user_id,
                clinic_id=self.ctx.clinic_id,
                branch_id=self.ctx.branch_id,
                visit_id=booking.id,
                service_id=booking.slot.service_id,
                doctor_id=booking.slot.doctor_id,
                any_doctor=cmd.any_doctor,
                current_start=booking.slot.start,
                created_at=self.store.clock(),
            )
            self.store.entries[current.id] = current
        self.store.joins[self.ctx.user_id, key] = (fingerprint, current.id)
        return await self.list_one(current.id)

    async def list_one(self, entry_id: str) -> w.WaitlistEntry:
        for item in await self.entries():
            if item.id == entry_id:
                return item
        raise NotFoundError

    async def entries(self) -> list[w.WaitlistEntry]:
        await self.refresh()
        mine = sorted(self._mine(), key=lambda e: e.seq)
        return [await self._view(e) for e in mine if e.status != "cancelled"]

    async def refresh(self) -> None:
        now = self.store.clock()
        w.expire(self.store.entries.values(), now)
        for entry in self._mine():
            if entry.status in w.ACTIVE:
                await self._sync_visit(entry)
            if entry.status == "offered" and entry.offer:
                if await self.client.get_slot(entry.offer.slot_id) is None:
                    w.release(entry, "taken")
        for entry in self._mine():
            if entry.status == "waiting":
                for slot in await self._candidates(entry, now):
                    target = w.pick(self.store.entries.values(), slot)
                    if target is not None:
                        w.make_offer(target, slot, uuid4().hex, now, self.store.ttl)
                    if entry.status != "waiting":
                        break

    async def _sync_visit(self, entry: w.Entry) -> None:
        """Визит отменён, перенесён без очереди или уже прошёл — запись в очереди закрыта."""
        try:
            booking = await self.client.patient_visit(self.ctx, entry.visit_id)
        except NotFoundError:
            w.close(entry, "closed")
            return
        options = await self.client.visit_options(self.ctx, booking)
        if (
            booking.status == "cancelled"
            or booking.slot.start != entry.current_start
            or not options.upcoming
            or not options.can_reschedule
        ):
            w.close(entry, "closed")

    async def _candidates(self, entry: w.Entry, now: datetime) -> list[w.Candidate]:
        start = now.astimezone(ALMATY).date()
        end = entry.current_start.astimezone(ALMATY).date()
        if entry.any_doctor:
            doctors = [d.id for d in await self.client.patient_doctors(self.ctx, entry.service_id)]
        else:
            doctors = [entry.doctor_id]
        found = []
        for doctor_id in doctors:
            for slot in await self.patient.slots(entry.service_id, doctor_id, start, end):
                candidate = w.Candidate(
                    slot.id, slot.clinic_id, slot.branch_id, slot.service_id, slot.doctor_id,
                    slot.start,
                )  # fmt: skip
                if slot.start > now and w.matches(entry, candidate):
                    found.append(candidate)
        return sorted(found, key=lambda c: c.start)[:MAX_CANDIDATES]

    async def _view(self, entry: w.Entry) -> w.WaitlistEntry:
        offer = None
        if entry.offer and entry.status in ("offered", "accepted"):
            try:
                doctor_name = (await self.client.get_doctor(entry.offer.doctor_id)).name
            except NotFoundError:
                doctor_name = ""
            offer = w.WaitlistOffer(
                id=entry.offer.id,
                slot_id=entry.offer.slot_id,
                start=entry.offer.start,
                doctor_id=entry.offer.doctor_id,
                doctor=doctor_name,
                expires_at=entry.offer.expires_at,
                status=entry.offer.status,
            )
        return w.WaitlistEntry(
            id=entry.id,
            visit_id=entry.visit_id,
            clinic_id=entry.clinic_id,
            branch_id=entry.branch_id,
            service_id=entry.service_id,
            doctor_id=entry.doctor_id,
            any_doctor=entry.any_doctor,
            current_start=entry.current_start,
            created_at=entry.created_at,
            status=entry.status,
            offer=offer,
        )

    async def leave(self, entry_id: str) -> None:
        entry = self.store.entries.get(entry_id)
        if entry is None or not self._own(entry):
            raise NotFoundError
        if entry.status in w.ACTIVE:
            w.close(entry, "cancelled")

    async def decline(self, offer_id: str) -> w.WaitlistEntry:
        entry = self._by_offer(offer_id)
        if entry.offer is not None and entry.offer.status == "declined":
            return await self.list_one(entry.id)  # повтор после потерянного ответа
        if entry.status != "offered" or entry.offer is None or entry.offer.status != "active":
            raise StateConflictError
        w.release(entry, "declined")
        return await self.list_one(entry.id)

    async def accept(self, offer_id: str, key: str) -> Visit:
        """Согласие на перенос. Ключ остаётся при обрыве: повтор сначала спросит статус в МИС."""
        entry = self._by_offer(offer_id)
        offer = entry.offer
        if offer is None:
            raise NotFoundError
        known = self.store.accepts.get((self.ctx.user_id, key))
        if known is not None and known != offer_id:
            raise MyDocValidationError
        now = self.store.clock()
        if known == offer_id:
            # Повтор после обрыва: сначала статус в МИС по тому же ключу, даже если срок истёк.
            visit = await self.patient.change_visit(entry.visit_id, key, offer.slot_id)
            # МИС подтвердила перенос по ключу — фиксируем, даже если срок ответа уже вышел.
            offer.status = "accepted"
            entry.status = "accepted"
            return visit
        w.expire([entry], now)
        if entry.status == "offered" and offer.status == "active":
            # Визит могли отменить или перенести в обход очереди — тогда предложение не действует.
            await self._sync_visit(entry)
        if (
            entry.status != "offered"
            or offer.status != "active"
            or offer.start >= entry.current_start
        ):
            raise StateConflictError
        self.store.accepts[self.ctx.user_id, key] = offer_id
        try:
            visit = await self.patient.change_visit(entry.visit_id, key, offer.slot_id)
        except SlotTakenError:
            del self.store.accepts[self.ctx.user_id, key]
            w.release(entry, "taken")
            raise
        w.accept(entry, now)
        return visit
