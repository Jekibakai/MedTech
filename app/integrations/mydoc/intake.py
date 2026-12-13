"""Анкета пациента к визиту (6.4) в контракте клиента МИС.

API MyDoc анкет не хранит (Q-13): демо-МИС держит их в памяти, живой клиент — в памяти
шлюза, как протокол врача. Права проверяются на каждом вызове.
"""

from typing import Protocol

from app.domain.intake import Intake, IntakeAttachment, IntakeInput, IntakeSummary
from app.integrations.mydoc.models import RequestContext


class IntakeClient(Protocol):
    async def intake(self, ctx: RequestContext, visit_id: str) -> Intake:
        """Пациенту — его последняя отправка; врачу — только отправленная анкета."""
        ...

    async def intake_files(
        self, ctx: RequestContext, visit_id: str, document_ids: list[str]
    ) -> list[IntakeAttachment]:
        """Файлы пациента для анкеты: только его загрузки клиники визита, иначе 422."""
        ...

    async def intake_operation(
        self, ctx: RequestContext, visit_id: str, data: IntakeInput, key: str, digest: str
    ) -> Intake | None:
        """Статус отправки по ключу: прежний ответ, если она уже сохранена, иначе None.

        Тот же ключ с другим телом — 422; закрытый визит или устаревшая версия — 409.
        """
        ...

    async def save_intake(
        self,
        ctx: RequestContext,
        visit_id: str,
        data: IntakeInput,
        key: str,
        digest: str,
        summary: IntakeSummary,
    ) -> Intake:
        """Новая версия после повторной проверки прав, состояния визита, версии и файлов."""
        ...
