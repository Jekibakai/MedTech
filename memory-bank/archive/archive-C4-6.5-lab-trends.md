# АРХИВ ЗАДАЧИ: 6.5 «Динамика анализов и „Объяснить изменения“»

## МЕТАДАННЫЕ
- ID: C4 · 6.5 · TASK-010
- Поток: C — ИИ и Angime
- Ветка: `c/6.5-lab-trends` (от `main` 3a5db08, после PR #9). На момент архива не закоммичено.
- Даты: 2026-12-13 (VAN → PLAN → CREATIVE → BUILD → REFLECT → ARCHIVE)
- Уровень: 3

## ИТОГ
Алия в «Арай» открывает **Анализы → Динамика анализов** и выбирает показатель и период. На графике видны значения и полоса диапазона из каждого отчёта. Нажатие на точку открывает отчёт лаборатории. Результаты другого метода или без метода, единиц и диапазона показаны отдельно с причиной. «Объяснить изменения» даёт три раздела на русском или казахском: что изменилось, что отмечено в отчёте, что спросить у врача. Под ними всегда пометка «описание, а не оценка». Пример ТЗ (18 → 15 → 12, диапазон 6–10, выше на 2) воспроизводится.

Тексты строят правила. ИИ только перефразирует, при согласии пациента и `ALLOW_EXTERNAL_MEDICAL_AI=true`. Ответ модели проверяется по фактам в порядке появления и на оценки, иначе показывается текст правил. Живой MyDoc показателей по полям не отдаёт (Q-25), поэтому для MD динамика недоступна.

## ТРЕБОВАНИЯ
По `tasks.md` → 6.5, ТЗ стр. 9, 16:
- «Медкарта → Анализы»: показатель, период, график; точка → исходный отчёт;
- сопоставимость по названию, методу и единицам; диапазон из каждого отчёта; несопоставимые — отдельно;
- объяснение: что изменилось / что отмечено / что спросить у врача — только описание, оценку даёт врач, срок контроля — из назначения;
- правила 1–3, 5, 6, 9 `CLAUDE.md`.

## РЕАЛИЗАЦИЯ
**Контракт** (`docs/api/openapi.yaml`, ждёт ревью A):
- `GET /patient/analyses/series` (`analysisSeries`, `date_from`/`date_to`) → `LabSeriesList`: `source_available`, `series[]` (`LabSeries` с `LabPoint`: значение и диапазон как в отчёте, `position`, `document_id|null`), `incomparable[]` (`LabUnmatched` с `reason`);
- `POST /patient/analyses/explain` (`explainAnalysisSeries`, `ExplainRequest`: `series_id`, период, `language`, `ai_consent`) → `LabExplanation`: `source: rules|ai`, три `LabSection`, `point_ids`, `notice`;
- права обоих методов — `require_role("patient", "analyses")`; чужой или пустой ряд → 404.

**Слои:**
- `app/domain/lab_trends.py`:
  - нормализация и ключ ряда (`sha256` клиники и ключа, 16 hex);
  - `build_series`, `position` включительно;
  - `explain_rules` RU/KK: разброс значений, год при разных годах, разделитель по отчёту;
  - модели запроса и ответа.
- `app/ai/lab_explain.py`: `rephrase` (только текст правил в `<data>`), `facts()`, `safe()`. Проверки — упорядоченные факты с границами слов, `check_grounded`, `assessment_claims`, вопросы с «?».
- `app/ai/guardrails.py`: `assessment_claims` — оценки и советы RU/KK.
- `app/services/lab_trends.py`: ряды и объяснение. Модель вызывается только при согласии и наличии фабрики.
- `app/api/routes/patient.py`: два маршрута, фабрика модели при `allow_external_medical_ai`.
- `app/integrations/mydoc/client.py`: `patient_lab_values` → `LabValues`.
- `fake/patient.py`:
  - `LabLine`; у `Study` поля `values` и отчёт без визита;
  - `StudyRow`, `lab_values`, набор ТЗ `LAB_REPORTS`;
  - гемоглобин к существующим исследованиям;
  - права в `analyses`, `documents`, `download`.
- `fake/doctor.py`: отчёты без визита — в карте врача своего филиала.
- `live/client.py`: `md` → `available=False`.

**Мобильное** (`mobile/`, согласовать с B):
- `src/app/patient/trends.tsx` — данные шлюза, период 90/180/365/всё, точка → `/patient/file/[id]`, флажок согласия, несопоставимые отдельно, положение точки текстом;
- `src/patient/extra/series.ts` — `toNumber`, `plotted`, `periodStart`;
- i18n RU/KK, `schema.ts` перегенерирован.

**Документация:** `docs/mydoc-demo.md` → «Динамика анализов и „Объяснить изменения“ (6.5)» — сценарий, методы, упрощения.

## ПРОВЕРКА
- `ruff check`, `ruff format --check` ✅.
- `pytest`: 552 passed, 3 skipped (+45 тестов).
- Новые тесты:
  - `test_lab_trends_domain.py`, `test_lab_trends.py`, `ai/test_lab_explain.py`;
  - дополнены `ai/test_guardrails.py` и `test_live_mydoc.py`.
- Мобильные `npm test` — 31 ✅.
- `tsc` — одна прежняя ошибка `web.css` в `_layout.tsx`, она есть и в `main`.
- HTTP-прогон шлюза на демо-МИС:
  - ряды;
  - скачивание отчёта по точке;
  - объяснение RU/KK с `source: rules` при выключенном флаге.
- Ревью ECC:
  - `fastapi-reviewer`, `security-reviewer`, `react-reviewer` — без CRITICAL/HIGH;
  - `healthcare-reviewer` — 2 HIGH исправлены:
    1. KK-маркеры без границ слов;
    2. сортировка фактов теряла порядок.
  - MEDIUM исправлены:
    - 5 → 20 → 5 больше не «не изменился»;
    - год в датах;
    - `assessment_claims` расширен;
    - разделитель берётся по всем числам отчёта;
    - положение точки озвучивается текстом.
- Отложено с причиной (`tasks.md` → C4):
  - провайдер в `Depends`;
  - лимит частоты `explain`;
  - односторонние диапазоны (Q-27);
  - двойное озвучивание точки;
  - `dateFrom` после полуночи.

## УРОКИ
- Совпадение перефраза ИИ с исходником проверяется по упорядоченной последовательности фактов. Множества пропускают «с 12 до 18».
- Казахские маркеры только с `\b`: «төмен» ≠ «төмендеді» ≠ «төменгі».
- Новые демо-данные в общем `DemoStore` сразу прогонять полным `pytest`: соседние сценарии вскрывают разрывы видимости и прав.
- С `MYDOC_API_KEY` шлюз работает в `live` даже при `MYDOC_USE_FAKE=true` — передано A.

## ССЫЛКИ
- Рефлексия: `memory-bank/reflection/reflection-C4-6.5-lab-trends.md`
- Решения: `memory-bank/creative/creative-C4-6.5-lab-trends.md`
- Демо и упрощения: `docs/mydoc-demo.md` → 6.5
- PR: ещё нет (коммит и PR — по просьбе владельца)
