# Tech Context — MyDoc

## Репозиторий
- GitHub: `Jekibakai/MedTech` (на 2026-12-13 приватный — для сдачи нужен Public), remote `origin` = `git@github.com:Jekibakai/MedTech.git`, ветка `main`.
- Локально: `/home/nurik/PycharmProjects/FastAPIProject` (Linux, PyCharm).
- Python 3.12, менеджер пакетов **uv** (`uv sync`, `uv run …`). Зависимости: fastapi, uvicorn, httpx, openai, structlog, pydantic-settings; dev: pytest, pytest-asyncio, ruff.
- Структура `app/`: `core/` (config, logging, redaction) · `ai/` (agent, tools, guardrails, prompts, context, summary, providers) · `domain/` (handoff) · `integrations/mydoc/` (client, models, fake) · `services/` (booking) · `main.py`. Корневой `main.py` — только реэкспорт для PyCharm.
- Демо-МИС `FakeMyDocClient`: клиники «Арай» (терапевт 12 000 ₸, Дана Омарова, 16.12 10:30 и 15:00, 19.12 10:00, анализ 22.12 09:00) и «Самал» (терапевт 9 000 ₸, 16.12 11:30; анализ 22.12 10:00). Год 2026, пояс Asia/Almaty.

## Стек
| Часть | Решение | Статус |
|---|---|---|
| Gateway / backend | Python 3.12+, FastAPI, uvicorn, httpx, pydantic-settings | есть каркас |
| Мобильное приложение iOS + Android | React Native + **Expo SDK 58**, TypeScript 5.9, Node 22 (`~/.local/opt/node22/bin`) | Q-03 ✅, SDK 58 — O-5 |
| Сборки | iOS — Expo Go (`npx expo start --tunnel`), Android — APK через EAS (`mobile/eas.json`, профиль `preview`) | не собирались |
| Хостинг шлюза | Render (`render.yaml`, Docker, Starter) или свой сервер с Compose + Caddy | O-2 — ждёт владельца |
| Веб-панель Angime | из `Angime-master/frontend` (доп. объём) | Q-08 |
| Речь → текст | Whisper через **Groq API** (`whisper-large-v3`) | ключ `GROQ_API_KEY` в `.env` (Q-05 ✅); вызов только при `ALLOW_EXTERNAL_MEDICAL_AI=true` и согласиях пациента `transcript` + `external` |
| LLM (черновик протокола, сводки, чат) | провайдер из Angime `ai/providers` (OpenAI-совместимый API) | Q-06 |
| WhatsApp MyDoc | **Green API** | доступ — Q-04 |
| WhatsApp Angime | WhatsApp Cloud API (Meta) | исключить дубли с Green API |
| Push | APNs / FCM — желательно | можно не делать, но указать явно |
| Оплата | действующая интеграция WebKassa и Kaspi (на стороне MyDoc) | только статусы/документы |

## Внешние системы
- **API МИС MyDoc v1.1** — `https://api.my-doc.kz/api/`, документация на корне домена. Токен подписчика в заголовке `Authorization` без `Bearer`, лимит 1 запрос / 2 с (у тестового выше), время Asia/Almaty без смещения. Реализовано только GET + перечисленные POST/PATCH/DELETE (`/patients`, `/appointments`, `/payments`). Тестовый подписчик «MD», филиалы 2 и 19, график до 25.12.2026. Входа, записи осмотра, смены статуса приёма, бонусов в API нет (Q-20, Q-21). Интеграция **проверена** 2026-12-13 — см. `activeContext.md`.
- **Angime** — исходники `Angime-master.zip` (у владельца). Распакованная копия для чтения: `/tmp/claude-1000/s/681978280659/scratchpad/angime_src/Angime-master` (временная, может исчезнуть — исходник у владельца).

## Что взято из Angime (`backend/app`) — перенесено 2026-12-12, см. `tasks.md`
| Модуль Angime | Что делает там | Что нужно для MyDoc |
|---|---|---|
| `ai/providers/{base,openai,fake}.py` | протокол `LLMProvider`, `complete`/`complete_json`, tool calls, usage; fake для тестов | взять почти как есть |
| `ai/agent.py` (`SalesAgent`, `AgentLimits`) | цикл агента с tools и лимитами | агент записи к врачу: уточнить пожелания → поиск слотов → варианты → подтверждение |
| `ai/tools.py` (`ToolRunner`) | поиск товаров, наличие, расчёт заказа, статус, «предварительное предложение» | tools: поиск услуг/врачей по филиалу, свободные слоты и цены из MyDoc, создание записи после подтверждения, проверка ответа МИС |
| `ai/guardrails.py` (`check_reply`, `TurnFacts`, `FactsBuilder`) | проверка цен и утверждений о наличии в ответе | сверка врача, времени, филиала, цены с ответом API |
| `ai/prompts.py` (`Persona`, `instructions`) | правила выбора языка | RU/KZ, тон медицинской регистратуры, запрет медсоветов |
| `ai/context.py` (`detect_language`, `build_input`) | сбор контекста, определение языка, оценка токенов | как есть |
| `ai/summary.py` (`SummaryService`) | сводка переписки | разделить: организационный запрос для регистратора / анкета для врача |
| `services/analytics.py` | диалоги, заказы, время ответа, передачи | диалог → факт записи; места из листа ожидания |
| `channels/whatsapp/*` | адаптер WhatsApp Cloud API | только если нужен канал Angime; для MyDoc — Green API |
| `core/{secrets,redaction,logging,rate_limit}.py` | шифрование секретов, маскирование ПДн в логах | полезно для Gateway |

Зависимости Angime-backend: SQLAlchemy/asyncpg, Dramatiq/Redis, APScheduler, openai, httpx, structlog, pyjwt, argon2 — брать только нужное.

## Тестовое окружение (подготовить до демо, стр. 18)
Доступ к API MyDoc; две тестовые клиники; пациент с историей и документом; врач с проверяемыми правами; шаблон протокола; отдельное время приёма на каждое устройство; варианты из чата сверены с расписанием MyDoc.
