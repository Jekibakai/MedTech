"""Требования к адаптеру МИС для планирования и проверки возможных повторов."""

from datetime import datetime
from typing import Protocol

from app.domain.planner import (
    DuplicateCheck,
    DuplicateResult,
    PlanConfirmation,
    PlanOutcome,
    PlanQuery,
    PlanSearch,
)
from app.integrations.mydoc.models import RequestContext


class PlannerClient(Protocol):
    async def planner_now(self, ctx: RequestContext) -> datetime: ...

    async def planner_check(
        self, ctx: RequestContext, query: DuplicateCheck
    ) -> DuplicateResult: ...

    async def planner_search(self, ctx: RequestContext, query: PlanQuery) -> PlanSearch: ...

    async def planner_apply(
        self, ctx: RequestContext, request: PlanConfirmation, key: str
    ) -> PlanOutcome: ...

    async def planner_status(
        self, ctx: RequestContext, key: str, request: PlanConfirmation | None = None
    ) -> PlanOutcome | None: ...
