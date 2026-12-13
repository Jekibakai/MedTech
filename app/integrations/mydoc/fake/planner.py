"""Календарь ресурсов и журнал последовательной записи в демо-МИС."""

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from uuid import uuid4

from app.domain.planner import (
    BranchRules,
    DuplicateCheck,
    DuplicateResult,
    Inventory,
    Match,
    PlanConfirmation,
    PlanOutcome,
    PlanQuery,
    PlanSearch,
    VisitPlan,
    VisitWarning,
    end,
    optimize,
    overlaps,
)
from app.integrations.mydoc.client import (
    AccessDeniedError,
    MyDocValidationError,
    NotFoundError,
    SlotTakenError,
    StateConflictError,
    UnavailableError,
)
from app.integrations.mydoc.models import RequestContext, Slot

from . import patient
from .faults import mis_call

ACTIVE = ("created", "confirmed", "arrived", "in_progress")


@dataclass
class Quote:
    owner: str
    query: PlanQuery
    plan: VisitPlan
    expires: datetime
    key: str | None = None


@dataclass
class Operation:
    quote: Quote
    request: PlanConfirmation
    # Ключи отдельны для каждого шага. Мобильному клиенту они не передаются.
    keys: dict[str, str]
    created: dict[str, str] = field(default_factory=dict)
    waiting_for: str | None = None
    result: PlanOutcome | None = None


def branch_rules() -> dict[str, BranchRules]:
    return {
        "samal-main": BranchRules(
            rooms={"samal-ecg": "ЭКГ", "samal-lab": "Лаборатория"},
            transfers={("Лаборатория", "ЭКГ"): 15},
        ),
        "arai-center": BranchRules(rooms={"arai-lab": "Лаборатория", "arai-therapist": "Терапевт"}),
        "arai-north": BranchRules(),
    }


@dataclass
class PlannerStore:
    rules: dict[str, BranchRules] = field(default_factory=branch_rules)
    codes: dict[str, str] = field(
        default_factory=lambda: {
            "samal-lab": "DEMO-LAB-CONTROL",
            "arai-lab": "DEMO-LAB-CONTROL",
        }
    )
    order_ids: dict[str, str] = field(default_factory=dict)
    quotes: dict[str, Quote] = field(default_factory=dict, repr=False)
    operations: dict[tuple[str, str], Operation] = field(default_factory=dict, repr=False)


def _matches(plan: VisitPlan, current: VisitPlan, created: dict[str, str]) -> bool:
    if len(plan.steps) != len(current.steps):
        return False
    for expected, actual in zip(plan.steps, current.steps, strict=True):
        visit_id = expected.visit_id or created.get(expected.slot_id)
        if expected.model_copy(update={"visit_id": visit_id}) != actual:
            return False
    return True


