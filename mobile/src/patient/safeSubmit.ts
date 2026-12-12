import { randomUUID } from 'expo-crypto';
import { useCallback, useRef, useState } from 'react';

import { ApiError, NetworkError } from '@/api/errors';
import type { components } from '@/api/schema';

/** Ответ не получен: операция могла выполниться в МИС. Повторять можно только после проверки статуса. */
export function isUncertain(error: unknown): boolean {
  return error instanceof NetworkError || (error instanceof ApiError && error.code === 'mydoc_unavailable');
}

/** Свободные альтернативы из ответа 409 slot_taken (тот же филиал); null — это не конфликт слота. */
export function alternativesOf(error: unknown): components['schemas']['Slot'][] | null {
  if (!(error instanceof ApiError) || error.code !== 'slot_taken') return null;
  return error.body?.error.alternatives ?? [];
}

function isNotFound(error: unknown): boolean {
  return error instanceof ApiError && error.code === 'not_found';
}

export type SafeOperation<T> = {
  /** Создание с ключом идемпотентности (POST). */
  create: (key: string) => Promise<T>;
  /** Статус по тому же ключу: результат — операция уже прошла, `not_found` — не дошла до МИС. */
  status: (key: string) => Promise<T>;
};

/**
 * Запись, перенос, отмена, платёж — без дублей (правило 4 CLAUDE.md):
 * один ключ на одно намерение; после обрыва сначала статус в МИС с тем же ключом,
 * и только при `not_found` — повтор исходного запроса с тем же ключом.
 */
export async function submitSafely<T>(
  operation: SafeOperation<T>,
  key: string,
  checkFirst: boolean,
): Promise<T> {
  if (checkFirst) {
    try {
      return await operation.status(key);
    } catch (error) {
      if (!isNotFound(error)) throw error;
    }
  }
  return operation.create(key);
}

/**
 * Состояние безопасной отправки для экрана. `uncertain` — прошлый ответ потерян;
 * следующее нажатие сначала спросит статус. `renewKey` — новое намерение (другой слот, другой визит).
 */
export function useSafeSubmit<T>(operation: SafeOperation<T>) {
  const key = useRef(randomUUID());
  const [uncertain, setUncertain] = useState(false);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<unknown>(null);

  const renewKey = useCallback(() => {
    key.current = randomUUID();
    setUncertain(false);
    setError(null);
  }, []);

  const submit = useCallback(async (): Promise<T | null> => {
    setPending(true);
    setError(null);
    try {
      const result = await submitSafely(operation, key.current, uncertain);
      setUncertain(false);
      return result;
    } catch (caught) {
      // Потеря ответа сохраняет ключ; любой определённый ответ сервера закрывает неопределённость.
      setUncertain(isUncertain(caught));
      setError(caught);
      return null;
    } finally {
      setPending(false);
    }
  }, [operation, uncertain]);

  return { submit, renewKey, pending, uncertain, error };
}
