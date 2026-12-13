"""Лист ожидания на более раннее время (6.3, ТЗ стр. 4 и 16).

Правила без ввода-вывода. В очереди нет медданных: только ID визита, слота, услуги и врача.
- Освободившееся время предлагается первому подходящему в очереди, а не тому, кто его нашёл.
- Одно время одновременно предлагается только одному человеку.
- Отказ, истёкший срок или занятое время — предложение уходит следующему, а прежняя запись
  пациента остаётся: перенос делает МИС только после согласия.
"""

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Literal

from pydantic import BaseModel, StrictBool

from app.domain.follow_up import Identifier, Input

EntryStatus = Literal["waiting", "offered", "accepted", "cancelled", "closed"]
OfferStatus = Literal["active", "accepted", "declined", "expired", "taken"]
ACTIVE: tuple[EntryStatus, ...] = ("waiting", "offered")


class JoinWaitlist(Input):
    visit_id: Identifier
    any_doctor: StrictBool = False


@dataclass(frozen=True, slots=True)
class Candidate:
    """Свободное время из МИС, найденное для очереди."""

    slot_id: str
    clinic_id: str
    branch_id: str
    service_id: str
    doctor_id: str
    start: datetime


@dataclass(slots=True)
class Offer:
    id: str
    slot_id: str
    doctor_id: str
    start: datetime
    expires_at: datetime
    status: OfferStatus = "active"


@dataclass(slots=True)
class Entry:
    id: str
    seq: int
    patient_id: str
    clinic_id: str
    branch_id: str
    visit_id: str
    service_id: str
    doctor_id: str
    any_doctor: bool
    current_start: datetime
    created_at: datetime
    status: EntryStatus = "waiting"
    offer: Offer | None = None
    # Время, от которого пациент отказался или которое не успел принять: ему не предлагаем.
    passed: set[str] = field(default_factory=set)


def matches(entry: Entry, slot: Candidate) -> bool:
    return (
        slot.clinic_id == entry.clinic_id
        and slot.branch_id == entry.branch_id
        and slot.service_id == entry.service_id
        and (entry.any_doctor or slot.doctor_id == entry.doctor_id)
        and slot.start < entry.current_start
        and slot.slot_id not in entry.passed
    )


def offered_slots(entries: Iterable[Entry]) -> set[str]:
    return {
        e.offer.slot_id
        for e in entries
        if e.status == "offered" and e.offer and e.offer.status == "active"
    }


def pick(entries: Iterable[Entry], slot: Candidate) -> Entry | None:
    """Первый по очереди ожидающий, кому подходит это время; None — время уже предложено."""
    queue = list(entries)
    if slot.slot_id in offered_slots(queue):
        return None
    waiting = (e for e in queue if e.status == "waiting" and matches(e, slot))
    return min(waiting, key=lambda e: e.seq, default=None)


def make_offer(
    entry: Entry, slot: Candidate, offer_id: str, now: datetime, ttl: timedelta
) -> Offer:
    if entry.status != "waiting" or not matches(entry, slot):
        raise ValueError("entry cannot take this slot")
    entry.offer = Offer(offer_id, slot.slot_id, slot.doctor_id, slot.start, now + ttl)
    entry.status = "offered"
    return entry.offer


def release(entry: Entry, outcome: Literal["declined", "expired", "taken"]) -> None:
    """Предложение закрыто без переноса: пациент снова ждёт, это время ему больше не нужно."""
    if entry.offer is None or entry.offer.status != "active":
        raise ValueError("no active offer")
    entry.offer.status = outcome
    entry.passed.add(entry.offer.slot_id)
    if entry.status == "offered":
        entry.status = "waiting"


def expire(entries: Iterable[Entry], now: datetime) -> list[Entry]:
    expired = []
    for entry in entries:
        offer = entry.offer
        if entry.status == "offered" and offer and offer.status == "active":
            if now >= offer.expires_at:
                release(entry, "expired")
                expired.append(entry)
    return expired


def accept(entry: Entry, now: datetime) -> Offer:
    offer = entry.offer
    if entry.status != "offered" or offer is None or offer.status != "active":
        raise ValueError("no active offer")
    if now >= offer.expires_at:
        raise ValueError("offer expired")
    offer.status = "accepted"
    entry.status = "accepted"
    return offer


def close(entry: Entry, status: Literal["cancelled", "closed"]) -> None:
    """Пациент вышел из очереди или визит изменился без неё: предложение освобождается."""
    if entry.offer and entry.offer.status == "active":
        entry.offer.status = "declined"
    entry.status = status


class WaitlistOffer(BaseModel):
    id: str
    slot_id: str
    start: datetime
    doctor_id: str
    doctor: str
    expires_at: datetime
    status: OfferStatus


class WaitlistEntry(BaseModel):
    id: str
    visit_id: str
    clinic_id: str
    branch_id: str
    service_id: str
    doctor_id: str
    any_doctor: bool
    current_start: datetime
    created_at: datetime
    status: EntryStatus
    offer: WaitlistOffer | None = None
