import { Directory, File, Paths } from 'expo-file-system';
import * as Sharing from 'expo-sharing';

import { api, unwrap } from '@/api/client';
import type { SelectedContext } from '@/session/store';

import { contextHeaders } from './data';

/**
 * Файлы МИС открываются на устройстве только во временной папке: хранилище — MyDoc.
 * Перед каждым скачиванием и при выходе папка очищается, чтобы медданные не копились.
 */
const DOWNLOADS = new Directory(Paths.cache, 'mydoc-files');

export function clearDownloads(): void {
  if (DOWNLOADS.exists) DOWNLOADS.delete();
}

/** Имя из Content-Disposition (filename* по RFC 6266, иначе filename), без символов пути. */
export function fileNameFrom(disposition: string | null, fallback: string): string {
  const extended = disposition && /filename\*=UTF-8''([^;]+)/i.exec(disposition);
  const plain = disposition && /filename="?([^";]+)"?/i.exec(disposition);
  let name = fallback;
  try {
    if (extended) name = decodeURIComponent(extended[1]);
    else if (plain) name = plain[1];
  } catch {
    // Испорченное имя — остаётся запасное.
  }
  return name.replace(/[/\\:*?"<>|]+/g, '_').trim() || fallback;
}

export type LocalFile = { uri: string; name: string; mediaType: string; file: File };

/** Скачивает документ через шлюз (права проверяет сервер) и кладёт во временную папку. */
export async function downloadDocument(
  context: SelectedContext,
  documentId: string,
  mediaType: string,
): Promise<LocalFile> {
  let disposition: string | null = null;
  const bytes = await unwrap(
    api
      .GET('/api/v1/patient/documents/{document_id}/download', {
        params: { header: contextHeaders(context), path: { document_id: documentId } },
        parseAs: 'arrayBuffer',
      })
      .then((result) => {
        disposition = result.response.headers.get('Content-Disposition');
        return result;
      }),
  );
  clearDownloads();
  DOWNLOADS.create({ intermediates: true, idempotent: true });
  const name = fileNameFrom(disposition, documentId);
  const file = new File(DOWNLOADS, name);
  file.create({ overwrite: true });
  await file.write(new Uint8Array(bytes as ArrayBuffer));
  return { uri: file.uri, name, mediaType, file };
}

/** Системное окно «Открыть в… / Сохранить в Файлы / Поделиться». */
export async function shareFile(local: LocalFile, title: string): Promise<boolean> {
  if (!(await Sharing.isAvailableAsync())) return false;
  await Sharing.shareAsync(local.uri, { mimeType: local.mediaType, dialogTitle: title });
  return true;
}
