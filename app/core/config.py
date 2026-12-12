"""Настройки шлюза MyDoc из окружения (`.env`). Секреты — только здесь, не в приложении."""

from decimal import Decimal
from functools import lru_cache
from typing import Literal

from pydantic import HttpUrl, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.domain.follow_up import ContactPolicy

# Цена за 1 млн токенов, USD (C-02 §8 Angime). Неизвестная модель — расход только в токенах.
DEFAULT_AI_PRICING: dict[str, dict[str, Decimal]] = {
    "gpt-6-luna": {
        "input": Decimal("0.10"),
        "cached_input": Decimal("0.01"),
        "output": Decimal("0.50"),
    },
    "gpt-5.4-mini": {
        "input": Decimal("0.75"),
        "cached_input": Decimal("0.075"),
        "output": Decimal("4.50"),
    },
}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    environment: str = "local"
    log_level: str = "INFO"

    panel_origin: str = ""

    @field_validator("panel_origin")
    @classmethod
    def https_origin(cls, value: str) -> str:
        if not value:
            return ""
        url = HttpUrl(value)
        if (
            url.scheme != "https"
            or url.username
            or url.password
            or "*" in value
            or url.path != "/"
            or url.query is not None
            or url.fragment is not None
        ):
            raise ValueError("PANEL_ORIGIN must be a single HTTPS origin")
        return str(url).rstrip("/")

    # --- МИС MyDoc (Q-01, Q-02: документация и тестовый контур ещё не получены) ---
    mydoc_base_url: str = ""
    mydoc_api_key: SecretStr | None = None
    mydoc_timeout_seconds: float = 15.0
    # Пока API нет — демо-данные «Арай» и «Самал» (`integrations/mydoc/fake.py`).
    mydoc_use_fake: bool = True
    mydoc_fake_faults: dict[str, Literal["failure", "timeout", "lost_response"]] = {}
    # Только для локальной проверки входа врача по коду: демо-МИС печатает код в stderr.
    # По умолчанию выключено, с настоящим MyDoc не работает (код приходит в WhatsApp).
    mydoc_fake_show_codes: bool = False
    mydoc_fake_contact_policies: dict[str, ContactPolicy] = {}

    # --- LLM: агент записи, черновик протокола, сводки (OpenAI-совместимый Responses API) ---
    llm_api_key: SecretStr | None = None
    llm_base_url: str | None = None  # None — api.openai.com
    llm_model: str = "gpt-6-luna"
    llm_summary_model: str | None = None
    llm_reasoning_effort: str | None = "low"
    llm_timeout_seconds: float = 25.0

    # --- Whisper через Groq API (запись приёма, этап 6.1) ---
    allow_external_medical_ai: bool = False
    groq_api_key: SecretStr | None = None
    groq_base_url: str = "https://api.groq.com/openai/v1"
    groq_whisper_model: str = "whisper-large-v3"

    # --- WhatsApp через Green API (уведомления MyDoc, этап 5.3) ---
    green_api_url: str = ""
    green_api_instance_id: str = ""
    green_api_token: SecretStr | None = None

    # --- лимиты ИИ (как в Angime) ---
    ai_max_steps: int = 6
    ai_turn_budget_seconds: float = 45.0
    ai_max_output_tokens: int = 1200
    ai_max_input_tokens: int = 16_000
    ai_languages: tuple[str, ...] = ("ru", "kk")


@lru_cache
def get_settings() -> Settings:
    return Settings()
