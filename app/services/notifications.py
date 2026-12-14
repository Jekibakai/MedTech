"""Подписки одного экземпляра шлюза. В памяти только ключи событий и настройки доставки."""

import asyncio
import re
from dataclasses import dataclass, field
from hashlib import sha256
from time import monotonic
from typing import Literal

from pydantic import BaseModel, Field, SecretStr

from app.core.logging import get_logger
from app.integrations.mydoc.client import AccessDeniedError, MyDocError, MyDocValidationError
from app.integrations.mydoc.models import RequestContext
from app.integrations.notifications import Delivery, DeviceNotRegistered, invalid_device
from app.services.auth import Sessions, select_context
from app.services.wait_offers import WaitingList

Channel = Literal["off", "whatsapp", "push"]


class Preference(BaseModel):
    channel: Channel
    push_token: SecretStr | None = Field(None, repr=False)
    language: Literal["ru", "kk"] = "ru"


class Options(BaseModel):
    channel: Channel
    whatsapp: bool
    push: bool


@dataclass
class Subscription:
    session_id: str
    preference: Preference
    previous: set[str] = field(default_factory=set)
    seen: set[str] = field(default_factory=set)
    birthday: tuple[int, int] | None = None


def event(*parts):
    return sha256(repr(parts).encode()).hexdigest()


def key(ctx):
    return (ctx.user_id, ctx.role, ctx.clinic_id, ctx.branch_id)


@dataclass
class PendingReceipt:
    subscription: Subscription = field(repr=False)
    created: float
    check_at: float = 0


