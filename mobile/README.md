# MyDoc — мобильное приложение (поток B)

React Native + Expo SDK 58, TypeScript, Expo Router. Один код для iOS и Android.

**Для жюри** — [сценарий показа, тестовые учётки, отличия платформ и ограничения](DEMO.md).
Push (5.4) и видеоконсультаций (4.9) нет. В деморежиме чат поддерживает два примера RU/KZ без ИИ.

## Структура

```
src/
  app/                  маршруты Expo Router (каждый файл — экран)
    _layout.tsx         корень: провайдеры, защищённые ветки (Stack.Protected)
    index.tsx           направляет по состоянию сессии
    login.tsx           вход по паролю, экран запроса кода
    select-context.tsx  роль → клиника → филиал
    patient/            вкладки пациента: Главная, Запись, Медкарта, Лечение, Профиль
    doctor/             вкладки врача: Сегодня, Расписание, Пациенты, Профиль
  api/
    schema.ts           типы из docs/api/openapi.yaml (генерируются, не править руками)
    client.ts           типизированный клиент шлюза: Bearer, X-Role/X-Clinic-Id/X-Branch-Id, 401 → refresh
    errors.ts           ApiError (коды контракта) и NetworkError (нет связи)
    queryClient.ts      react-query: пауза без сети, мутации без автоповтора
  session/
    secure.ts           Keychain / Keystore (expo-secure-store)
    store.ts            сессия, контекст, сброс кэша при смене контекста и выходе
    actions.ts          старт приложения, вход, выход
  i18n/                 ru.ts (эталон ключей), kk.ts, переключение языка
  ui/                   тема MyDoc, базовые компоненты, нижнее меню
  config.ts             EXPO_PUBLIC_API_URL, EXPO_PUBLIC_MOCK_API_URL
```

## Правила

- Токены, права и выбранный контекст хранятся только в Keychain/Keystore (`WHEN_UNLOCKED_THIS_DEVICE_ONLY`), не в AsyncStorage.
- При смене роли, клиники или филиала и при выходе кэш запросов очищается, и данные загружаются заново. Права проверяет сервер.
- Запись, перенос, платёж и протокол отправляются мутациями без автоповтора. После обрыва связи сначала проверяется статус операции в МИС, затем выполняется повтор с тем же `Idempotency-Key`.
- В `EXPO_PUBLIC_*` можно класть только адреса. Значения встраиваются в сборку, поэтому ключи там недопустимы.
- Тексты интерфейса добавляются в `ru.ts` и `kk.ts`. Если в `kk.ts` нет ключа, TypeScript выдаёт ошибку.

## Локальный стенд

Проверено с Node.js 24, npm, Python 3.12 и uv. Для шлюза нужна полная копия репозитория, включая `main.py` и `uv.lock`. Архив мобильного приложения содержит клиент. Если шлюз уже работает, второй экземпляр не запускайте.

В первом терминале из корня репозитория на Windows выполните следующие команды. В примере используется IP компьютера на момент сборки. Проверьте его командой `ipconfig`. Телефоны и компьютер должны быть в одной доверенной сети без изоляции клиентов.

```powershell
$env:MYDOC_USE_FAKE = "true"
uv run --frozen --with tzdata python -X utf8 -m uvicorn main:app --host 192.168.1.111 --port 18482
```

Откройте с телефона `http://192.168.1.111:18482/health`. Ожидается `{"status":"ok","mydoc":"fake"}`. На Windows пакет tzdata нужен для Asia/Almaty. На macOS и Linux можно использовать `MYDOC_USE_FAKE=true uv run --frozen --with tzdata uvicorn main:app --host 192.168.1.111 --port 18482`. Для остановки нажмите Ctrl+C. Данные вымышленные, HTTP не шифруется. Не используйте персональные данные, реальные пароли или публичную сеть.

### Запуск с исходниками