class FakePlannerMixin:
    def _planner_access(self, ctx: RequestContext) -> BranchRules:
        patient.check_access(self, ctx, "booking")
        patient.check_access(self, ctx, "visits")
        if ctx.branch_id not in self.planner_state.rules:
            raise AccessDeniedError
        return self.planner_state.rules[ctx.branch_id]

    @mis_call
    async def planner_now(self, ctx: RequestContext) -> datetime:
        return self.now.astimezone(self._planner_access(ctx).timezone)

    @mis_call
    async def planner_check(self, ctx: RequestContext, query: DuplicateCheck) -> DuplicateResult:
        patient.check_access(self, ctx, "booking")
        patient.check_access(self, ctx, "visits")
        if query.cross_clinic:
            patient.check_access(self, ctx, "compare_visits")
        slot = await self.patient_slot(ctx, query.slot_id)
        services = {s.id: s for s in self.services}
        selected = services[slot.service_id]
        codes = self.planner_state.codes
        if query.task_id:
            task = next(
                (
                    t
                    for t in await self.care_tasks(ctx)
                    if t.id == query.task_id and t.service_id == slot.service_id and t.is_current
                ),
                None,
            )
            if not task:
                raise AccessDeniedError
        patient.check_access(self, ctx, "visits")
        if query.cross_clinic:
            patient.check_access(self, ctx, "compare_visits")
        grants = self.grants[ctx.user_id]["patient"]
        branches = {
            (c.id, b.id): (c.name, b.name)
            for c in self.clinics
            for b in c.branches
            if "visits" in grants.get(b.id, ())
            and (c.id == ctx.clinic_id or (query.cross_clinic and "compare_visits" in grants[b.id]))
        }
        warnings = []
        timezone = self.planner_state.rules.get(ctx.branch_id, BranchRules()).timezone
        day = slot.start.astimezone(timezone).date()
        for booking in self.bookings:
            s = booking.slot
            if (
                booking.patient_id != ctx.user_id
                or booking.status not in ACTIVE
                or (s.clinic_id, s.branch_id) not in branches
                or end(s) <= self.now
                or (
                    s.start.astimezone(timezone).date() != day
                    and s.doctor_id != slot.doctor_id
                    and not overlaps(slot, s)
                )
            ):
                continue
            other = services.get(s.service_id)
            if other is None:
                continue
            match: Match | None = None
            if query.task_id and self.planner_state.order_ids.get(booking.id) == query.task_id:
                match = "order"
            elif selected.id == other.id or (
                codes.get(selected.id) and codes.get(selected.id) == codes.get(other.id)
            ):
                match = "code"
            elif " ".join(selected.name.casefold().split()) == " ".join(
                other.name.casefold().split()
            ):
                match = "name"
            overlap = overlaps(slot, s)
            if match or overlap:
                clinic, branch = branches[s.clinic_id, s.branch_id]
                warnings.append(
                    VisitWarning(
                        visit_id=booking.id,
                        clinic_id=s.clinic_id,
                        branch_id=s.branch_id,
                        clinic=clinic,
                        branch=branch,
                        start=s.start,
                        service=other.name,
                        doctor=next((d.name for d in self.doctors if d.id == s.doctor_id), ""),
                        price=str(s.price) if s.price is not None else None,
                        can_reschedule=s.branch_id == ctx.branch_id
                        and s.clinic_id == ctx.clinic_id
                        and s.service_id == slot.service_id
                        and patient.visit_options(self, ctx, booking).can_reschedule,
                        match=match,
                        overlap=overlap,
                    )
                )
        return DuplicateResult(
            scope="authorized" if query.cross_clinic else "clinic",
            warnings=sorted(warnings, key=lambda w: w.start),
        )

    def _inventory(self, ctx: RequestContext) -> Inventory:
        rules = self._planner_access(ctx)
        busy = [
            b.slot for b in self.bookings if b.status in ACTIVE and patient.in_branch(ctx, b.slot)
        ]
        busy.extend(s for s in self.slots if s.id in self.taken and patient.in_branch(ctx, s))

        def free(slot: Slot) -> bool:
            return not any(
                (s.doctor_id == slot.doctor_id or rules.room(s) == rules.room(slot))
                and overlaps(s, slot)
                for s in busy
            )

        slots = [s for s in self.slots if patient.in_branch(ctx, s)]
        visits = [
            b for b in patient.visits(self, ctx) if b.status in ACTIVE and end(b.slot) > self.now
        ]
        ids = {s.service_id for s in slots}
        ids.update(b.slot.service_id for b in visits if patient.in_branch(ctx, b.slot))
        return Inventory(
            branch_id=ctx.branch_id,
            rules=rules,
            now=self.now,
            services={
                s.id: s.name for s in self.services if s.clinic_id == ctx.clinic_id and s.id in ids
            },
            doctors={
                d.id: d.name
                for d in self.doctors
                if d.clinic_id == ctx.clinic_id and ctx.branch_id in d.branch_ids
            },
            slots=[s for s in slots if s.id not in self.taken and free(s)],
            visits=visits,
        )

    def _quote(
        self, ctx: RequestContext, q: PlanQuery, *, preserve: set[str] | None = None
    ) -> PlanSearch:
        inv = self._inventory(ctx)
        if preserve is None and not set(q.service_ids) <= inv.services.keys():
            raise MyDocValidationError
        plans = optimize(q, inv)
        if preserve:
            plans = [p for p in plans if preserve.issubset({s.visit_id for s in p.steps})]
        # Истечение предложения не удаляет подтверждённые записи и журнал повторов.
        store = self.planner_state
        store.quotes = {k: v for k, v in store.quotes.items() if v.expires > self.now}
        for plan in plans:
            store.quotes[plan.plan_id] = Quote(
                ctx.user_id, q, plan.model_copy(deep=True), self.now + timedelta(minutes=15)
            )
        return PlanSearch(
            plans=plans,
            timezone=str(inv.rules.timezone),
            morning_start=inv.rules.morning_start,
            morning_end=inv.rules.morning_end,
            reason=None if plans else "no_combination",
        )

    @mis_call
    async def planner_search(self, ctx: RequestContext, query: PlanQuery) -> PlanSearch:
        return self._quote(ctx, query)

    def _operation(
        self, ctx: RequestContext, key: str, request: PlanConfirmation | None
    ) -> Operation | None:
        self._planner_access(ctx)
        op = self.planner_state.operations.get((ctx.user_id, key))
        if not op:
            return None
        if op.quote.plan.clinic_id != ctx.clinic_id or op.quote.plan.branch_id != ctx.branch_id:
            raise AccessDeniedError
        if request is not None and request != op.request:
            raise MyDocValidationError
        return op

    def _start(self, ctx: RequestContext, key: str, request: PlanConfirmation) -> Operation:
        state = self.planner_state
        quote = state.quotes.get(request.plan_id)
        if quote is None:
            raise NotFoundError
        plan = quote.plan
        if (
            quote.owner != ctx.user_id
            or plan.branch_id != ctx.branch_id
            or plan.clinic_id != ctx.clinic_id
        ):
            raise AccessDeniedError
        if quote.key and quote.key != key:
            raise StateConflictError
        actual = sorted(s.visit_id for s in plan.steps if s.visit_id)
        if actual != sorted(request.reuse_visit_ids) or (
            plan.partial_possible and not request.allow_partial
        ):
            raise MyDocValidationError
        keys = {s.slot_id: str(uuid4()) for s in plan.steps if not s.visit_id}
        op = Operation(quote, request, keys)
        quote.key = key
        state.operations[ctx.user_id, key] = op
        return op

    def _outcome(self, ctx: RequestContext, op: Operation, *, changed: bool = False) -> PlanOutcome:
        self._planner_access(ctx)
        if op.result:
            return op.result.model_copy(deep=True)
        plan = op.quote.plan
        visits = []
        missing = []
        active = {b.id for b in patient.visits(self, ctx) if b.status in ACTIVE}
        for step in plan.steps:
            vid = step.visit_id or op.created.get(step.slot_id)
            if vid and vid in active:
                visits.append(vid)
            else:
                missing.append(step.slot_id)
        result = PlanOutcome(
            plan_id=plan.plan_id,
            visit_ids=visits,
            created_visit_ids=list(op.created.values()),
            remaining_slot_ids=missing,
            status="pending",
        )
        if changed:
            result.status = "partial" if op.created else "changed"
            query = op.quote.query
            if op.created:
                day = plan.steps[0].start.date()
                query = query.model_copy(update={"date_from": day, "date_to": day})
            result.alternatives = self._quote(ctx, query, preserve=set(op.created.values())).plans
        elif not missing and op.waiting_for is None:
            result.status = "completed"
        if result.status != "pending":
            op.result = result.model_copy(deep=True)
        return result

    async def _recover(self, ctx: RequestContext, op: Operation) -> None:
        slot_id = op.waiting_for
        if slot_id is None:
            return
        booking = await self.find_booking(patient_id=ctx.user_id, idempotency_key=op.keys[slot_id])
        self._planner_access(ctx)
        if booking:
            if (
                booking.patient_id != ctx.user_id
                or booking.slot.id != slot_id
                or not patient.in_branch(ctx, booking.slot)
            ):
                raise StateConflictError
            op.created[slot_id] = booking.id
        op.waiting_for = None

    @mis_call
    async def planner_status(
        self, ctx: RequestContext, key: str, request: PlanConfirmation | None = None
    ) -> PlanOutcome | None:
        op = self._operation(ctx, key, request)
        if not op:
            return None
        await self._recover(ctx, op)
        return self._outcome(ctx, op)

    @mis_call
    async def planner_apply(
        self, ctx: RequestContext, request: PlanConfirmation, key: str
    ) -> PlanOutcome:
        op = self._operation(ctx, key, request) or self._start(ctx, key, request)
        if op.result:
            return op.result.model_copy(deep=True)
        await self._recover(ctx, op)
        plan = op.quote.plan
        for leg in plan.steps:
            if leg.slot_id in op.created:
                continue
            # Сверяем весь набор до первой и каждой следующей записи.
            inv = self._inventory(ctx)
            reserved = {s.slot_id for s in plan.steps}
            matches = optimize(op.quote.query, inv, only_slots=reserved)
            if (
                self.now >= op.quote.expires
                or not matches
                or not _matches(plan, matches[0], op.created)
            ):
                return self._outcome(ctx, op, changed=True)
            if leg.visit_id:
                continue
            op.waiting_for = leg.slot_id
            try:
                booking = await self.create_booking(
                    patient_id=ctx.user_id,
                    slot_id=leg.slot_id,
                    idempotency_key=op.keys[leg.slot_id],
                )
            except SlotTakenError:
                op.waiting_for = None
                return self._outcome(ctx, op, changed=True)
            except UnavailableError:
                await self._recover(ctx, op)
                if leg.slot_id not in op.created:
                    return self._outcome(ctx, op, changed=bool(op.created))
            else:
                op.created[leg.slot_id] = booking.id
                op.waiting_for = None
        return self._outcome(ctx, op)
