"""Контракт провайдера LLM (systemPatterns §5.4, C-02 D1).

Провайдер только переводит запрос в API модели и обратно. Цикл агента, лимиты,
guardrails и учёт стоимости — в `app/ai/agent.py`, поэтому замена провайдера не
меняет поведение агента. Элементы ввода — в формате Responses API: сообщения
`{"role", "content"}`, вызовы `{"type": "function_call", ...}` и их результаты
`{"type": "function_call_output", "call_id", "output"}`.
"""

from dataclasses import dataclass, field
from typing import Any, Protocol

from app.ai.generator import GenerationError


class ProviderError(GenerationError):
    """Ответ модели не получен. `retryable` — повтор хода имеет смысл (сеть, лимиты)."""

    def __init__(self, message: str, *, retryable: bool) -> None:
        super().__init__(message)
        self.retryable = retryable
        self.partial = None


@dataclass(frozen=True, slots=True)
class ToolSpec:
    name: str
    description: str
    parameters: dict[str, Any]


@dataclass(frozen=True, slots=True)
class ToolCall:
    call_id: str
    name: str
    arguments: str  # JSON


@dataclass(frozen=True, slots=True)
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    cached_input_tokens: int = 0
    reasoning_tokens: int = 0

    def __add__(self, other: "Usage") -> "Usage":
        return Usage(
            self.input_tokens + other.input_tokens,
            self.output_tokens + other.output_tokens,
            self.cached_input_tokens + other.cached_input_tokens,
            self.reasoning_tokens + other.reasoning_tokens,
        )


@dataclass(frozen=True, slots=True)
class LLMResult:
    text: str | None
    tool_calls: list[ToolCall]
    usage: Usage
    model: str
    # Элементы ответа как есть (вызовы, рассуждение) — передаются обратно на
    # следующем шаге того же хода; между ходами не переносятся.
    output_items: list[dict[str, Any]] = field(default_factory=list)


class LLMProvider(Protocol):
    name: str
    model: str

    async def complete(
        self,
        *,
        instructions: str,
        input_items: list[dict[str, Any]],
        tools: list[ToolSpec],
        max_output_tokens: int,
        cache_key: str | None = None,
    ) -> LLMResult: ...

    async def complete_json(
        self,
        *,
        instructions: str,
        input_items: list[dict[str, Any]],
        schema_name: str,
        schema: dict[str, Any],
        max_output_tokens: int,
    ) -> tuple[dict[str, Any], Usage]:
        """Ответ строго по JSON-схеме (summary диалога)."""
        ...
