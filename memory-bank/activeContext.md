# Active Context — MyDoc

## Веб-кабинет W01–W07 · 2026-12-13
- Сайт: `cd web && npm ci && npm run build`, затем шлюз → `/login`. Демо включается `WEB_DEMO` или `ENVIRONMENT=local`, профили — `docs/web.md`. Без демо новые функции дают 403 `unavailable` (методов MyDoc нет).
- Веб-API смонтирован под `/api/v1` через `WebMount` и забирает только свои пути; собственная схема — `/api/v1/web/openapi.json`. `docs/api/openapi.yaml` не менялся.
- В Docker-образ клиент `web/dist` не входит; состояние сайта хранится в памяти процесса.

## B4 — оставшиеся экраны под методы шлюза · 2026-12-13
- Мобильное вызывает все 124 метода контракта: добавлены проверка контекста `GET /context/current` при каждой смене клиники (`switchContext`), «Контроль назначений» врача под опубликованным протоколом, баннер напоминаний пациента с `claim`. Подробности — `tasks.md` → B4.
- На устройствах не проверено; системного push нет — README («push не сделан») остаётся верным.

## Слияние мобильного приложения B (`b/1.3-mobile-skeleton`) · 2026-12-13
- Основа `mobile/` — приложение B: expo-router, тёмная тема, i18next RU/KZ, react-query, сессия `src/session/`. Прежний `App.tsx` удалён.
- Экраны сопровождения из `main` (план, проверки, сообщения, второе мнение, QR, оцифровка, «За один приезд», голос и ИИ, Angime) перенесены в `mobile/src/followup/` без переписывания. Мост — `followup/Provider.tsx`: запросы идут через общий транспорт `gatewayRequest` (`src/api/client.ts`), страницы — маршрут `/{role}/followup?page=…`. Вход: пациент — карточка «Сервисы» на главной, врач — вкладка «Сервисы». Цвета `followup/ui.tsx` берутся из `src/ui/theme.ts`.
- Контракт — из `main` (first-login и `/patient/profile` реализованы); дубли x-planned из ветки B убраны. `first-login.tsx` и `ProfileScreen` переведены на рабочие методы; профиль врача в МИС нет — у врача только контекст и настройки.
- Добавлены `expo-camera`, `expo-image-picker`, `jsqr`, `react-native-qrcode-svg`; `npm test` запускает тесты B (`*.mjs`) и сопровождения (`*.ts`).
- Проверено: `tsc`, 25 мобильных тестов, expo-doctor 20/20, `expo export --platform web`, 357 серверных тестов, Ruff. Интерфейс глазами и на телефонах не проверяли. `npm run lint`: 2 ошибки в `scripts/check-preview.cjs` (были в ветке B), предупреждения `set-state-in-effect` в `src/followup`.

## Поток A — настоящий API MyDoc (A5) и сдача · 2026-12-13
Ветка `a/live-mydoc` (worktree `../mydoc-live`, от `main` 6446522), не закоммичена — ждёт разрешения владельца. Сдача — до 13.12 23:59 (Астана), модерация 14.12, финал 15.12 17:00.

