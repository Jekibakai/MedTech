/**
 * Адреса шлюза. Значения EXPO_PUBLIC_* встраиваются в сборку, поэтому здесь только URL, никаких ключей.
 * Для телефона в одной Wi-Fi сети с ноутбуком: EXPO_PUBLIC_API_URL=http://<IP ноутбука>:8000
 */
export const API_URL =
  // Веб-превью на ПК: тот же origin, Metro проксирует /api и /health на шлюз (metro.config.js) — без CORS.
  process.env.EXPO_OS === 'web'
    ? globalThis.location.origin
    : (process.env.EXPO_PUBLIC_API_URL ?? 'http://127.0.0.1:8000');

/**
 * Мок для методов, которые шлюз ещё не реализовал (x-planned в docs/api/openapi.yaml),
 * например `npx @stoplight/prism-cli mock ../docs/api/openapi.yaml -h 0.0.0.0 -p 4010`.
 * Пусто — все запросы идут в шлюз.
 */
export const MOCK_API_URL = process.env.EXPO_PUBLIC_MOCK_API_URL || null;

/** Сценарии B5 без серверного контракта. В релизной сборке — только при явном включении. */
export const PATIENT_DEMO = process.env.EXPO_PUBLIC_PATIENT_DEMO === '1' ||
  (__DEV__ && process.env.EXPO_PUBLIC_PATIENT_DEMO !== '0');

/**
 * Префиксы путей, которые уже работают в шлюзе. Всё остальное при заданном MOCK_API_URL уходит в мок.
 * Когда поток A снимает x-planned с метода — добавить его префикс сюда.
 * `/api/v1/auth/patient/first-login` пока x-planned, поэтому `/api/v1/auth/` перечислен по методам.
 */
export const LIVE_PATH_PREFIXES = [
  '/api/v1/auth/patient/login',
  '/api/v1/auth/doctor/',
  '/api/v1/auth/refresh',
  '/api/v1/auth/logout',
  '/api/v1/context',
  '/api/v1/chat',
  '/api/v1/doctor/',
  '/api/v1/patient/',
  '/health',
];

/** Исключения внутри живых префиксов: эти методы ещё x-planned и при заданном MOCK_API_URL идут в мок. */
export const PLANNED_PATH_PATTERNS = [/^\/api\/v1\/patient\/visits\/[^/]+\/cancel$/];
