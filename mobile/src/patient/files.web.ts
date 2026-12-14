import { api, unwrap } from '@/api/client';
import { getContext, type SelectedContext } from '@/session/store';
import { contextHeaders } from './data';
import { fileNameFrom } from './filename';
export { fileNameFrom } from './filename';

const urls = new Set<string>();
function remove(uri: string) {
  URL.revokeObjectURL(uri);
  urls.delete(uri);
}
export function clearDownloads() {
  urls.forEach(remove);
}
export async function downloadDocument(context: SelectedContext, id: string, mediaType: string) {
  const result = await api.GET('/api/v1/patient/documents/{document_id}/download', {
    params: { header: contextHeaders(context), path: { document_id: id } },
    parseAs: 'arrayBuffer',
  });
  const bytes = await unwrap(Promise.resolve(result));
  if (context !== getContext()) throw Error('session_changed');
  const name = fileNameFrom(result.response.headers.get('Content-Disposition'), id);
  const blob = new Blob([bytes as ArrayBuffer], {
    type: /^image\/(png|jpeg|webp)$/.test(mediaType) ? mediaType : 'application/octet-stream',
  });
  const uri = URL.createObjectURL(blob);
  urls.add(uri);
  return {
    uri,
    name,
    mediaType,
    file: {
      text: () => blob.text(),
      get exists() {
        return urls.has(uri);
      },
      delete: () => remove(uri),
    },
  };
}
export async function shareFile({ uri, name }: { uri: string; name: string }) {
  if (!urls.has(uri)) return false;
  const a = document.createElement('a');
  a.href = uri;
  a.download = name;
  a.click();
  return true;
}
