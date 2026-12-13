# Memory Bank + ECC — правила совместной работы

Memory Bank решает, **что** и **зачем** строим. ECC помогает решить, **как** строить, тестировать и проверять.
Claude Code согласует обе системы. Продуктовые правила из `CLAUDE.md` выше любых рекомендаций ECC.

## 1. Кто за что отвечает
| Система | Владеет | Где |
|---|---|---|
| Memory Bank | требования, план, решения (O-*), вопросы (Q-*), статус, уроки проекта | `memory-bank/`, команды `/van` `/plan` `/creative` `/build` `/reflect` `/archive` |
| ECC | агенты, скиллы, TDD, ревью, безопасность, хуки, экономия контекста | плагин `ecc@ecc` (`/ecc:*`, агенты `ecc:*`) |

ECC не ведёт параллельную базу знаний о проекте. План один, и он в `memory-bank/tasks.md`.

## 2. Приоритет источников
1. `CLAUDE.md` (неизменяемые правила продукта) и решения владельца в `tasks.md` (O-*).
2. Документы Memory Bank — для требований, архитектуры и планов.
3. Код и тесты — фактическое состояние реализации. Если Memory Bank расходится с кодом, верь коду и исправь запись в Memory Bank.
4. ECC — общие инженерные практики.
5. Если совет ECC противоречит архитектуре проекта, следуй документу. Если расхождение меняет архитектуру или поведение продукта, запиши вопрос Q-* и спроси владельца.

## 3. ECC по этапам
| Этап | Что берём из ECC | Куда пишем результат |
|---|---|---|
| `/van` | агент `Explore` или `ecc:code-explorer` — только для незнакомой области кода | уровень и фокус → `tasks.md`, `activeContext.md` |
| `/plan` | `ecc:planner`, `ecc:architect` — для уровней 3–4; скиллы `ecc:api-design`, `ecc:contract-first` — при смене OpenAPI | план → `tasks.md` (свой блок потока) |
| `/creative` | `ecc:architect`, `ecc:code-architect`; для медданных и ИИ — `ecc:healthcare-phi-compliance`, `ecc:healthcare-reviewer` | `memory-bank/creative/creative-*.md`, решения → `tasks.md` |
| `/build` | `ecc:tdd-workflow`, `ecc:python-patterns`, `ecc:fastapi-patterns`; при поломке сборки — `*-build-resolver`; ворота ревью (п. 4) | прогресс → `tasks.md`, `progress.md` |
| `/reflect` | по желанию `ecc:agent-evaluator` для оценки результата | `memory-bank/reflection/reflection-*.md` |
| `/archive` | `ecc:update-docs` — только для `docs/`, не для `memory-bank/`; `ecc:commit-reviewer` — если владелец попросил коммит | `memory-bank/archive/archive-*.md` |

## 4. Ворота ревью перед закрытием `/build`
Ревью нужно с уровня 2. На уровне 1 достаточно тестов, линтера и личного просмотра diff.
- Python/FastAPI — `ecc:python-reviewer` или `ecc:fastapi-reviewer` (для уровней 3–4 обязательно).
- Вход, токены, права, загрузки, новые маршруты — `ecc:security-reviewer`.
- Медданные, протоколы, документы, ИИ-ответы — `ecc:healthcare-reviewer`.
- `mobile/` — `ecc:react-reviewer` и `ecc:typescript-reviewer`.

Находки CRITICAL и HIGH исправляются до закрытия этапа. Остальные исправляются или записываются в `tasks.md` с причиной.
Отчёт агента «всё готово» не означает, что задача сделана. Готово, когда сам прогнал проверки (`testing.md`) и они прошли.

## 5. Что из ECC не используем без явной просьбы владельца
Эти инструменты создают параллельный план, базу знаний или процесс:
- `/ecc:plan`, `/ecc:prp-plan`, `/ecc:prp-prd`, `/ecc:plan-prd`, `/ecc:blueprint`, `ecc:architecture-decision-records`. Решения пишем в `creative/` и таблицу O-*.
- `/ecc:epic-*`, `ecc:story-lifecycle`, `ecc:spec-miner` / OpenSpec, `/ecc:update-codemaps` (создаёт `docs/CODEMAPS`).
- Конвейеры `/ecc:orch-*`, `/ecc:multi-*`, `/ecc:gan-*`, `/ecc:santa-loop`, `/ecc:loop-start`, `ecc:devfleet`.
- `/ecc:save-session`, `/ecc:resume-session`, `ecc:ck` и instincts (`/ecc:learn`, `/ecc:evolve`) — только как личные заметки. Состояние проекта живёт в `activeContext.md` и `progress.md`.
- Инструменты, отправляющие код или данные во внешние сервисы (`/ecc:astra-review`, `ecc:council-multi-model`, `ecc:exa-search`, `ecc:deep-research` по коду), — только с разрешения владельца и никогда с ПДн или секретами.
- `/ecc:pr`, `/ecc:prp-commit` — коммит и PR только по просьбе владельца (`CLAUDE.md` → Git).

## 6. Субагенты и контекст
- Читай только нужные для этапа файлы `memory-bank/`, без повторного чтения неизменённых. Карта чтения есть в каждой команде.
- Субагент — для ворот ревью и для объёмного независимого поиска. Простую правку делай сам.
- В задание субагенту передавай поток, задачу из `tasks.md`, список файлов и правила `CLAUDE.md`, которые он должен проверить. Проси короткий итог: находки с `file:line`.
- Никогда не передавай субагентам и MCP реальные ПДн, ключи или содержимое `.env`.
- `/compact` (скилл `ecc:strategic-compact`) — на границе этапов, после обновления Memory Bank, а не в середине правки.
- Временный вывод агентов (логи, полные отчёты) не копируем в Memory Bank. Записываем только решения, итог проверок и уроки.

## 7. Хуки ECC
- Хуки ECC (например, gateguard) выполняются как обратная связь пользователя. Коротко ответь на требование и повтори действие.
- Хуки не отключаем и не обходим сами. Если хук мешает правилу проекта, сообщи владельцу.
- Хук не отменяет правил `CLAUDE.md`: секреты, ПДн, коммиты только по просьбе.