- Клиника `md` — тестовый подписчик MyDoc «MD» с филиалами `md-2` («Первый филиал», 19 услуг) и `md-19` («Второй Филиал», 1 услуга) идёт в API MyDoc v1.1 (`https://api.my-doc.kz/api/`). «Арай» и «Самал» остаются демо-МИС для функций без методов API. Клиент — `app/integrations/mydoc/live/` (`LiveMyDocClient` наследует `FakeMyDocClient`, поэтому новые методы демо-МИС работают и в живом режиме), выбор клиента — `app/integrations/mydoc/factory.py`.
- Включается токеном `MYDOC_API_KEY`; `/health` → `{"mydoc":"live","live_clinics":"md"}`. Учётки клиники MD — `MYDOC_ACCOUNTS` в `.env` (входа в API нет): пациент ищется по телефону в `/patients`, врачу нужен `mydoc_id` из `/users` (у тестового подписчика `users.username` — телефон сотрудника). Значения — только в `.env` и в окружении хостинга.
- Из MyDoc: `/branches`, `/bookingservices`, `/bookingstaff`, `/bookingavailability` (окна режем на начала приёма по `min_duration`; дни — `available_dates` одним запросом), `POST /appointments` (`source` из `/patientsources`, `country_id` из `/countries`), `DELETE`/`PATCH /appointments/{id}`, `/journal` (визиты, расписание врача), `/patients`, `/users`, `/services`, `/patientseeing` (только `status = 1`).
- Особенности тестового контура: путь осмотров — **`/patientseeing`** (`/patient-seeing` из документации даёт 404); в `/journal` `timefrom` — секунды от начала суток, а не timestamp; `details[].data` осмотра — PHP `serialize` (`live/seeing.py`).
- Локально без API MyDoc: вход, протокол врача (в памяти шлюза, «не отправлено в MyDoc», после публикации виден пациенту), смена статуса приёма, оплата, бонусы, чат и прочее на демо-клиниках. Push нет.
- Живой прогон 13.12: вход пациента и врача, запись `POST /appointments` (журнал 305804), повтор с тем же ключом без дубля, занятое окно → альтернативы, перенос и отмена, история и документ осмотра, профиль, расписание и карта врача, протокол → история пациента, 403 на чужую клинику и филиал.
- Мобильное: Expo SDK 54 → **58** (иначе не откроется в текущем Expo Go), нужен Node 22 (`~/.local/opt/node22/bin`). `eas.json` с профилем `preview` (APK), бейдж «Демо»/«MyDoc» по `live_clinics`, уникальные ключи истории. TypeScript оставлен 5.9 ради `openapi-typescript` (`expo.install.exclude`).
- Проверено: 357 серверных тестов (11 новых — `tests/unit/test_live_mydoc.py` на поддельном сервере MyDoc), Ruff, мобильные `tsc` и 10 тестов, expo-doctor 20/20, `expo export` для iOS и Android. На устройствах и в Expo Go ещё не запускали.
- Для деплоя — `render.yaml` (Docker, Starter, один экземпляр), секреты `MYDOC_API_KEY` и `MYDOC_ACCOUNTS` в панели. Инструкция для жюри — `README.md`.

## Поток A — шлюз и МИС · 2026-12-12
Готовы контракт v0, серверная часть 2.1–2.5 на демо-МИС, каркас кабинетов и конфигурация CI. Следующий этап A2/A3 — маршруты кабинетов. Методы чата реализует поток C.

- Запуск из корня проекта — `uv run uvicorn main:app --reload`. На `/docs` Swagger UI читает полный `/openapi.yaml`. Файл для мобильных моков — `docs/api/openapi.yaml`. Операции с `x-planned: true` пока существуют только в контракте. По `/openapi.json` FastAPI отдаёт схему работающих маршрутов.
- Вымышленные учётки для `MYDOC_USE_FAKE=true` — Алия `+77000000001` / `aliya-demo` и Дана `+77000000002` / `dana-demo`. Для входа врача по коду используйте `/api/v1/auth/doctor/code/request` и `/api/v1/auth/doctor/code/verify`. Код по умолчанию никуда не выводится; для локальной проверки включите `MYDOC_FAKE_SHOW_CODES=true` — демо-МИС напечатает код в консоль шлюза (stderr, без номера). Код действует 180 секунд, максимум пять попыток. WhatsApp не подключён.
- Клиент получает `tokens`, `access.roles[].clinics[].branches[].features` и `role_selection_required`. Дана выбирает между пациентом и врачом. Алия входит как пациент. Список прав обновляется через `GET /api/v1/context` с `Authorization: Bearer <access_token>`.
- На `GET /api/v1/context/current` и в кабинетах передавайте также `X-Role`, `X-Clinic-Id`, `X-Branch-Id`. Для Алии сравните `patient / arai / arai-center` и `patient / samal / samal-main`. Услуги и визиты различаются. У Даны `doctor / samal / samal-main` даёт 403 `access_denied`. Для новых методов используйте `CurrentContext` и `require_role(role, feature)` из `app/api/dependencies.py`.
- Сессии в памяти одного процесса до перезапуска. Access действует 15 минут, refresh — 7 дней. Обновление заменяет оба токена. При отключённой демо-МИС вызовы МИС получают 503 `mydoc_unavailable` до реализации настоящего клиента.
- Проверено локально — 91 тест, Ruff, валидатор OpenAPI 3.1, загрузка 37 операций и вход пациента через Swagger UI в Chrome.

