"""Помощник записи к врачу (по образцу Angime `SalesAgent`, C-02 D3).

Цикл: модель → инструмент MyDoc → модель … → текст → guardrails. Нарушение — один
повтор с подсказкой, второе — безопасный исход (администратор или черновик). Шаги,
время и токены ограничены. Состояния в шлюзе нет: историю диалога передаёт вызывающий
код, данные о клиниках и времени — только из MyDoc в этом ходе.

Режимы диалога (ТЗ стр. 15):
- `auto` — ответ уходит пациенту;
- `review` — «С проверкой»: ответ — черновик для администратора (`dry_run=True`);
- «Ручной» — агент не вызывается, это решает вызывающий код по `handoff_reason`.
"""

import asyncio
import json
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

from app.ai.context import ContextData, build_input, detect_language, estimate_tokens
from app.ai.generator import ContextMessage, GeneratedReply, GenerationError
from app.ai.guardrails import check_reply
from app.ai.pricing import cost_usd, price_for
from app.ai.prompts import (
    GUARDRAIL_HINT,
    HANDOFF_REPLY,
    PROMPT_VERSION,
    SAFE_FALLBACK,
    Persona,
    instructions,
)
from app.ai.providers.base import LLMProvider, ProviderError, Usage
from app.ai.tools import TOOLS, ToolRunner
from app.core.config import Settings
from app.core.logging import get_logger
from app.domain.handoff import forced_handoff
from app.integrations.mydoc.client import MyDocClient

log = get_logger(__name__)
MAX_TOOL_OUTPUT_CHARS = 8_000
ALMATY = ZoneInfo("Asia/Almaty")
SAFE_DETAILS = frozenset({"unverified_price", "unverified_time", "format", "wrong_language"})
WEEKDAYS_RU = ("понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье")
SCHEDULE_CHANGED = {
    "ru": "Не удалось подтвердить время и цену. Обновите поиск или уточните в регистратуре.",
    "kk": (
        "Уақыт пен бағаны растау мүмкін болмады. Қайта іздеңіз немесе тіркеу бөліміне хабарласыңыз."
    ),
}


@dataclass(frozen=True, slots=True)
class AgentLimits:
    max_steps: int = 6
    budget_seconds: float = 45.0
    max_output_tokens: int = 1200
    max_input_tokens: int = 16_000

    @classmethod
    def from_settings(cls, settings: Settings) -> "AgentLimits":
        return cls(
            max_steps=settings.ai_max_steps,
            budget_seconds=settings.ai_turn_budget_seconds,
            max_output_tokens=settings.ai_max_output_tokens,
            max_input_tokens=settings.ai_max_input_tokens,
        )


@dataclass(frozen=True, slots=True)
class ChatRequest:
    patient_id: str
    messages: Sequence[ContextMessage]
    mode: str = "auto"  # auto | review
    languages: tuple[str, ...] = ("ru", "kk")
    summary: dict[str, Any] | None = None
    handoff_keywords: tuple[str, ...] = ()
    booking_clinic_id: str | None = None


@dataclass
class _Turn:
    runner: ToolRunner
    instructions: str
    items: list[dict[str, Any]]
    language: str
    review: bool
    customer_text: str
    usage: Usage = field(default_factory=Usage)
    steps: int = 0
    model: str | None = None
    violations: list[dict[str, Any]] = field(default_factory=list)


