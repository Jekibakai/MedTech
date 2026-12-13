"""Анкета пациента перед визитом и сводка для врача (6.4).

Отправка идемпотентна: повтор ключа возвращает прежний ответ без новой сводки и вызова
модели. Сводку строят правила; пересказ модели — только при флаге шлюза
`ALLOW_EXTERNAL_MEDICAL_AI` и согласии пациента в самой анкете. Отказ модели не мешает
отправке. Тексты анкеты не пишутся в логи.
"""

import asyncio
from collections.abc import Callable
from hashlib import sha256
from weakref import WeakValueDictionary

from app.ai.intake_summary import summarize
from app.ai.providers.base import LLMProvider
from app.domain.intake import Intake, IntakeAnswers, IntakeInput, build_summary
from app.integrations.mydoc.client import MyDocClient
from app.integrations.mydoc.models import RequestContext

# Один воркер шлюза (CLAUDE.md): параллельные запросы с одним ключом ждут первый,
# чтобы ответы пациента не ушли во внешнюю модель дважды.
_LOCKS: WeakValueDictionary[tuple[str, str, str], asyncio.Lock] = WeakValueDictionary()


def digest_of(visit_id: str, data: IntakeInput) -> str:
    return sha256(f"intake\0{visit_id}\0{data.model_dump_json()}".encode()).hexdigest()


class IntakeService:
    def __init__(
        self,
        client: MyDocClient,
        ctx: RequestContext,
        provider: Callable[[], LLMProvider | None] | None = None,
    ) -> None:
        """`provider` — фабрика модели; задаётся, только если шлюз разрешает внешнюю
        обработку медданных. Вызывается лишь при согласии пациента."""
        self.client = client
        self.ctx = ctx
        self.provider = provider

    async def get(self, visit_id: str) -> Intake:
        return await self.client.intake(self.ctx, visit_id)

    async def submit(self, visit_id: str, data: IntakeInput, key: str) -> Intake:
        lock_key = (self.ctx.user_id, self.ctx.role, key)
        lock = _LOCKS.get(lock_key)
        if lock is None:
            lock = _LOCKS[lock_key] = asyncio.Lock()
        async with lock:
            return await self._submit(visit_id, data, key)

    async def _submit(self, visit_id: str, data: IntakeInput, key: str) -> Intake:
        digest = digest_of(visit_id, data)
        # Повтор после обрыва: сначала статус по ключу, модель второй раз не вызываем.
        # Здесь же проверяются визит и версия — до передачи текста во внешнюю модель.
        done = await self.client.intake_operation(self.ctx, visit_id, data, key, digest)
        if done is not None:
            return done
        files = await self.client.intake_files(self.ctx, visit_id, data.attachment_ids)
        answers = IntakeAnswers(**data.model_dump(exclude={"expected_version"}))
        summary = build_summary(answers, [(f.document_id, f.name or "") for f in files])
        model = self.provider() if data.ai_consent and self.provider else None
        if model is not None:
            summary = await summarize(model, answers, summary)
        # `save_intake` проверяет права, визит, версию и файлы ещё раз — это решающая проверка.
        return await self.client.save_intake(self.ctx, visit_id, data, key, digest, summary)
