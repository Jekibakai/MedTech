"""Восстановление по ключу до повторной отправки. Операции и предложения хранит МИС."""

from dataclasses import dataclass

from app.domain.planner import PlanConfirmation, PlanOutcome
from app.integrations.mydoc.client import NotFoundError, UnavailableError
from app.integrations.mydoc.models import RequestContext
from app.integrations.mydoc.planner import PlannerClient


@dataclass
class PlannerService:
    client: PlannerClient
    ctx: RequestContext

    async def status(self, key: str) -> PlanOutcome:
        result = await self.client.planner_status(self.ctx, key)
        if result is None:
            raise NotFoundError
        return result

    async def confirm(self, request: PlanConfirmation, key: str) -> PlanOutcome:
        previous = await self.client.planner_status(self.ctx, key, request)
        if previous and previous.status != "pending":
            return previous
        try:
            return await self.client.planner_apply(self.ctx, request, key)
        except UnavailableError:
            known = await self.client.planner_status(self.ctx, key, request)
            if known is None:
                raise
            return known
