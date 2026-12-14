import { randomUUID } from 'expo-crypto';

// One in-memory upload for React Native and browser fetch. No file paths in the request.
export function mediaRequest(
  field: 'photo' | 'audio',
  bytes: Uint8Array,
  type: string,
  language?: 'ru' | 'kk',
): RequestInit {
  const boundary = 'mydoc-' + randomUUID();
  const encoder = new TextEncoder();
  const lang = language
    ? '--' + boundary + '\r\nContent-Disposition: form-data; name="language"\r\n\r\n' + language + '\r\n'
    : '';
  const prefix = encoder.encode(
    lang +
      '--' +
      boundary +
      '\r\nContent-Disposition: form-data; name="' +
      field +
      '"; filename="upload"\r\nContent-Type: ' +
      type +
      '\r\n\r\n',
  );
  const suffix = encoder.encode('\r\n--' + boundary + '--\r\n');
  const payload = new Uint8Array(prefix.length + bytes.length + suffix.length);
  payload.set(prefix);
  payload.set(bytes, prefix.length);
  payload.set(suffix, prefix.length + bytes.length);
  return {
    method: 'POST',
    body: payload.buffer,
    headers: { 'Content-Type': 'multipart/form-data; boundary=' + boundary },
  };
}