### Поток A — пациент
A2 · 2026-12-12. Ветка `a/patient-2`. На демо-МИС работают 3.1–3.11. Демо-МИС использует время сценария 12 декабря 2026 года, 18:00 по Алматы.

- Для B доступны 20 операций под `/api/v1/patient`. Поля ответов v0 сохранены. У Алии в «Арай» выберите `arai-therapist`, `dana` и 16 декабря. Проверьте слот через `GET /slots/{slot_id}`, затем передайте `slot_id` и заголовок `Idempotency-Key` в `POST /bookings/confirm`.
- При 409 доступны `error.alternatives` в текущем филиале. Для другого слота нужен новый ключ. После обрыва запросите `GET /bookings/status` с прежним ключом. При 404 можно повторить исходное подтверждение с тем же ключом.
- Из прошедшего визита открывайте `GET /history?visit_id=…`. Заключение, рекомендации и назначения появляются только после публикации в `DemoStore.protocols[visit_id]`. По `document_ids` доступны файлы через `GET /documents/{document_id}/download`. Демо отдаёт текстовые файлы без функции подписи.
- Для B — `GET /visits?status=upcoming` или `past`, также сохранён точный фильтр по статусу. Ориентируйтесь на `can_cancel` и `can_reschedule`. В демо «Арай» разрешает отменить минимум за 2 часа, перенести минимум за 4 часа. «Самал» отключает оба действия.
- `POST /visits/{visit_id}/cancel` без тела, `POST /visits/{visit_id}/reschedule` с `slot_id` той же услуги в филиале визита. Для каждого действия нужен новый `Idempotency-Key`. После 503 повторите исходный POST с тем же ключом и контекстом. Шлюз сначала проверит статус в МИС. При 409 прежний визит сохранён, доступны `error.alternatives`.
- `GET /analyses` по клинике. Вложения из `document_ids` доступны при правах `analyses` и `documents`. В `GET /documents?visit_id=…` у медиа `kind` равен `photo`, `video` или `ultrasound`, у файла анализа — `study`. В демо фото и УЗИ из e-mail представлены уже полученными файлами МИС. Связь по пациенту, клинике, филиалу, услуге и времени исследования. Без подходящего опубликованного протокола — `visit_id: null` в списке без фильтра.
- Для B — JSON-схемы сохранены. В скачивании добавлены заголовки `X-Clinic-Id`, `X-Branch-Id`, `X-Document-Date`. У визита дата в `slot.start`, у бонусов клиника на уровне счёта, филиал и дата в `history[]`. Проверены Ruff и 154 теста.

### Поток A — врач
A3 · часть 2 · `a/doctor-2`. Готовы 4.2, 4.7 и 5.1 на демо-МИС с проверкой прав выбранного филиала (O-1). Проверка в действующей МИС зависит от Q-01 и Q-02.

- Для B пути ниже идут от `/api/v1/doctor`. В `PATCH /visits/{visit_id}/status` отправляйте `status` из `Appointment.allowed_statuses` и `Idempotency-Key`. В демо из `created` или `confirmed` доступны `arrived` и `no_show`, дальше `arrived → in_progress → completed`. При 422 обновите расписание. При 503 повторите запрос с тем же ключом, шлюз сначала проверит результат в МИС. Без `visit_status` список пуст, PATCH даёт 403.
- `POST /visits/{visit_id}/protocol/sign` до публикации с отдельным `Idempotency-Key`. Оба поля `SignatureInput.signature_png` и `stamp_png` обязательны, Base64 без префикса, до 1 МиБ на PNG. В ответе `Protocol.signed`. Публикация сохраняет подпись, новая редакция требует повторной подписи. Изображения остаются в МИС.
- `GET /patients/{patient_id}/documents/{document_id}/download` принимает ID из `PatientChart.documents`. В демо файлы текстовые, без отрисовки PNG. Нужны права на карту и, для протокола, `protocols`.
- Для обновления достаточно повторных GET без ETag. В `tests/unit/test_sync.py` проверены две сессии Даны, перенос 16 декабря с 10:30 на 12:00 в расписании, визитах и на главной, появление нового филиала в `GET /api/v1/context` и немедленный 403 при отзыве доступа.

