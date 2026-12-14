import { browserHeaders } from '@/session/browser';
import createClient from 'openapi-fetch';

import { API_URL, LIVE_PATH_PREFIXES, MOCK_API_URL, PLANNED_PATH_PATTERNS } from '@/config';
import { endSession, getContext, getSession, getTokens, saveTokens } from '@/session/store';

import { NetworkError, toApiError } from './errors';
import type { paths } from './schema';

const BASE_URL = API_URL.replace(/\/+$/, '');
const MOCK_URL = MOCK_API_URL?.replace(/\/+$/, '') ?? null;
const AUTH_PREFIX = '/api/v1/auth/';
/** Список детей — только от своего имени: с X-Patient-Id сервер отвечает 403. */
const FAMILY_PATH = '/api/v1/patient/family';

async function send(request: Request): Promise<Response> {
  try {
    return await fetch(request);
  } catch (error) {
    throw new NetworkError(error);
  }
}

/** Ещё не реализованные в шлюзе методы уходят в мок, если он задан (см. config.ts). */
async function route(request: Request, path: string): Promise<Request> {
  const pathname = path.split('?')[0];
  const planned = PLANNED_PATH_PATTERNS.some((pattern) => pattern.test(pathname));
  const live = LIVE_PATH_PREFIXES.some((prefix) => path.startsWith(prefix));
  if (!MOCK_URL || (live && !planned)) return request;
  // Тело переносим явно: полифил fetch в React Native не копирует его из Request в init.
  const hasBody = request.method !== 'GET' && request.method !== 'HEAD';
  return new Request(MOCK_URL + path, {
    method: request.method,
    headers: request.headers,
    body: hasBody ? await request.text() : undefined,
  });
}

/**
 * Bearer и контекст роли/клиники/филиала; возвращает токен, с которым ушёл запрос.
 * Явно переданный контекст (например, бонусы другой клиники пациента) не перезаписывается —
 * права на него всё равно проверяет сервер.
 */
function authorize(request: Request, path: string): string | null {
  const accessToken = getTokens()?.access_token ?? null;
  for(const [key,value] of Object.entries(browserHeaders))request.headers.set(key,value);
  if (accessToken) request.headers.set('Authorization', `Bearer ${accessToken}`);
  const context = getContext();
  if (context && !path.startsWith(AUTH_PREFIX) && !request.headers.has('X-Clinic-Id')) {
    request.headers.set('X-Role', context.role);
    request.headers.set('X-Clinic-Id', context.clinicId);
    request.headers.set('X-Branch-Id', context.branchId);
  }
  // Открыт профиль ребёнка — все запросы кабинета идут от его имени (кроме входа и списка семьи).
  // Явно переданный X-Patient-Id (проверка при смене профиля) не перезаписываем.
  const child = context?.child;
  const pathname = path.split('?')[0];
  if (child && !path.startsWith(AUTH_PREFIX) && pathname !== FAMILY_PATH && !request.headers.has('X-Patient-Id')) {
    request.headers.set('X-Patient-Id', child.id);
  }
  return accessToken;
}

async function errorCode(response: Response): Promise<string | undefined> {
  try {
    return toApiError(response.status, await response.clone().json()).code;
  } catch {
    return undefined;
  }
}

let refreshing: Promise<boolean> | null = null;

/**
 * Одно обновление пары на все параллельные 401. Сетевой сбой пробрасывается (NetworkError)
 * и сессию не завершает; отказ сервера — завершает.
 */
function refreshTokens(): Promise<boolean> {
  refreshing ??= (async () => {
    const refreshToken = getTokens()?.refresh_token;
    if (!refreshToken) return false;
    const response = await send(
      new Request(`${BASE_URL}${AUTH_PREFIX}refresh`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ refresh_token: refreshToken }),
      }),
    );
    if (!response.ok) return false;
    await saveTokens(await response.json());
    return true;
  })().finally(() => {
    refreshing = null;
  });
  return refreshing;
}

/**
 * Транспорт шлюза: заголовки, перехват 401 session_expired (одно обновление и один повтор),
 * NetworkError при потере сети. Повтор после 401 безопасен — сервер отклонил запрос до выполнения.
 */
async function gatewayFetch(input: Request): Promise<Response> {
  const path = input.url.slice(BASE_URL.length);
  const request = await route(input, path);
  const retry = request.clone();

  const usedToken = authorize(request, path);
  const response = await send(request);
  if(response.status===401&&browserHeaders['X-Web-Context'])location.replace('/login');
  if (response.status !== 401 || path.startsWith(AUTH_PREFIX) || !usedToken) return response;
  if ((await errorCode(response)) !== 'session_expired') return response;

  // Пока запрос шёл, пару уже обновил другой запрос — просто повторяем.
  const renewed = getTokens()?.access_token !== usedToken || (await refreshTokens());
  if (!renewed) {
    if (getSession().status === 'signedIn') await endSession(true);
    return response;
  }
  authorize(retry, path);
  return send(retry);
}

/**
 * Нетипизированный запрос через тот же транспорт (токены, контекст, обновление пары).
 * Нужен экранам сопровождения из src/followup, у которых свой клиент с ключами идемпотентности.
 */
export function gatewayRequest(path: string, init?: RequestInit): Promise<Response> {
  return gatewayFetch(new Request(BASE_URL + path, init));
}

/** Типизированный клиент шлюза: пути, параметры и ответы — из docs/api/openapi.yaml. */
export const api = createClient<paths>({ baseUrl: BASE_URL, fetch: gatewayFetch });

/** Данные успешного ответа или ApiError с кодом из контракта — удобно для react-query. */
export async function unwrap<T>(
  call: Promise<{ data?: T; error?: unknown; response: Response }>,
): Promise<T> {
  const { data, error, response } = await call;
  if (error !== undefined || !response.ok) throw toApiError(response.status, error);
  return data as T;
}