class BookingAgent:
    def __init__(
        self,
        provider: LLMProvider,
        client: MyDocClient,
        *,
        limits: AgentLimits | None = None,
        pricing: dict[str, dict[str, Decimal]] | None = None,
        timezone: ZoneInfo = ALMATY,
        now: Callable[[], datetime] | None = None,
        clock: Callable[[], float] = time.monotonic,
        persona_name: str | None = None,
    ) -> None:
        self._provider = provider
        self._client = client
        self._limits = limits or AgentLimits()
        self._pricing = pricing or {}
        self._tz = timezone
        self._now = now or (lambda: datetime.now(timezone))
        self._clock = clock
        self._persona = persona_name

    async def generate(self, request: ChatRequest) -> GeneratedReply:
        started = self._clock()
        turn = await self._prepare(request)
        if isinstance(turn, GeneratedReply):
            return turn
        deadline = started + self._limits.budget_seconds
        retried = False
        while turn.steps < self._limits.max_steps:
            remaining = deadline - self._clock()
            if remaining <= 0:
                raise self._failure(turn, GenerationError("agent_time_budget"))
            turn.steps += 1
            try:
                result = await asyncio.wait_for(
                    self._provider.complete(
                        instructions=turn.instructions,
                        input_items=turn.items,
                        tools=TOOLS,
                        max_output_tokens=self._limits.max_output_tokens,
                        cache_key="mydoc-booking",
                    ),
                    timeout=remaining,
                )
            except TimeoutError as exc:
                raise self._failure(turn, GenerationError("agent_time_budget")) from exc
            except ProviderError as exc:
                raise self._failure(turn, exc) from exc
            turn.usage += result.usage
            turn.model = result.model
            await turn.runner.check_access()
            if result.tool_calls:
                turn.items.extend(result.output_items)
                for call in result.tool_calls:
                    output = await turn.runner.run(call)
                    turn.items.append(
                        {
                            "type": "function_call_output",
                            "call_id": call.call_id,
                            "output": _dump(output),
                        }
                    )
                await turn.runner.check_access()
                continue

            text = (result.text or "").strip()
            found = check_reply(
                text,
                turn.runner.facts.build(
                    system_prompt=turn.instructions,
                    customer_text=turn.customer_text,
                    reply_language=turn.language,
                ),
            )
            if not found:
                if not turn.runner.handoff_reason:
                    valid = await turn.runner.refresh_offers(text)
                    await turn.runner.check_access()
                    if not valid:
                        return self._reply(turn, _pick(SCHEDULE_CHANGED, turn.language))
                return self._reply(turn, text)
            turn.violations.extend(
                # Деталь — только коды, время и суммы, без текста пациента.
                {"code": v.code, "step": turn.steps,
                 "detail": v.detail if v.code in SAFE_DETAILS else None}
                for v in found
            )  # fmt: skip
            log.info("ai_guardrail_violation", codes=[v.code for v in found], retry=not retried)
            if not retried:
                retried = True
                turn.items.append({"role": "assistant", "content": text})
                codes = ", ".join(sorted({v.code for v in found}))
                turn.items.append(
                    {"role": "developer", "content": GUARDRAIL_HINT.format(codes=codes)}
                )
                continue
            return self._safe_outcome(turn, "guardrail", text)
        return self._safe_outcome(turn, "agent_step_limit", None)

    async def _prepare(self, request: ChatRequest) -> _Turn | GeneratedReply:
        languages = request.languages or ("ru",)
        last_text = next(
            (m.text for m in reversed(request.messages) if m.sender_type == "patient" and m.text),
            None,
        )
        language = detect_language(last_text, languages)
        now = self._now().astimezone(self._tz)
        runner = ToolRunner(
            self._client,
            request.patient_id,
            now.date(),
            self._tz,
            now=now,
            booking_clinic_id=request.booking_clinic_id,
        )
        turn = _Turn(
            runner,
            instructions(Persona(self._persona, languages)),
            [],
            language,
            request.mode == "review",
            "\n".join(m.text for m in request.messages if m.sender_type == "patient" and m.text),
        )
        forced = forced_handoff(last_text, request.handoff_keywords)
        if forced is not None:
            return self._reply(turn, _pick(HANDOFF_REPLY, language), handoff=forced.reason)

        situation = {
            "today": now.date().isoformat(),
            "local_time": f"{now:%H:%M}, {WEEKDAYS_RU[now.weekday()]}",
            "timezone": str(self._tz),
            "reply_language": language,
            "first_reply": not any(m.sender_type == "ai" for m in request.messages),
        }
        turn.items.extend(
            build_input(
                ContextData(
                    clinics=await runner.clinics_payload(),
                    summary=request.summary,
                    situation=situation,
                    messages=request.messages,
                )
            )
        )
        _trim(turn.items, self._limits.max_input_tokens)
        return turn

    def _reply(
        self,
        turn: _Turn,
        text: str,
        *,
        handoff: str | None = None,
        force_draft: bool = False,
    ) -> GeneratedReply:
        model = turn.model or (self._provider.model if turn.steps else None)
        runner = turn.runner
        return GeneratedReply(
            text=text,
            provider=self._provider.name if turn.steps else None,
            model=model,
            input_tokens=turn.usage.input_tokens,
            output_tokens=turn.usage.output_tokens,
            cached_input_tokens=turn.usage.cached_input_tokens,
            reasoning_tokens=turn.usage.reasoning_tokens,
            cost_usd=cost_usd(turn.usage, price_for(model, self._pricing)) if turn.steps else None,
            prompt_version=PROMPT_VERSION,
            steps=turn.steps,
            tool_calls=tuple(runner.trace),
            violations=tuple(turn.violations),
            dry_run=turn.review,
            offers=tuple(runner.offers),
            unpriced=tuple(runner.unpriced),
            # В режиме «С проверкой» решает администратор: диалог не передаётся.
            handoff_reason=None if turn.review else (handoff or runner.handoff_reason),
            force_draft=force_draft,
        )

    def _safe_outcome(self, turn: _Turn, reason: str, text: str | None) -> GeneratedReply:
        """Нейтральный ответ и администратор; в режиме «С проверкой» — черновик."""
        if turn.review:
            return self._reply(turn, text or _pick(SAFE_FALLBACK, turn.language), force_draft=True)
        return self._reply(turn, _pick(SAFE_FALLBACK, turn.language), handoff=reason)

    def _failure(self, turn: _Turn, exc: GenerationError) -> GenerationError:
        exc.partial = self._reply(turn, "")
        return exc


def _pick(texts: dict[str, str], language: str) -> str:
    return texts.get(language) or texts["ru"]


def _dump(output: dict[str, Any]) -> str:
    text = json.dumps(output, ensure_ascii=False, default=str)
    if len(text) > MAX_TOOL_OUTPUT_CHARS:
        log.warning("ai_tool_output_large", chars=len(text))
    return text


def _trim(items: list[dict[str, Any]], max_tokens: int) -> None:
    """Сверх лимита — убрать самые старые сообщения диалога (блоки данных остаются)."""
    while estimate_tokens(items) > max_tokens:
        first = next((i for i, item in enumerate(items) if item.get("role") != "developer"), None)
        if first is None or sum(1 for item in items if item.get("role") != "developer") <= 1:
            return
        items.pop(first)
        while first < len(items) and items[first].get("role") == "assistant":
            items.pop(first)
