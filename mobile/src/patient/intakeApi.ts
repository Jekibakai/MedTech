import { useQuery } from '@tanstack/react-query';
import { getDocumentAsync } from 'expo-document-picker';
import { randomUUID } from 'expo-crypto';
import { File as DeviceFile } from 'expo-file-system';
import { Platform } from 'react-native';

import { api, gatewayRequest, unwrap } from '@/api/client';
import { ApiError, NetworkError, toApiError } from '@/api/errors';
import type { components } from '@/api/schema';

import type { Scope } from './data';
import type { Intake, IntakeInput } from './intakeForm';

type Doc = components['schemas']['Document'];
const LIMIT = 10 * 1024 * 1024;

export function intakeKey(p: Scope, visitId: string) {
  return ['patient', p.scope, 'intake', visitId];
}

export function fetchIntake(p: Scope, visitId: string): Promise<Intake> {
  return unwrap(api.GET('/api/v1/patient/visits/{visit_id}/intake', {
    params: { header: p.headers, path: { visit_id: visitId } },
  }));
}

export function useIntake(p: Scope, visitId: string) {
  return useQuery({
    queryKey: intakeKey(p, visitId),
    queryFn: () => fetchIntake(p, visitId),
    // Форма строится один раз из ответа; фоновое обновление не должно сбивать ввод.
    staleTime: Infinity,
    refetchOnWindowFocus: false,
    retry: (count, error) => !(error instanceof ApiError && error.status < 500) && count < 2,
  });
}

/** Отправка анкеты. Повтор после обрыва — тот же ключ: шлюз вернёт сохранённый ответ. */
export function submitIntake(p: Scope, visitId: string, body: IntakeInput, key: string): Promise<Intake> {
  return unwrap(api.POST('/api/v1/patient/visits/{visit_id}/intake', {
    params: { header: { ...p.headers, 'Idempotency-Key': key }, path: { visit_id: visitId } },
    body,
  }));
}

export type PickedFile = { key: string; name: string; uri: string; size?: number; file?: File };

/** Выбор PDF/фото; копия во временной папке нужна, чтобы прочитать content:// на Android. */
export async function pickFiles(): Promise<PickedFile[]> {
  const result = await getDocumentAsync({
    type: ['application/pdf', 'image/jpeg', 'image/png', 'image/heic', 'image/heif'],
    copyToCacheDirectory: true,
    multiple: true,
  });
  if (result.canceled) return [];
  return result.assets.map((a) => ({ key: randomUUID(), name: a.name, uri: a.uri, size: a.size, file: a.file }));
}

async function bytesOf(picked: PickedFile): Promise<Uint8Array> {
  if (picked.size != null && picked.size > LIMIT) throw new ApiError(413, 'unknown', 'file_too_large');
  const bytes = Platform.OS === 'web' && picked.file
    ? new Uint8Array(await picked.file.arrayBuffer())
    : await new DeviceFile(picked.uri).bytes();
  if (!bytes.length) throw new ApiError(415, 'unknown', 'empty_file');
  if (bytes.length > LIMIT) throw new ApiError(413, 'unknown', 'file_too_large');
  return bytes;
}

function isDoc(body: unknown): body is Doc {
  return typeof body === 'object' && body !== null && typeof (body as { id?: unknown }).id === 'string';
}

async function readJson(response: Response): Promise<Doc> {
  const body: unknown = await response.json().catch(() => null);
  if (!response.ok) throw toApiError(response.status, body);
  // 200 с непонятным телом — исход неизвестен: дальше проверка статуса по ключу.
  if (!isDoc(body)) throw new NetworkError(new Error('unexpected upload response'));
  return body;
}

/** Файл не подходит (размер, тип, пустой) — повтор с теми же байтами не поможет. */
export function isFinalUploadError(error: unknown): boolean {
  return error instanceof ApiError && (error.status === 413 || error.status === 415 || error.status === 422);
}

/**
 * Загрузка файла в МИС с ключом идемпотентности (3.12). Ответ потерян или 503 —
 * сначала статус по ключу: 200 — файл уже принят, 404 — повтор с теми же байтами и ключом.
 */
export async function uploadFile(p: Scope, picked: PickedFile): Promise<Doc> {
  const bytes = await bytesOf(picked);
  const headers = { ...p.headers, 'Idempotency-Key': picked.key };
  const post = async () => readJson(await gatewayRequest('/api/v1/patient/uploads', {
    method: 'POST',
    headers: { ...headers, 'Content-Type': 'application/octet-stream' },
    // Как в followup/http.ts: в TS 6 Uint8Array<ArrayBufferLike> не сужается до BodyInit.
    body: bytes as BodyInit,
  }));
  try {
    return await post();
  } catch (error) {
    const uncertain = error instanceof NetworkError
      || (error instanceof ApiError && error.code === 'mydoc_unavailable');
    if (!uncertain) throw error;
    try {
      return await readJson(await gatewayRequest('/api/v1/patient/uploads/status', { headers }));
    } catch (status) {
      if (status instanceof ApiError && status.status === 404 && status.code === 'not_found') return post();
      throw status;
    }
  }
}
