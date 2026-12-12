"""Запросы для двух кабинетов, повтор команд только после сверки с МИС."""

from dataclasses import dataclass

from app.domain import follow_up as care
from app.integrations.mydoc.client import MyDocClient, NotFoundError, UnavailableError
from app.integrations.mydoc.models import RequestContext


@dataclass
class FollowUpService:
    client: MyDocClient
    ctx: RequestContext

    async def execute(self, key: str, target: str, command: care.Command) -> care.Receipt:
        digest = care.fingerprint(target, command)
        previous = await self.client.care_status(self.ctx, key, digest)
        if previous is not None:
            return previous
        try:
            return await self.client.apply_care(self.ctx, key, target, command)
        except UnavailableError:
            result = await self.client.care_status(self.ctx, key, digest)
            if result is None:
                raise
            return result

    async def status(self, key: str) -> care.Receipt:
        result = await self.client.care_status(self.ctx, key)
        if result is None:
            raise NotFoundError
        return result

    async def plans(self, visit_id: str | None) -> list[care.Plan]:
        groups: dict[str, list[care.Task]] = {}
        for task in await self.client.care_tasks(self.ctx):
            if task.is_current and (visit_id is None or task.visit_id == visit_id):
                groups.setdefault(task.visit_id, []).append(task)
        return [care.Plan(visit_id=k, tasks=v) for k, v in groups.items()]

    async def queue(self, queue: care.Queue | None) -> list[care.Task]:
        tasks = await self.client.care_tasks(self.ctx)
        priority = ["pending_review", "overdue", "due_soon", "active", "completed", "archived"]
        return sorted(
            (t for t in tasks if queue is None or queue == t.queue),
            key=lambda t: (priority.index(t.queue), t.due_date, t.id),
        )
