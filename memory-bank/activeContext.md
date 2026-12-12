# Active Context — MyDoc

## Поток A — шлюз и МИС · 2026-12-12
Готовы контракт v0, серверная часть 2.1–2.5 на демо-МИС, каркас кабинетов и конфигурация CI. Следующий этап A2/A3 — маршруты кабинетов. Методы чата реализует поток C.

- Запуск из корня проекта — `uv run uvicorn main:app --reload`. На `/docs` Swagger UI читает полный `/openapi.yaml`. Файл для мобильных моков — `docs/api/openapi.yaml`. Операции с `x-planned: true` пока существуют только в контракте. По `/openapi.json` FastAPI отдаёт схему работающих маршрутов.
- Вымышленные учётки для `MYDOC_USE_FAKE=true` — Алия `+77000000001` / `aliya-demo` и Дана `+77000000002` / `dana-demo`. Для входа врача по коду используйте `/api/v1/auth/doctor/code/request` и `/api/v1/auth/doctor/code/verify`. Код из консоли действует 180 секунд, максимум пять попыток. WhatsApp не подключён.
- Клиент получает `tokens`, `access.roles[].clinics[].branches[].features` и `role_selection_required`. Дана выбирает между пациентом и врачом. Алия входит как пациент. Список прав обновляется через `GET /api/v1/context` с `Authorization: Bearer <access_token>`.
- На `GET /api/v1/context/current` и в кабинетах передавайте также `X-Role`, `X-Clinic-Id`, `X-Branch-Id`. Для Алии сравните `patient / arai / arai-center` и `patient / samal / samal-main`. Услуги и визиты различаются. У Даны `doctor / samal / samal-main` даёт 403 `access_denied`. Для новых методов используйте `CurrentContext` и `require_role(role, feature)` из `app/api/dependencies.py`.
- Сессии в памяти одного процесса до перезапуска. Access действует 15 минут, refresh — 7 дней. Обновление заменяет оба токена. При отключённой демо-МИС вызовы МИС получают 503 `mydoc_unavailable` до реализации настоящего клиента.
- Проверено локально — 91 тест, Ruff, валидатор OpenAPI 3.1, загрузка 37 операций и вход пациента через Swagger UI в Chrome.

## Старт потоков B и C · 2026-12-12
- Стек мобильного решён (Q-03): React Native + Expo, TypeScript, `mobile/`. B начинает с B1 (1.3–1.4), затем B2 (UI 2.1–2.7).
- Роутер `app/api/routes/ai.py` подключён в `app/main.py`. C начинает с C1 (7.2, `POST /api/v1/chat`).
- Инструкции запуска, демо-учётки, моки — `team-plan.md` → «Старт B и C».
- Для установки на iPhone владельцу нужен Apple Developer Program ($99/год).

## Поток B — мобильное приложение
_(B ведёт этот блок)_

## Поток C — ИИ и Angime
_(C ведёт этот блок)_

## Состояние проекта при инициализации Memory Bank
- ТЗ «MyDoc-Angime-v31.docx» разобрано → `reference/tz-mydoc-angime-v31.md`; этапы и задачи — `tasks.md`.
- Код: шлюз FastAPI `app/` с ИИ-ядром, перенесённым из Angime (агент записи, guardrails, сводка), контрактом клиента MyDoc и демо-МИС; `/health`. Подробности — `tasks.md` → «Сделано вне очереди». Тесты: 75 passed.
- Git: `origin` = `Jekibakai/MedTech`, ветка `main`; волна 0 (контракт, вход, каркас, CI) запушена 2026-12-12. Дальше — ветки `a/*`, `b/*`, `c/*` и PR в `main`.
- Команды Memory Bank (`/van`, `/plan`, `/creative`, `/build`, `/reflect`, `/archive`) скопированы из Angime в `.claude/commands/`. Файлов `.cursor/rules/isolation_rules/*` нет — команды выполняются по своему тексту.
- Исходники Angime: `Angime-master.zip` у владельца; временная распакованная копия — см. `techContext.md`.

## Блокеры
- Нет документации и доступа к API MyDoc (Q-01, Q-02) — без них этапы 2–5 можно делать только на fake-клиенте.

## Решения владельца, которые ждут
См. `tasks.md` → «Открытые вопросы» (Q-01…Q-13).
