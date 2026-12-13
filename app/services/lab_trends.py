"""Динамика анализов и «Объяснить изменения» (6.5).

Ничего не хранит: ряды строятся из ответа МИС на каждый запрос, права проверяет МИС
(`patient_lab_values`) в контексте клиники. Объяснение строят правила; перефраз
модели — только при флаге шлюза `ALLOW_EXTERNAL_MEDICAL_AI` и согласии пациента
в запросе, и только если он прошёл проверки `app/ai/lab_explain.py`.
"""

from collections.abc import Callable
from datetime import date

from app.ai.lab_explain import rephrase
from app.ai.providers.base import LLMProvider
from app.domain.lab_trends import (
    NOTICE,
    ExplainRequest,
    LabExplanation,
    LabSeriesList,
    build_series,
    explain_rules,
)
from app.integrations.mydoc.client import MyDocClient, NotFoundError
from app.integrations.mydoc.models import RequestContext


class LabTrendsService:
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

    async def series(self, date_from: date | None, date_to: date | None) -> LabSeriesList:
        data = await self.client.patient_lab_values(self.ctx)
        return build_series(
            data.values,
            self.ctx.clinic_id,
            available=data.available,
            start=date_from,
            end=date_to,
        )

    async def explain(self, request: ExplainRequest) -> LabExplanation:
        result = await self.series(request.date_from, request.date_to)
        # Ряд другой клиники или вне периода — 404, без подсказки, что он существует.
        series = next((s for s in result.series if s.id == request.series_id), None)
        if series is None:
            raise NotFoundError
        sections, source = explain_rules(series, request.language), "rules"
        model = self.provider() if request.ai_consent and self.provider else None
        if model is not None:
            proposed = await rephrase(model, sections, request.language)
            if proposed is not None:
                sections, source = proposed, "ai"
        return LabExplanation(
            series_id=series.id,
            language=request.language,
            source=source,
            sections=sections,
            point_ids=[p.analysis_id for p in series.points],
            notice=NOTICE[request.language],
        )
