"""OpenAI-совместимый Responses API (из Angime, C-02 D1): без хранения у провайдера,
строгие схемы функций, последовательные вызовы tools. Повторы — делом хода AI, не SDK.
`base_url` позволяет подключить другой совместимый сервис (например, Groq)."""

import json
from typing import Any

import openai

from app.ai.providers.base import LLMResult, ProviderError, ToolCall, ToolSpec, Usage

RETRYABLE = (
    openai.RateLimitError,
    openai.APITimeoutError,
    openai.APIConnectionError,
    openai.InternalServerError,
)


def _usage(raw: Any) -> Usage:
    if raw is None:
        return Usage()
    details = getattr(raw, "input_tokens_details", None)
    output_details = getattr(raw, "output_tokens_details", None)
    return Usage(
        input_tokens=raw.input_tokens or 0,
        output_tokens=raw.output_tokens or 0,
        cached_input_tokens=getattr(details, "cached_tokens", 0) or 0,
        reasoning_tokens=getattr(output_details, "reasoning_tokens", 0) or 0,
    )


class OpenAIProvider:
    name = "openai"

    def __init__(
        self,
        *,
        api_key: str,
        model: str,
        reasoning_effort: str | None = "low",
        timeout_seconds: float = 25.0,
        base_url: str | None = None,
    ) -> None:
        self.model = model
        self._reasoning = reasoning_effort or None
        self._client = openai.AsyncOpenAI(
            api_key=api_key,
            base_url=base_url or "https://api.openai.com/v1",
            timeout=timeout_seconds,
            max_retries=0,
        )

    def _common(self, max_output_tokens: int) -> dict[str, Any]:
        params: dict[str, Any] = {
            "model": self.model,
            "store": False,  # не сохранять объект ответа для последующего чтения
            "max_output_tokens": max_output_tokens,
        }
        if self._reasoning:
            params["reasoning"] = {"effort": self._reasoning}
            # Рассуждение между шагами одного хода — зашифрованным, без хранения у OpenAI.
            params["include"] = ["reasoning.encrypted_content"]
        return params

    async def _create(self, **params: Any) -> Any:
        try:
            return await self._client.responses.create(**params)
        except RETRYABLE as exc:
            raise ProviderError(type(exc).__name__, retryable=True) from exc
        except openai.OpenAIError as exc:
            raise ProviderError(type(exc).__name__, retryable=False) from exc

    async def complete(
        self,
        *,
        instructions: str,
        input_items: list[dict[str, Any]],
        tools: list[ToolSpec],
        max_output_tokens: int,
        cache_key: str | None = None,
    ) -> LLMResult:
        params = self._common(max_output_tokens)
        params.update(
            instructions=instructions,
            input=input_items,
            tools=[
                {
                    "type": "function",
                    "name": t.name,
                    "description": t.description,
                    "parameters": t.parameters,
                    "strict": True,
                }
                for t in tools
            ],
            tool_choice="auto",
            parallel_tool_calls=False,
        )
        if cache_key:
            params["prompt_cache_key"] = cache_key
        response = await self._create(**params)
        calls: list[ToolCall] = []
        texts: list[str] = []
        items: list[dict[str, Any]] = []
        for item in response.output or []:
            dumped = item.model_dump(exclude_none=True)
            if item.type == "function_call":
                calls.append(ToolCall(item.call_id, item.name, item.arguments))
                items.append(
                    {
                        k: dumped[k]
                        for k in ("type", "id", "call_id", "name", "arguments")
                        if k in dumped
                    }
                )
            elif item.type == "reasoning":
                items.append({k: v for k, v in dumped.items() if k != "status"})
            elif item.type == "message":
                for part in item.content or []:
                    if getattr(part, "type", None) == "output_text":
                        texts.append(part.text)
        return LLMResult(
            text="".join(texts).strip() or None,
            tool_calls=calls,
            usage=_usage(response.usage),
            model=response.model or self.model,
            output_items=items,
        )

    async def complete_json(
        self,
        *,
        instructions: str,
        input_items: list[dict[str, Any]],
        schema_name: str,
        schema: dict[str, Any],
        max_output_tokens: int,
    ) -> tuple[dict[str, Any], Usage]:
        params = self._common(max_output_tokens)
        params.update(
            instructions=instructions,
            input=input_items,
            text={
                "format": {
                    "type": "json_schema",
                    "name": schema_name,
                    "schema": schema,
                    "strict": True,
                }
            },
        )
        response = await self._create(**params)
        text = getattr(response, "output_text", None) or ""
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ProviderError("invalid_json", retryable=True) from exc
        return data, _usage(response.usage)