A3 · 2026-12-12. На демо-МИС работают расписание, карта, шаблоны, чтение, сохранение и публикация протокола. Для Даны выбирайте `doctor / arai / arai-center`. Запрос к «Самалу» возвращает 403 `access_denied`.

- В `GET /api/v1/doctor/schedule` на 2026-12-16 видны свободные окна, на 2026-12-19 — запись Алии. Свободное окно имеет `status: free` и пустой `prefill`. В демо карту открывает врач с правом `chart` и записью пациента в выбранном филиале. Полные протоколы требуют `protocols`, черновики доступны только автору.
- Для B в OpenAPI добавлены `Appointment.prefill`, `Protocol.prefill`, `PatientChart.protocols` и `error.missing_fields` при 422. В `PUT` передаются только `template_id` и `fields`. В шаблоне `therapist` обязательны `complaints` и `conclusion`. Для сохранения и публикации нужны отдельные `Idempotency-Key`, при повторе того же действия ключ сохраняется.
- Для чата 4 используйте прошедший визит `visit-past-s-arai-1216-1500` от 2026-12-10 с протоколом `saved`. Публикация через `POST /api/v1/doctor/visits/{visit_id}/protocol/publish` меняет статус в `DemoStore.protocols[visit_id]` на `published`. История пациента учитывает только прошедшие визиты.

### Поток A — клиники
A4 · 2026-12-12. Ветка `a/clinics`. Сверка шагов 1–5 на общей демо-МИС пройдена. На момент старта локальный и удалённый `main` указывали на `90ce06a`, оба кабинета были в рабочем дереве без коммита. Их совместный исходный прогон дал 118 тестов, итоговый — 138.

- Для B под `/api/v1/patient` работают `GET /bonuses`, `GET /payments`, `POST /payments` и `GET /payments/status`. Суммы — десятичные строки. У Алии в «Арай» 1300 бонусов (900 Центральный + 400 Северный филиал), в «Самал» 400. Начисление содержит срок, у списания сумма отрицательная и `expires: null`. Различаются условия, цены, часы приёма и услуги. ЭКГ есть только в «Самал». Дане как врачу доступен только «Арай».
- В `POST /payments` передавайте `visit_id` и новый `Idempotency-Key`. Демо-МИС выдаёт `pending` со ссылкой-заглушкой Kaspi на домене `.invalid`. Списаний нет. Стоимость, предоплата и текущий статус поступают из МИС. У оплаченных визитов есть демо-чеки WebKassa. Файл по `document_ids` открывается через `GET /documents/{document_id}/download` с правами `payments` и `documents`.
- После 503 `mydoc_unavailable` проверяйте `GET /bookings/status` или `GET /payments/status` в прежнем контексте с тем же ключом. При 404 повторите исходный POST с прежним ключом. При 503 повторяйте проверку статуса. Изменение запроса с тем же ключом даёт 422, чужой контекст — 403.
- Сбой в демо включается на старте через `MYDOC_FAKE_FAULTS` в окружении либо в тесте через `mis.faults`. Примеры — `{"*":"failure"}` для всех вызовов, `{"create_booking":"timeout"}` до создания, `{"create_payment":"lost_response"}` после сохранения. Таймаут моделируется без ожидания. Отключение — `{}`. Перезапуск очищает данные демо.
- Прогон с нуля — `uv run pytest -q tests/unit/test_clinics.py -k demo_steps`. Для публикации по новой записи тест переводит часы демо за время приёма. Вручную без перевода часов можно использовать прошедший визит из подраздела врача. Остаются реальные интеграции (Q-01, Q-02) и прогон 8.1 на устройствах.

