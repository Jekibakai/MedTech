"""Сборка провайдера LLM из настроек (один раз на процесс)."""

from app.ai.providers.base import LLMProvider
from app.ai.providers.openai import OpenAIProvider
from app.core.config import Settings


def build_provider(settings: Settings, *, summary: bool = False) -> LLMProvider | None:
    """None — ключ не задан: ИИ-функции недоступны (локально без ключа, тесты)."""
    key = settings.llm_api_key.get_secret_value() if settings.llm_api_key else ""
    if not key:
        return None
    model = (settings.llm_summary_model or settings.llm_model) if summary else settings.llm_model
    return OpenAIProvider(
        api_key=key,
        model=model,
        reasoning_effort=settings.llm_reasoning_effort,
        timeout_seconds=settings.llm_timeout_seconds,
        base_url=settings.llm_base_url,
    )
