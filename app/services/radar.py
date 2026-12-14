"""Радар одного экземпляра шлюза. Состояние отправок без телефонов и содержимого журнала."""

import asyncio
import hmac
import logging
from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta
from uuid import uuid4

from app.domain import waitlist
from app.domain.no_show import Analysis, History, Settings, score
from app.integrations import green_radar
from app.integrations.mydoc import radar as source
from app.integrations.mydoc.client import AccessDeniedError, MyDocError, SlotTakenError
from app.integrations.mydoc.fake.store import ALMATY
from app.integrations.mydoc.live import LiveMyDocClient
from app.integrations.notifications import Delivery
from app.services import angime
from app.services.auth import select_context
from app.services.patient import PatientService

log = logging.getLogger(__name__)
DAY = timedelta(days=1)
ACTIVE = {"sent", "select"}


@dataclass
class Attempt:
    branch: str
    day: date
    visit_id: str
    fingerprint: str
    sent: datetime
    language: str
    risk: float
    price: float
    at_risk: bool
    status: str = "queued"
    number_hash: str = ""
    outgoing_id: str = ""
    repeated: bool = False
    choices: tuple[str, ...] = ()
    freed: str | None = None

    @property
    def live(self):
        return self.branch.startswith("md-")


class Radar:
    def __init__(self, workspace, config):
        self.ws = workspace
        self.config = config
        self.channel = Delivery(config)
        self.settings: dict[str, Settings] = {}
        self.attempts: dict[tuple[str, str], Attempt] = {}
        self.seen: dict[str, datetime] = {}
        self.lock = asyncio.Lock()
        self.history: dict[str, tuple[date, Analysis]] = {}
        self.pending = set()
        self.scheduled = {}
        self.queue = asyncio.Queue()
        if workspace.demo:
            workspace.client.on_booking = self.refresh
        if isinstance(workspace.live, LiveMyDocClient):
            workspace.live.on_booking = self.refresh

    def digest(self, value):
        return hmac.digest(self.ws.secret, str(value).encode(), "sha256").hex()

    def fingerprint(self, b):
        return self.digest((b.id, b.patient_id, b.slot.start, b.slot.doctor_id, b.slot.service_id))

    def now(self, branch):
        return self.ws.clock if branch == "arai-center" else datetime.now(ALMATY)

    def enabled(self, branch):
        return branch in self.config.radar_branches

    def options(self, branch):
        return self.settings.get(branch, Settings())

    def mode(self, branch):
        if branch == "arai-center":
            return "demo"
        if self.channel.green and self.config.green_webhook_secret:
            return "whatsapp"
        return "disabled"

    def refresh(self, branch):
        authorized = (branch == "arai-center" and self.ws.demo) or any(
            branch == f"md-{b}" for account in self.config.radar_accounts for b in account.branches
        )
        if authorized and self.enabled(branch) and branch not in self.pending:
            self.pending.add(branch)
            self.queue.put_nowait(branch)

    async def history_for(self, branch, client):
        now = self.now(branch)
        cached = self.history.get(branch)
        if cached and cached[0] == now.date():
            return cached[1]
        result = await source.analysis(client, branch, now, now - 60 * DAY, self.options(branch))
        if branch != "arai-center":
            self.history[branch] = now.date(), result
        return result

    def score(self, row, history, language):
        b = row.booking
        branch = b.slot.branch_id
        item = self.attempts.get((branch, b.id))
        matched = item and self.fingerprint(b) == item.fingerprint
        status = item.status if matched else "pending"
        if row.visit.confirmed:
            status = "confirmed"
        person = history.patients.get(b.patient_id, History())
        visit = replace(row.visit, confirmed=status == "confirmed")
        result = score(visit, person, history.branch.base_rate, self.options(branch), language)
        now = self.now(branch)
        allowed = (
            status != "confirmed"
            and row.contactable
            and self.mode(branch) != "disabled"
            and visit.start > now
            and (not item or (item.status != "queued" and now - item.sent >= timedelta(hours=12)))
        )
        return status, result, allowed

    def slots(self, item):
        if item.status != "select":
            return []
        if item.live:
            return [
                datetime.strptime(key.rsplit("-", 1)[1], "%Y%m%d%H%M").strftime("%d.%m %H:%M")
                for key in item.choices
            ]
        times = {s.id: s.start for s in self.ws.client.slots}
        return [times[key].strftime("%d.%m %H:%M") for key in item.choices]

    async def board(self, ctx, day, language):
        branch = ctx.branch
        records = []
        self.check_due()
        history = await self.history_for(branch, ctx.client)
        loss = 0
        for row in await source.rows(ctx.client, branch, day):
            status, risk, allowed = self.score(row, history, language)
            b = row.booking
            slots = self.slots(self.attempts[branch, b.id]) if status == "select" else []
            loss += risk.expected_loss
            records.append(
                dict(
                    id=b.id,
                    time=b.slot.start.strftime("%H:%M"),
                    doctor=row.doctor,
                    service=row.service,
                    patient=row.patient,
                    risk=round(risk.probability * 100, 1),
                    color=risk.color,
                    reasons=risk.reasons,
                    status=status,
                    can_send=allowed,
                    price=round(row.visit.price),
                    expected_loss=round(risk.expected_loss),
                    slots=slots,
                )
            )
        records.sort(key=lambda row: -row["expected_loss"])
        return dict(
            day=day,
            visits=records,
            history=dict(red=history.red, green=history.green),
            expected_loss=round(loss),
            at_risk=sum(v["price"] for v in records if v["color"] != "green"),
            delivery=self.mode(branch),
            loading=False,
        )

    async def confirm(self, ctx, day, language, visit_ids):
        rows = {r.booking.id: r for r in await source.rows(ctx.client, ctx.branch, day)}
        if not set(visit_ids).issubset(rows):
            raise AccessDeniedError
        history = await self.history_for(ctx.branch, ctx.client)
        queued = 0
        for vid in dict.fromkeys(visit_ids):
            row = rows[vid]
            _, risk, allowed = self.score(row, history, language)
            if not allowed:
                continue
            item = Attempt(
                ctx.branch,
                day,
                vid,
                self.fingerprint(row.booking),
                self.now(ctx.branch),
                language,
                risk.probability,
                row.visit.price,
                risk.color != "green",
            )
            self.attempts[ctx.branch, vid] = item
            queued += 1
            if ctx.live:
                self.queue.put_nowait(item)
            else:
                item.status = "sent"
        return dict(queued=queued, skipped=len(visit_ids) - queued)

    async def verify(self, item):
        if not self.enabled(item.branch) or self.mode(item.branch) == "disabled":
            raise AccessDeniedError
        client = self.ws.mis(item.live)
        b = await source.current(client, item.branch, item.day, item.visit_id)
        if self.fingerprint(b) != item.fingerprint or b.slot.start <= self.now(item.branch):
            raise AccessDeniedError
        ctx = select_context(
            await client.access(b.patient_id), "patient", b.slot.clinic_id, item.branch
        )
        if not {"booking", "visits"}.issubset(ctx.features):
            raise AccessDeniedError
        phone = ""
        if item.live:
            phone = (await client.patient_profile(ctx)).phone
            if not phone or (item.number_hash and self.digest(phone) != item.number_hash):
                raise AccessDeniedError
        return PatientService(client, ctx), b, phone

    async def send(self, item):
        _, b, phone = await self.verify(item)
        item.number_hash = self.digest(phone)
        item.sent = self.now(item.branch)
        item.outgoing_id = await green_radar.request_confirmation(
            self.channel, phone, b.slot.start, self.ws.live.live_clinic_name, item.language
        )
        item.status = "sent"

    def handoff(self, item):
        if not self.enabled(item.branch):
            return
        item.status = "call"
        box = angime.inbox_of(self.ws.gateway.state)
        clinic = "md" if item.live else "arai"
        text = "Қоңырау шалу" if item.language == "kk" else "Позвонить"
        # Служебная карточка не должна попадать в личную переписку пациента.
        dialog = box.patient_message(
            clinic,
            item.branch,
            f"radar:{item.visit_id}",
            f"{text} · {item.visit_id}",
            item.language,
            f"{text} · {item.day:%d.%m}",
            self.now(item.branch),
        )
        box.hand_off(dialog, "radar_call")
        dialog.draft = None
        dialog.draft_source = None

    def check_due(self):
        for key, item in list(self.attempts.items()):
            now = self.now(item.branch)
            if item.day < now.date() - 90 * DAY:
                self.attempts.pop(key)
            elif item.status in ACTIVE and now >= datetime.combine(
                item.day - DAY, time(18), ALMATY
            ):
                self.handoff(item)

    async def receive(self, answer):
        now = datetime.now(ALMATY)
        if answer.id in self.seen:
            return
        matches = [
            item
            for item in self.attempts.values()
            if item.live
            and item.status in ACTIVE
            and item.number_hash == self.digest(answer.phone)
            and (not answer.reply_to or item.outgoing_id == answer.reply_to)
        ]
        if not matches:
            return
        self.seen[answer.id] = now
        if len(matches) != 1:
            # Цифра без цитаты при двух активных визитах не даёт права выбрать один из них.
            for item in matches:
                self.handoff(item)
            return
        item = matches[0]
        if answer.timestamp is not None and not (
            int(item.sent.timestamp()) <= answer.timestamp <= now.timestamp() + 60
        ):
            return
        # Старые кнопки «Отменить»/«Приду» не означают номер окна.
        if item.status == "select" and not answer.numeric:
            self.handoff(item)
            return
        try:
            await self.reply(item, answer.choice)
        except MyDocError:
            self.handoff(item)

    async def reply(self, item, answer):
        service, b, phone = await self.verify(item)
        slot = b.slot
        selecting = item.status == "select"
        if answer not in {"1", "2", "3"} or (selecting and int(answer) > len(item.choices)):
            if item.repeated:
                self.handoff(item)
            else:
                item.repeated = True
                if item.live:
                    if selecting:
                        await self.send_slots(item, phone)
                    else:
                        await self.send(item)
            return
        if not selecting and answer == "1":
            item.status = "confirmed"
            return
        if not selecting and answer == "2":
            if not (await service.client.visit_options(service.ctx, b)).can_reschedule:
                raise AccessDeniedError
            candidates = await service.slots(
                slot.service_id, slot.doctor_id, self.now(item.branch).date(), item.day + 14 * DAY
            )
            item.choices = tuple(
                s.id
                for s in sorted(candidates, key=lambda s: s.start)
                if s.start > self.now(item.branch)
                and s.start != slot.start
                and s.branch_id == item.branch
                and s.doctor_id == slot.doctor_id
                and s.service_id == slot.service_id
            )[:3]
            if not item.choices:
                self.handoff(item)
                return
            item.status = "select"
            if item.live:
                await self.send_slots(item, phone)
            return
        target = item.choices[int(answer) - 1] if selecting else None
        if target:
            fresh = await service.client.get_slot(target)
            if (
                not fresh
                or fresh.branch_id != item.branch
                or fresh.service_id != slot.service_id
                or fresh.doctor_id != slot.doctor_id
                or fresh.id != target
            ):
                raise SlotTakenError
        key = self.digest(("radar", item.fingerprint, target))
        await service.change_visit(b.id, key, target)
        item.status = "moved" if target else "cancelled"
        item.freed = slot.id
        if item.live:
            item.freed = (
                f"md-slot-{item.branch[3:]}-{slot.doctor_id[5:]}-"
                f"{slot.service_id[5:]}-{slot.start:%Y%m%d%H%M}"
            )
        self.history.pop(item.branch, None)
        await self.offer(item, service.client)

    async def send_slots(self, item, phone):
        label = "Уақыт нөмірін таңдаңыз" if item.language == "kk" else "Выберите номер окна"
        lines = [f"{i}. {s}" for i, s in enumerate(self.slots(item), 1)]
        await self.channel.whatsapp(phone, "\n".join([label, *lines]))

    async def offer(self, item, client):
        state = self.ws.gateway.state
        alerts = getattr(state, "alerts", None)
        store = getattr(state, "waitlist", None)
        try:
            if alerts:
                await alerts.waitlist.refresh(client)
            if store and store.entries and (slot := await client.get_slot(item.freed)):
                if alerts and any(e.offer == slot.id for e in alerts.waitlist.entries.values()):
                    return
                candidate = waitlist.Candidate(
                    slot.id,
                    slot.clinic_id,
                    slot.branch_id,
                    slot.service_id,
                    slot.doctor_id,
                    slot.start,
                )
                if target := waitlist.pick(store.entries.values(), candidate):
                    waitlist.make_offer(target, candidate, uuid4().hex, store.clock(), store.ttl)
        except MyDocError:
            # Обе очереди повторно сверят свободные окна при следующем обращении.
            log.warning("radar: waitlist refresh deferred")

    async def report(self, ctx, start, end):
        until = min(datetime.combine(end + DAY, time(), ALMATY), self.now(ctx.branch))
        history = await source.analysis(
            ctx.client,
            ctx.branch,
            until,
            datetime.combine(start, time(), ALMATY),
            self.options(ctx.branch),
        )
        state = self.ws.gateway.state
        alerts = getattr(state, "alerts", None)
        store = getattr(state, "waitlist", None)
        accepted = (
            {
                e.offer.slot_id
                for e in store.entries.values()
                if e.offer
                and e.status == "accepted"
                and e.branch_id == ctx.branch
                and e.clinic_id == ctx.clinic
            }
            if store
            else set()
        )
        if alerts:
            accepted.update(
                slot
                for c, b, slot in alerts.waitlist.refilled
                if c == ctx.clinic and b == ctx.branch
            )
        items = [
            x
            for x in self.attempts.values()
            if x.branch == ctx.branch and start <= x.sent.date() <= end and x.at_risk
        ]
        filled = [x for x in items if x.freed in accepted]
        return dict(
            confirmed=sum(x.status == "confirmed" for x in items),
            moved=sum(x.status == "moved" for x in items),
            cancelled=sum(x.status == "cancelled" for x in items),
            refilled=len(filled),
            forecast=history.forecast,
            actual=history.actual,
            saved=round(
                sum(x.price for x in filled)
                + sum(x.price * x.risk for x in items if x.status in {"confirmed", "moved"})
            ),
        )

    async def warm(self, branch):
        client = self.ws.mis(branch != "arai-center")
        if isinstance(client, LiveMyDocClient) and branch != "arai-center":
            await client._ensure()
            if int(branch[3:]) not in client.live_branches:
                return
        self.history.pop(branch, None)
        history = await self.history_for(branch, client)
        for row in await source.rows(client, branch, self.now(branch).date() + DAY):
            self.score(row, history, "ru")

    async def run(self):
        """Запуск с lifespan. Ошибка нового модуля не должна останавливать шлюз."""
        while True:
            try:
                if not self.lock.locked():
                    self.check_due()
                if self.ws.demo:
                    demo = self.now("arai-center")
                    if demo.hour == 20 and self.scheduled.get("arai-center") != demo.date():
                        self.refresh("arai-center")
                        self.scheduled["arai-center"] = demo.date()
                if isinstance(self.ws.live, LiveMyDocClient):
                    for account in self.config.radar_accounts:
                        for number in account.branches:
                            branch = f"md-{number}"
                            now = self.now(branch)
                            if now.hour == 20 and self.scheduled.get(branch) != now.date():
                                self.refresh(branch)
                                self.scheduled[branch] = now.date()
                self.seen = {k: v for k, v in self.seen.items() if datetime.now(ALMATY) - v < DAY}
                try:
                    job = await asyncio.wait_for(self.queue.get(), 15)
                except TimeoutError:
                    continue
                if isinstance(job, Attempt):
                    try:
                        await self.send(job)
                    except Exception:
                        job.status = "failed"
                        raise
                else:
                    try:
                        await self.warm(job)
                    finally:
                        self.pending.discard(job)
            except Exception:
                log.warning("radar: background operation unavailable")
                await asyncio.sleep(1)