### Поток A — сверка после A2–A4
2026-12-12. Исправлена область данных пациента и мелочи после проверки чатов 2–4. Ruff и 140 тестов прошли.

- **Решение O-1 (в `tasks.md`)**: запись (услуги, врачи, окна, подтверждение) и кабинет врача — по выбранному филиалу; визиты, главная, история, документы, платежи и бонусы пациента — по всей клинике, из филиалов, где МИС дала эту функцию. Раньше всё фильтровалось по филиалу, и с реальной МИС бонусы и платежи другого филиала той же клиники давали бы 403.
- У «Арай» в демо два филиала: `arai-center` (Дана Омарова) и `arai-north` «Северный филиал», пр. Сейфуллина, 45 (терапевт Ерлан Ахметов, окно 18 декабря 14:00, прошедший визит с опубликованным протоколом, оплатой и бонусами). Для B: при смене филиала внутри клиники списки истории, документов, платежей и бонусов не меняются, меняются только варианты записи.
- Скачивание документа отдаёт имя файла: `Content-Disposition: attachment; filename="<id>.txt"; filename*=UTF-8''<название> <дата>.txt`.
- Открыто для заказчика: Q-17 (правка опубликованного протокола), Q-18 (бонусы — счёт клиники или филиала в реальной МИС).
- Тесты: `tests/unit/test_clinics.py::test_patient_data_spans_branches_booking_stays_in_branch`, `::test_download_has_file_name`.

### Поток A — файлы и сервер
2026-12-12 · `a/uploads-deploy`. Шлюз и 3.12 готовы локально на демо-МИС. По O-2 хостинг и выкладка отложены. Команды — CLAUDE.md, для телефона и экрана B — team-plan.md → «Старт B и C».
- Один контейнер шлюза и один воркер. Сессии, ключи и файлы демо живут до перезапуска. Вход на телефоне по паролю. Caddy отвечает за HTTPS, CORS выключен без `PANEL_ORIGIN`. `/health` отражает режим и доступность шлюза. До A5 режим `MYDOC_USE_FAKE=false` возвращает 503 при обращении к МИС.
- Пациент с правом `documents` отправляет в `POST /api/v1/patient/uploads` один файл до 10 МиБ (PDF/JPG/PNG/HEIC) как `application/octet-stream` с `Idempotency-Key`. При обрыве — `GET /api/v1/patient/uploads/status` с исходным ключом и контекстом. Повтор POST только после 404. Для имитации потерянного ответа — `MYDOC_FAKE_FAULTS={"upload_file":"lost_response"}`.
- Для 6.4/6.6 используйте `Document.id`. В обоих кабинетах `kind=upload`, `visit_id=null`. Пациент видит документы клиники из разрешённых филиалов, врач — по праву на карту в филиале загрузки. Сами анкеты и отчёты как сценарии ещё открыты. Q-13 и Q-15 не решены.
- Локально проверены оба режима, TLS с проверкой сертификата, загрузка по частям, статус и скачивание врачом. Ruff и 202 теста прошли. Физические устройства и настоящий API ещё не проверены.

### Поток A — первый вход и профиль (2.6, 2.7)
2026-12-13 · `main`. Сервер на демо-МИС и экраны в `mobile/src/Account.tsx`; на устройствах не проверены.
- `POST /api/v1/auth/patient/first-login` без токена, с `Idempotency-Key`: ИИН (или `no_iin=true`), номер WhatsApp, ФИО. Ответ `sent` (пароль ушёл на номер из карты, `phone_hint` замаскирован), `account_exists` или `verification_required` с `reason` `no_iin` / `invalid_iin` / `check` и номером заявки. Пароль в ответ не попадает. Повтор тем же ключом — прежний ответ, 5 попыток в час на номер → 429 `too_many_attempts`.
- `GET/PATCH /api/v1/patient/profile` в контексте роли пациента; профиль один на все клиники. Менять можно только поля из `editable`, PATCH с `expected_version`, устаревшая версия → 409.
- Демо-карты: Арман (`010202500786`, `+77000000003`) — без учётной записи; Мадина (`921103400239`, `+77000000004`) — дубль, нужна проверка. Открытые вопросы — Q-09, Q-14, Q-19.

