"""Провайдер для тестов: шаги ответа задаёт тест (вызов tool, текст или ошибка)."""

import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from app.ai.providers.base import LLMResult, ProviderError, ToolCall, ToolSpec, Usage


@dataclass(frozen=True, slots=True)
class Say:
    text: str


@dataclass(frozen=True, slots=True)
class Call:
    name: str
    arguments: dict[str, Any]


@dataclass(frozen=True, slots=True)
class Fail:
    retryable: bool = True


Step = Say | Call | Fail | Callable[[list[dict[str, Any]]], "Say | Call"]


@dataclass
class ScriptedProvider:
    """Каждый вызов `complete` берёт следующий шаг сценария. Шаг-функция получает
    ввод и решает сама (например, повторяет сумму из результата tool)."""

    steps: list[Step] = field(default_factory=list)
    name: str = "fake"
    model: str = "scripted"
    requests: list[dict[str, Any]] = field(default_factory=list)
    usage: Usage = field(
        default_factory=lambda: Usage(input_tokens=1000, output_tokens=100, cached_input_tokens=200)
    )
    summary: dict[str, Any] | None = None
    # Действие теста перед шагом N (с 1): «клиент дописал», «менеджер вмешался».
    before_step: dict[int, Callable[[], Awaitable[None]]] = field(default_factory=dict)

    async def complete(
        self,
        *,
        instructions: str,
        input_items: list[dict[str, Any]],
        tools: list[ToolSpec],
        max_output_tokens: int,
        cache_key: str | None = None,
    ) -> LLMResult:
        self.requests.append(
            {
                "instructions": instructions,
                "input": list(input_items),
                "tools": [t.name for t in tools],
            }
        )
        if not self.steps:
            raise AssertionError("scripted provider has no more steps")
        hook = self.before_step.get(len(self.requests))
        if hook is not None:
            await hook()
        step = self.steps.pop(0)
        if callable(step) and not isinstance(step, Say | Call | Fail):
            step = step(input_items)
        if isinstance(step, Fail):
            raise ProviderError("scripted failure", retryable=step.retryable)
        if isinstance(step, Call):
            call_id = f"call_{len(self.requests)}"
            call = ToolCall(call_id, step.name, json.dumps(step.arguments, ensure_ascii=False))
            item = {
                "type": "function_call",
                "call_id": call_id,
                "name": step.name,
                "arguments": call.arguments,
            }
            return LLMResult(None, [call], self.usage, self.model, [item])
        return LLMResult(step.text, [], self.usage, self.model, [])

    async def complete_json(
        self,
        *,
        instructions: str,
        input_items: list[dict[str, Any]],
        schema_name: str,
        schema: dict[str, Any],
        max_output_tokens: int,
    ) -> tuple[dict[str, Any], Usage]:
        self.requests.append(
            {"instructions": instructions, "input": list(input_items), "schema": schema_name}
        )
        return dict(self.summary or {}), self.usage


def last_tool_output(input_items: list[dict[str, Any]]) -> dict[str, Any]:
    """Результат последнего tool в вводе — для шагов-функций сценария."""
    for item in reversed(input_items):
        if item.get("type") == "function_call_output":
            return json.loads(item["output"])  # type: ignore[no-any-return]
    raise AssertionError("no tool output in input")