class Alerts:
    def __init__(self, delivery: Delivery, sessions: Sessions):
        self.delivery = delivery
        self.sessions = sessions
        self.subscribers = {}
        self.waitlist = WaitingList()
        self.pending: dict[str, PendingReceipt] = {}

    def options(self, ctx: RequestContext, token: str) -> Options:
        sid = self.sessions.session_id(token)
        sub = self.subscribers.get(key(ctx))
        return Options(
            channel=sub.preference.channel if sub and sub.session_id == sid else "off",
            whatsapp=self.delivery.green and ctx.clinic_id == "md",
            push=self.delivery.config.push_enabled,
        )

    async def subscribe(self, client, ctx, token, pref):
        opts = self.options(ctx, token)
        if pref.channel == "off":
            if opts.channel != "off":
                self.subscribers.pop(key(ctx), None)
            return opts.model_copy(update={"channel": "off"})
        if pref.channel == "push":
            if (
                not opts.push
                or not pref.push_token
                or not re.fullmatch(
                    r"(?:Expo|Exponent)PushToken\[[a-zA-Z0-9_-]{8,200}\]",
                    pref.push_token.get_secret_value(),
                )
            ):
                raise MyDocValidationError
        elif not opts.whatsapp or pref.push_token:
            raise AccessDeniedError
        sid = self.sessions.session_id(token)
        sub = Subscription(sid, pref)
        if ctx.role == "patient":
            profile = await client.patient_profile(ctx)
            if profile.birth_date:
                sub.birthday = profile.birth_date.month, profile.birth_date.day
        sub.previous, sub.seen = await self.events(client, ctx, sub)
        if sub.birthday == (client.now.month, client.now.day):
            sub.seen.discard(event("birthday", client.now.year))
        if not self.sessions.active(sid):
            raise AccessDeniedError
        for k, old in list(self.subscribers.items()):
            if (
                pref.push_token
                and old.preference.push_token == pref.push_token
                and old.session_id != sid
            ):
                del self.subscribers[k]
        self.subscribers[key(ctx)] = sub
        return opts.model_copy(update={"channel": pref.channel})

    async def events(self, client, ctx, sub):
        current = set()
        due = set()
        now = client.now
        if ctx.role == "patient":
            visits = await client.patient_visits(ctx)
            for visit in visits:
                entry = self.waitlist.entries.get(
                    (ctx.user_id, ctx.clinic_id, ctx.branch_id, visit.id)
                )
                if entry and entry.offer and entry.original == visit.slot.id:
                    current.add(event("earlier", visit.id, entry.offer))
            if sub.birthday == (now.month, now.day) and now.hour >= 9:
                due.add(event("birthday", now.year))
            if "documents" in ctx.features:
                for doc in await client.patient_documents(ctx):
                    if doc["branch_id"] == ctx.branch_id:
                        current.add(event("document", doc["id"]))
        else:
            if "schedule" not in ctx.features:
                raise AccessDeniedError
            await client.doctor_schedule(ctx, now.date())
            visits = [b for b in client.bookings if b.slot.doctor_id == ctx.user_id]
        for b in visits:
            if b.slot.branch_id != ctx.branch_id or b.slot.clinic_id != ctx.clinic_id:
                continue
            current.add(event("visit", b.id, b.slot.start, b.status, b.slot.doctor_id))
            if ctx.role == "patient" and b.status in ("created", "confirmed"):
                left = (b.slot.start - now).total_seconds()
                for h in (48, 2):
                    if 0 < left <= 3600 * h:
                        due.add(event("reminder", b.id, b.slot.start, h))
                delay, _ = client.support.delay(b, client.bookings, now)
                if delay and delay >= client.support.delay_threshold:
                    due.add(event("delay", b.id, b.slot.start))
                if 0 < left <= 86400 and client.support.instructions.get(
                    (ctx.branch_id, b.slot.service_id)
                ):
                    due.add(event("prepare", b.id, b.slot.start))
        if "messages" in ctx.features:
            for thread in client.care.cases.values():
                p = thread.participants
                if (
                    p.branch != ctx.branch_id
                    or p.clinic != ctx.clinic_id
                    or getattr(p, ctx.role) != ctx.user_id
                ):
                    continue
                for m in thread.messages:
                    if m.author != ctx.role and not (m.author == "angime" and ctx.role == "doctor"):
                        current.add(event("message", thread.id, m.sequence))
        return current, due

    def _disable_device(self, sub: Subscription) -> None:
        # Просроченная квитанция не должна отключить новую регистрацию устройства.
        for k, current in list(self.subscribers.items()):
            if (
                current.session_id == sub.session_id
                and current.preference.push_token == sub.preference.push_token
                and current.preference.channel == "push"
            ):
                del self.subscribers[k]

    async def _receipts(self) -> None:
        if not self.pending:
            return
        now = monotonic()
        active = {id(sub) for sub in self.subscribers.values()}
        self.pending = {
            ticket: entry
            for ticket, entry in self.pending.items()
            if now - entry.created < 86400 and id(entry.subscription) in active
        }
        ids = [ticket for ticket, entry in self.pending.items() if entry.check_at <= now][:1000]
        if not ids:
            return
        for ticket in ids:
            self.pending[ticket].check_at = now + 900
        try:
            receipts = await self.delivery.receipts(ids)
        except MyDocError:
            return
        for ticket in ids:
            receipt = receipts.get(ticket)
            if not isinstance(receipt, dict) or receipt.get("status") not in ("ok", "error"):
                continue
            sub = self.pending.pop(ticket).subscription
            if receipt["status"] == "error":
                if invalid_device(receipt) and any(s is sub for s in self.subscribers.values()):
                    self._disable_device(sub)
                get_logger(__name__).warning(
                    "push_receipt_failed", invalid_device=invalid_device(receipt)
                )

    async def flush(self, client):
        await self._receipts()
        for k, sub in list(self.subscribers.items()):
            try:
                if not self.sessions.active(sub.session_id):
                    raise AccessDeniedError
                user, role, clinic, branch = k
                ctx = select_context(await client.access(user), role, clinic, branch)
                current, due = await self.events(client, ctx, sub)
                if self.subscribers.get(k) is not sub or not self.sessions.active(sub.session_id):
                    continue
                new = (current - sub.previous) | (due - sub.seen)
                sub.previous = current
                sub.seen.update(due)
                if not new:
                    continue
                kk = sub.preference.language == "kk"
                text = "MyDoc жүйесінде жаңарту бар" if kk else "В MyDoc есть обновление"
                if event("birthday", client.now.year) in new:
                    text = "Туған күніңізбен!" if kk else "С днём рождения!"
                if sub.preference.channel == "push":
                    ticket = await self.delivery.push(
                        sub.preference.push_token.get_secret_value(), text
                    )
                    now = monotonic()
                    self.pending[ticket] = PendingReceipt(sub, now, now + 900)
                else:
                    phone = next(
                        (p for p, (uid, _) in client.accounts.items() if uid == user), None
                    )
                    if phone and clinic == "md":
                        await self.delivery.whatsapp(phone, text)
            except DeviceNotRegistered:
                if self.subscribers.get(k) is sub:
                    self._disable_device(sub)
            except AccessDeniedError:
                if self.subscribers.get(k) is sub:
                    del self.subscribers[k]
            except MyDocError:
                # Не повторяем отправку с неопределённым исходом через другой канал.
                continue

    async def run(self, client):
        while True:
            await asyncio.sleep(30)
            for action in (self.waitlist.refresh, self.flush):
                try:
                    await action(client)
                except Exception as exc:
                    get_logger(__name__).warning("background_poll_failed", kind=type(exc).__name__)