## Сопровождение после приёма · 2026-12-12
Спецификация и сценарий показа — `docs/mydoc-follow-up-spec.md`, задачи — `tasks.md` → «Модуль „Сопровождение пациента после приёма“».
- Сервер этапов 1, 3, 4, 5, 6 работает на демо-МИС. Демо: Алия в «Арай», задача `task-aliya-lab` к визиту `visit-past-s-arai-1216-1030` (срок 22 декабря), Дана проверяет результат в `GET /doctor/reviews`.
- «За один приезд»: Алия в «Самал» (`samal-main`), услуги `samal-lab` + `samal-ecg`, 20–23 декабря, до 11:00 → 10:00 анализ (уже есть запись `visit-s-samal-1222-1000`) и 10:30 ЭКГ, 8 400 ₸. В подтверждении передавайте `reuse_visit_ids`.
- Голос: без согласия пациента (`/patient/visits/{id}/voice/consent`) запись и черновик дают 403. Внешняя расшифровка и ИИ выключены по умолчанию (`ALLOW_EXTERNAL_MEDICAL_AI=false`); врач может прислать готовые отрывки `segments`. Публикация протокола — только отдельной кнопкой врача.
- Помощник по переписке — `POST /{role}/cases/{id}/assist`. Только подсказка: черновик вставляется в поле ответа, отправляет человек. Перевод и расшифровка требуют внешней обработки.
- Контракт меняется вместе с кодом: `tests/unit/test_openapi.py` сверяет все операции и схемы. После изменений мобильные типы — `cd mobile && npm run api`.

## Старт потоков B и C · 2026-12-12
- Стек мобильного решён (Q-03): React Native + Expo, TypeScript, `mobile/`. B начинает с B1 (1.3–1.4), затем B2 (UI 2.1–2.7).
- Роутер `app/api/routes/ai.py` подключён в `app/main.py`. C начинает с C1 (7.2, `POST /api/v1/chat`).
- Инструкции запуска, демо-учётки, моки — `team-plan.md` → «Старт B и C».
- Для установки на iPhone владельцу нужен Apple Developer Program ($99/год).

## Поток B — мобильное приложение · 2026-12-12
- 1.3 готово в `mobile/` (ветка `b/1.3-mobile-skeleton`): каркас, навигация, RU/KK, Keychain/Keystore, клиент API с 401 и офлайном. Описание — `mobile/README.md`.
- 1.4: конфиг EAS готов. Ждём `eas init` и dev-сборки на устройствах (аккаунт Expo; для iPhone — Apple Developer и регистрация UDID).
- B2 (UI 2.1–2.7) сделан: вход пациента/врача (пароль, код WhatsApp), первый вход по ИИН, выбор роли/клиники/филиала, «Сессия истекла», профиль. Первый вход и профиль ходят в мок (`x-planned`) — ждут ревью контракта и реализации от A; ответы Q-09/Q-14 могут поменять тексты 2.6.
- B3 (UI 3.1–3.11, кабинет пациента) сделан на контракте A2/A4; не прогнан на устройстве. Отмена/перенос ждут реализации cancel/reschedule у A (сейчас `x-planned`, флаги `can_*` выключены — кнопки скрыты). Нужен ответ A: перенос шлёт контекст филиала визита; `GET /visits/{id}` используется для сверки статуса отмены/переноса после обрыва (отдельного status-метода нет).
- Против живого шлюза приложение ещё не запускалось. Проверить при первой dev-сборке: вход Алии → кабинет пациента; вход Даны → выбор контекста.
- Риск: HTTP на IP ноутбука в iOS dev-сборке может упереться в ATS. Если так, нужен HTTPS-туннель для шлюза.