Во втором терминале из каталога `mobile` выполните следующие команды. Установите на телефон [Expo Go, совместимый с SDK 58](https://expo.dev/go). На физическом iPhone доступная в App Store версия должна поддерживать этот SDK.

```powershell
npm ci
npm run check
npx expo-doctor
$env:EXPO_PUBLIC_API_URL = "http://192.168.1.111:18482"
$env:EXPO_PUBLIC_PATIENT_DEMO = "1"
$env:REACT_NATIVE_PACKAGER_HOSTNAME = "192.168.1.111"
npm run start:go
```

Откройте QR-код через камеру iPhone или Expo Go на Android. Подтвердите доступ к локальной сети. При нескольких сетевых адаптерах проверьте IP в QR-коде и доступ к порту Metro (обычно 8081). Для приложений, собранных как development client, используйте `npm start`. Установленному автономному APK Metro не нужен.

Вместо переменных терминала можно скопировать `.env.example` в `.env.local` в каталоге приложения и вписать свой IP и порт. Оставьте пустым `EXPO_PUBLIC_MOCK_API_URL`. Для телефонов не подходит 127.0.0.1. При изменении адреса перезапустите Metro или пересоберите APK.

### Автономный локальный Android APK

В отдельной чистой копии клиента без каталога android, после `npm ci`, задайте `JAVA_HOME` и `ANDROID_HOME`. Нужны Android SDK 37, Build Tools 37.0.0, platform-tools, NDK 27.1.12297006 и CMake. Следующий пример предназначен для телефона ARM64.

```powershell
$env:EXPO_PUBLIC_API_URL = "http://192.168.1.111:18482"
$env:EXPO_PUBLIC_PATIENT_DEMO = "1"
$env:MYDOC_LOCAL_ANDROID = "1"
$env:NODE_ENV = "production"
npx expo prebuild --platform android --no-install
Set-Location android
.\gradlew.bat :app:assembleRelease -PreactNativeArchitectures=arm64-v8a
```

Результат находится в `android/app/build/outputs/apk/release/app-release.apk`. Используется тестовая подпись шаблона Expo. Установите APK на демоустройство, например через `adb install -r app/build/outputs/apk/release/app-release.apk`. Флаг `MYDOC_LOCAL_ANDROID` при генерации разрешает HTTP только для указанного частного IPv4. Используйте выделенную копию и отдельный терминал, чтобы эта конфигурация не попала в другие сборки.

### Проверка без устройств

```bash
npm run check
npx expo-doctor
npx expo export --platform ios --platform android --output-dir dist/check
```

`check` запускает `tsc --noEmit`, `expo lint` и тесты Node. Экспорт создаёт бандлы Hermes и ресурсы. Для установки на устройства всё равно нужны APK и подписанная IPA либо совместимый Expo Go.

### Методы, которых ещё нет в шлюзе (`x-planned`)

```bash
npx @stoplight/prism-cli mock ../docs/api/openapi.yaml -h 0.0.0.0 -p 4010
# .env.local: EXPO_PUBLIC_MOCK_API_URL=http://<IP>:4010
```

Вход и контекст всегда идут в шлюз. Остальные пути при заданном моке уходят в Prism. Когда поток A реализует метод, его префикс добавляется в `LIVE_PATH_PREFIXES` (`src/config.ts`). Экраны при этом переписывать не нужно.

### После изменения контракта

```bash
npm run gen:api && npm run typecheck
```

## Облачный preview при наличии доступа

Для текущего локального стенда облако не требуется. Для [внутренней раздачи](https://docs.expo.dev/build/internal-distribution/) запускайте EAS из `mobile/` в полной копии репозитория. Сборка использует и `web/src/` для общих форм клиники. Нужны аккаунт Expo с доступной [бесплатной квотой](https://docs.expo.dev/billing/faq/), HTTPS-шлюз с доверенным сертификатом и, для iPhone, Apple Developer и UDID устройства. Не переходите на платный тариф. В профиле preview включены демонстрационные сценарии, используйте только вымышленные данные.

Войдите через `npx eas-cli@latest login` в привязанный проект и проверьте тариф и остаток в Billing → Usage. В [окружении preview](https://docs.expo.dev/eas/environment-variables/usage/) задайте публичную переменную `EXPO_PUBLIC_API_URL` с HTTPS-адресом без пути. Удалите переменную мока. Для iPhone заранее выполните `npx eas-cli@latest device:create` и включите устройство в профиль подписи. Запуск — `npm run build:preview:android` и `npm run build:preview:ios`. Скачайте APK и ad hoc IPA со страниц сборок и пройдите [сценарий](DEMO.md) на каждом устройстве. Профиль development-simulator предназначен только для симулятора на Mac.

### Android Preview 1.1.0

Тестовая сборка ARM64 использует пакет `kz.mydoc.app.preview`. Её можно установить рядом с обычным MyDoc. В профиле виден номер версии. При включённых `WEB_DEMO=true` на совместимом шлюзе и `EXPO_PUBLIC_PATIENT_DEMO=1` в сборке на экране входа доступны карточки пяти ролей и выбор пациента. Для пароля и кода врача переключитесь на «По паролю». Для тестов используйте только вымышленные профили клиники «Арай».

- Сборка Android preview проверяет адрес HTTPS, собирает приложение и проверяет подпись APK. Тестовый ключ создаётся заново для каждого запуска. Перед установкой следующего тестового APK может потребоваться удалить прежний MyDoc Preview. Обычный MyDoc удалять не нужно.
- Для полного сценария сервер должен предоставлять `support.clinic_api` в `GET /api/v1/web/session`. На старом сервере приложение показывает сообщение с кнопкой повторной проверки. Демо-аккаунты регистратора, руководителя и помощника доступны при `WEB_DEMO=true`.
- Обновление Android не публикует сервер. Разворачивайте шлюз из той же ветки с обоими веб-клиентами. Инструкции в `docs/web.md` в корне проекта.

## Push

1. На шлюзе задайте `PUSH_ENABLED=true`. Если в Expo включена защита push, задайте `EXPO_ACCESS_TOKEN` только на сервере.
2. Для Android зарегистрируйте в Firebase приложение `kz.mydoc.app`. Добавьте клиентский `google-services.json` как файловую переменную EAS `GOOGLE_SERVICES_JSON`. В EAS Credentials для этого приложения загрузите [серверный ключ FCM v1](https://docs.expo.dev/push-notifications/fcm-credentials/). Не помещайте серверный ключ в приложение.
3. Для отдельной сборки из GitHub Actions зарегистрируйте `kz.mydoc.app.preview` в том же проекте Firebase, привяжите FCM v1 в EAS для этого пакета и сохраните клиентский JSON целиком в секрете Actions `GOOGLE_SERVICES_JSON_PREVIEW`. При несовпадении пакета сборка остановится. Без файла APK собирается без push.
4. Для iPhone подключите [ключ APNs и профиль подписи](https://docs.expo.dev/push-notifications/push-notifications-setup/) для `kz.mydoc.app` в EAS. Соберите новые версии через `npm run build:preview:android` и `npm run build:preview:ios`. На Android удалённые push в Expo Go недоступны.
5. На тестовом устройстве войдите в вымышленный профиль. В выбранном филиале откройте «Профиль» → «Уведомления филиала» → Push и разрешите уведомления. Создайте запись в демо-клинике, проверьте баннер при открытом приложении и при свёрнутом. Для одного события приходит одно нейтральное сообщение. При переключении на WhatsApp или отключении канала push прекращаются.

Подписка действует на время сессии и теряется при перезапуске шлюза. Сервер проверяет события каждые 30 секунд, а квитанции Expo через 15 минут. При `DeviceNotRegistered` он отключает токен. Квитанция подтверждает результат передачи в FCM или APNs, прочтение проверяется на самом телефоне.
