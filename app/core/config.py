"""Настройки шлюза MyDoc из окружения (`.env`). Секреты — только здесь, не в приложении."""

from decimal import Decimal
from functools import lru_cache
from typing import Literal

from pydantic import BaseModel, Field, HttpUrl, SecretStr, field_validator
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


class LiveAccountSettings(BaseModel):
    """Тестовая учётная запись клиники MyDoc. Пароль — только в окружении сервера."""

    role: Literal["patient", "doctor"]
    phone: str = Field(pattern=r"^\+[1-9][0-9]{7,14}$")
    password: SecretStr
    mydoc_id: int | None = None
    branches: list[int] = []


class RadarAccount(BaseModel):
    login: str = Field(min_length=1, max_length=100)
    password: SecretStr = Field(min_length=1)
    role: Literal["manager", "registrar"]
    branches: list[int] = Field(min_length=1)

    @field_validator("login")
    @classmethod
    def distinct_from_demo(cls, value: str) -> str:
        if value.strip().casefold() in {"manager", "registrar", "helper"} or not value.strip():
            raise ValueError("Use a distinct login for MD staff")
        return value.strip()


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    environment: str = "local"
    web_demo: bool | None = None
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

    # --- МИС MyDoc: REST API v1.1, https://api.my-doc.kz/ ---
    mydoc_base_url: str = "https://api.my-doc.kz/api/"
    # Токен подписчика. Задан — клиника «MD» работает через настоящий API MyDoc.
    mydoc_api_key: SecretStr | None = None
    mydoc_timeout_seconds: float = 15.0
    # API: не больше одного запроса в 2 секунды. У тестового токена лимит повышен.
    mydoc_min_interval_seconds: float = 2.0
    # Филиалы подписчика для приложения; пусто — все из /branches.
    mydoc_branches: list[int] = []
    mydoc_clinic_name: str = "MD"
    # ID источника из /patientsources; пусто — «Интернет» из ответа МИС.
    mydoc_patient_source: int | None = None
    # Тестовые учётные записи (входа в API MyDoc пока нет), JSON-список:
    # [{"role":"patient","phone":"+7…","password":"…"},
    #  {"role":"doctor","phone":"+7…","password":"…","mydoc_id":435}]
    mydoc_accounts: list[LiveAccountSettings] = []
    # Пока API нет — демо-данные «Арай» и «Самал» (`integrations/mydoc/fake.py`).
    mydoc_use_fake: bool = True
    mydoc_fake_faults: dict[str, Literal["failure", "timeout", "lost_response"]] = {}
    # Только для локальной проверки входа врача по коду: демо-МИС печатает код в stderr.
    # По умолчанию выключено, с настоящим MyDoc не работает (код приходит в WhatsApp).
    mydoc_fake_show_codes: bool = False
    mydoc_fake_contact_policies: dict[str, ContactPolicy] = {}

    # --- Лист ожидания (6.3): сколько минут пациент может ответить на предложение ---
    waitlist_offer_ttl_minutes: int = Field(default=30, ge=1, le=1440)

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
    push_enabled: bool = False
    whatsapp_enabled: bool = False
    expo_access_token: SecretStr | None = None
    green_api_url: str = ""
    green_api_instance_id: str = ""
    green_api_token: SecretStr | None = None

    green_webhook_secret: SecretStr | None = None
    radar_accounts: list[RadarAccount] = []
    radar_branches: list[str] = ["arai-center"]
    # None — все филиалы с правом МИС, [] — выключено.
    drug_scan_branches: list[str] | None = None
    voice_angime_branches: list[str] | None = None
    tts_provider: Literal["openai", "speechkit", "off"] = "openai"
    yandex_tts_api_key: SecretStr | None = None
    yandex_tts_voice: str = "saule"

    # --- лимиты ИИ (как в Angime) ---
    ai_max_steps: int = 6
    ai_turn_budget_seconds: float = 45.0
    ai_max_output_tokens: int = 1200
    ai_max_input_tokens: int = 16_000
    ai_languages: tuple[str, ...] = ("ru", "kk")


@lru_cache
def get_settings() -> Settings:
    return Settings()