## Поток C — ИИ и Angime
- 2026-12-13 · C1 (7.2) заархивирован — `archive/archive-C1-7.2-chat-booking.md`, влит в `main` (PR #7). Открыт шаг 4: чат на живом MyDoc. Настройки MyDoc в `.env` заданы владельцем 2026-12-13; подтверждение записи на живом MyDoc — только с его разрешения.
- Другим потокам: **A** — правки в `live/client.py` (O-8): функция `chat` у пациентов MD, поиск окон по словам и без клиники, цена слота своего филиала, сбой MD не ломает демо-поиск; отложенные замечания — `tasks.md` → C1. **B** — контракт не менялся; вариант без цены приходит только текстом в `reply`, в `offers` его нет. **Все** — `tests/conftest.py` обнуляет ключи из `.env`; на этой машине `py -3.12 -m uv run pytest`.
- 2026-12-13 · C2 (6.1) заархивирован — `archive/archive-C2-6.1-voice-protocol.md`, ветка `c/6.1-voice-protocol` не закоммичена. Другим потокам:
  - **A** — ревью контракта (`DraftRequest.field_id`, `origin: summary`, коды голоса в `Error.code`) и `live/client.py` (`voice_*` перечитывают визит md);
  - **B** — правлены `mobile/src/doctor/{audio.ts,Recorder.tsx,ProtocolEditor.tsx,model.ts}`, i18n, `followup/stages/Stage5.tsx`; `EXPO_PUBLIC_DOCTOR_DRAFT_PATH` удалена;
  - **демо** — пациент даёт согласие в сопровождении («Согласие»), шлюз с `ALLOW_EXTERNAL_MEDICAL_AI=true`; без телефона: `PYTHONPATH=. uv run python scripts/live_voice_demo.py <wav>`.
- 2026-12-13 · C3 (6.4) заархивирован — `archive/archive-C3-6.4-intake-summary.md`, ветка `c/6.4-intake-summary` не закоммичена. Другим потокам:
  - **A:** контракт +3 операции (`GET/POST /patient/visits/{visit_id}/intake`, `GET /doctor/visits/{visit_id}/intake`) и схемы `IntakeAnswers`, `IntakeInput`, `IntakeAttachment`, `SummaryItem`, `IntakeSummary`, `Intake` — нужен PR с ревью. `MyDocClient` расширен `IntakeClient` (`intake`, `intake_files`, `intake_operation`, `save_intake`), `DemoStore.intakes`; в `live/client.py` — обёртки с `_sync_visit`. `voice._summary_safe` → `summary_safe`, `NEGATIONS` расширены. Анкета в памяти шлюза (Q-13).
  - **B:** `patient/intake.tsx` переписан на шлюз (загрузка файлов через 3.12 до отправки, ключ до ответа, 409 без потери черновика); в `doctor/chart.tsx` строки-заглушки заменены на `doctor/IntakeCard.tsx`; новые ключи i18n (`extra.*`, `doctor.intake*`, `doctor.section_*`); `Button` получил необязательный `accessibilityLabel`; `schema.ts` перегенерирован. Ошибка: 409 `state_conflict` — в enum `Error.code` её нет, проверяем `status`. Правку согласовать.
- 2026-12-13 · C4 (6.5) заархивирован — `archive/archive-C4-6.5-lab-trends.md`, ветка `c/6.5-lab-trends` не закоммичена. Для A: с `MYDOC_API_KEY` в `.env` шлюз в `live` даже при `MYDOC_USE_FAKE=true` (`factory.mode`) — поправить «Локальное демо» в `CLAUDE.md` или порядок проверки.
- C4 (6.5) — другим потокам:
  - **A:** контракт +2 операции (`analysisSeries`, `explainAnalysisSeries`), параметры `LabDateFrom/To`, схемы `LabSeriesList`, `LabSeries`, `LabPoint`, `LabUnmatched`, `ExplainRequest`, `LabExplanation`, `LabSection` — нужен PR с ревью. `MyDocClient.patient_lab_values` → `LabValues`; live `md` отдаёт `available=false` (у пациентов MD нет функции `analyses`, Q-25). Демо-МИС: `Study` получил `values` и отчёты без визита (`visit_id=None`) — они есть в `GET /patient/analyses`, `documents`, `download` и в карте врача своего филиала; новый guardrail `assessment_claims`.
  - **B:** `patient/trends.tsx` переписан на шлюз (период 90/180/365/всё, точка → `/patient/file/[id]`, флажок согласия на ИИ, несопоставимые отдельно, положение точки текстом), `patient/extra/series.ts` — только `toNumber`/`plotted`/`periodStart`; i18n: удалены `aiSample, trend, one, question, unit, metric, method, higher, lower, within, reference`, добавлены `halfYear, year, noReport, seriesUnavailable, incomparable, reason_*, inReport, explainRules, explainAi, labAiConsent*, position_*`; `schema.ts` перегенерирован. На устройстве не проверено.
- Текущий фокус C (2026-12-13): **C5 = 6.3 + 6.6 + 6.2 + 6.7**, ветка `c/6.2-6.7-plans-waitlist-family`, C5 ✅ в архиве (`archive/archive-C5-…`, не закоммичено). Следующий фокус C — коммит и PR по просьбе владельца (ревью A контракта), проверка на устройствах вместе с B, затем новая задача через `/van`. Для A и B: новые методы `GET/POST /patient/waitlist`, `DELETE /patient/waitlist/{entry_id}`, `POST /patient/waitlist/offers/{offer_id}/accept|decline`, `GET /patient/tasks/{task_id}/options` (`taskServiceOptions`), `GET /patient/family`; поля `ServiceOption.clinic` (обязательное), `RequestContext.acting_user_id`; контракт `MyDocClient.guardianships` и `care_task_options` (live наследует демо: связей нет → пустой список); заголовок `X-Patient-Id` (режим ребёнка, белый список «метод + путь», не объявлен в контракте — ревью A); демо: слот «Самал» 23.12 08:30, дети Алии Амина и Арман; настройка `WAITLIST_OFFER_TTL_MINUTES`. Вопросы Q-28, Q-29, Q-30.

## Состояние проекта при инициализации Memory Bank
- ТЗ «MyDoc-Angime-v31.docx» разобрано → `reference/tz-mydoc-angime-v31.md`; этапы и задачи — `tasks.md`.
- Код: шлюз FastAPI `app/` с ИИ-ядром, перенесённым из Angime (агент записи, guardrails, сводка), контрактом клиента MyDoc и демо-МИС; `/health`. Подробности — `tasks.md` → «Сделано вне очереди». Тесты: 75 passed.
- Git: `origin` = `Jekibakai/MedTech`, ветка `main`; волна 0 (контракт, вход, каркас, CI) запушена 2026-12-12. Дальше — ветки `a/*`, `b/*`, `c/*` и PR в `main`.
- Команды Memory Bank (`/van`, `/plan`, `/creative`, `/build`, `/reflect`, `/archive`) скопированы из Angime в `.claude/commands/`. Файлов `.cursor/rules/isolation_rules/*` нет — команды выполняются по своему тексту.
- Исходники Angime: `Angime-master.zip` у владельца; временная распакованная копия — см. `techContext.md`.

## Блокеры
- ~~Нет документации и доступа к API MyDoc (Q-01, Q-02)~~ — сняты 2026-12-13: документация на `https://api.my-doc.kz/`, тестовый токен из чата хакатона.
- До сдачи нужны действия владельца: коммит и слияние `a/live-mydoc`, репозиторий Public, деплой шлюза (O-2 пересмотреть), APK через EAS, ссылка Expo Go через `--tunnel`, форма до 23:59.

## Решения владельца, которые ждут
См. `tasks.md` → «Открытые вопросы» (Q-01…Q-13).

### Четыре сценария для жюри · 2026-12-13

[Локальный запуск и шаги показа](../docs/mydoc-demo.md). Третья демо-учётка — Мира Садыкова, кардиолог «Самала», `+77000000050` / `mira-demo`. У неё только выданные по QR документы и согласованные консультации. Данные демо-МИС сохраняются до перезапуска. Уведомление Angime показывается внутри приложения. Межклинический обмен, оплата и расписание используют демо-МИС. Для OCR на хосте нужны системные пакеты из [инструкции](../docs/digitization.md).
