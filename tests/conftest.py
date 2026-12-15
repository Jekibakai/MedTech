"""Тесты — без сети и ключей (CLAUDE.md → «Команды»).

Настройки читают `.env`, где у разработчика могут лежать настоящие ключи. Переменные окружения
важнее `.env`, поэтому до загрузки приложения обнуляем ключи внешних сервисов: тест, забывший
подменить провайдера, получит «ИИ недоступен», а не настоящий запрос в OpenAI, Groq или MyDoc.
"""

import os

# Пустая строка, а не удаление: иначе снова подхватится значение из `.env`.
# Пустой SecretStr ложен — код считает ключ незаданным.
for name in (
    "LLM_API_KEY",
    "LLM_BASE_URL",
    "GROQ_API_KEY",
    "MYDOC_API_KEY",
    "MYDOC_BASE_URL",
    "GREEN_API_TOKEN",
    "GREEN_WEBHOOK_SECRET",
    "YANDEX_TTS_API_KEY",
    "GREEN_API_URL",
):
    os.environ[name] = ""
os.environ["MYDOC_ACCOUNTS"] = "[]"
os.environ["MYDOC_USE_FAKE"] = "true"
# Внешняя обработка медданных выключена, как в `.env.example`; тесты включают её сами.
os.environ["ALLOW_EXTERNAL_MEDICAL_AI"] = "false"
os.environ["EXPO_ACCESS_TOKEN"] = ""
os.environ["TTS_PROVIDER"] = "openai"
os.environ["PUSH_ENABLED"] = "false"
os.environ["WHATSAPP_ENABLED"] = "false"
os.environ["RADAR_ACCOUNTS"] = "[]"
os.environ["RADAR_BRANCHES"] = '["arai-center"]'
os.environ["DRUG_SCAN_BRANCHES"] = '["arai-center","arai-north","samal-main"]'
os.environ["VOICE_ANGIME_BRANCHES"] = '["arai-center","arai-north","samal-main","md-2"]'
