import type { components } from './schema';

export type ApiErrorCode = components['schemas']['Error']['error']['code'];

/** Ответ не получен: нет сети или шлюз недоступен. Статус операции неизвестен. */
export class NetworkError extends Error {
  constructor(cause?: unknown) {
    super('network_unavailable', { cause });
    this.name = 'NetworkError';
  }
}

/** Шлюз ответил ошибкой по контракту (`Error` в docs/api/openapi.yaml). */
export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: ApiErrorCode | 'unknown',
    message: string,
    readonly body?: components['schemas']['Error'],
  ) {
    super(message);
    this.name = 'ApiError';
  }
}

function isErrorBody(value: unknown): value is components['schemas']['Error'] {
  return (
    typeof value === 'object' &&
    value !== null &&
    'error' in value &&
    typeof (value as { error: unknown }).error === 'object'
  );
}

export function toApiError(status: number, body: unknown): ApiError {
  if (isErrorBody(body)) return new ApiError(status, body.error.code, body.error.message, body);
  return new ApiError(status, 'unknown', `HTTP ${status}`);
}
