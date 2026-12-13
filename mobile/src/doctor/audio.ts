import { fetch } from 'expo/fetch';
import { File } from 'expo-file-system';

import { toApiError } from '@/api/errors';
import { API_URL } from '@/config';
import { currentLanguage } from '@/i18n';
import { getContext, getTokens } from '@/session/store';

import { type Doctor, readProtocol } from './data';
import { parseDraft, type Template } from './model';

// C2 is absent from OpenAPI. Allow only an explicitly configured path on the MyDoc gateway.
const path = process.env.EXPO_PUBLIC_DOCTOR_DRAFT_PATH ?? '';
export const canUpload = /^\/api\/v1\/[a-zA-Z0-9_-]+(?:\/[a-zA-Z0-9_-]+)*$/.test(path);

export async function uploadAudio(d: Doctor, input: {
  visitId: string; template: Template; target?: string; consent: boolean;
  uri: string; key: string; signal: AbortSignal;
}) {
  const context = getContext();
  if (!input.consent || !canUpload || context?.role !== 'doctor' ||
      context.clinicId !== d.place.clinicId || context.branchId !== d.place.branchId) {
    throw Error('audio_disabled');
  }
  // Recheck access via the normal client, including token renewal after long recordings.
  await readProtocol(d, input.visitId);
  const token = getTokens()?.access_token;
  if (!token || context !== getContext() || input.signal.aborted) throw Error('session_changed');
  const form = new FormData();
  form.append('audio', new File(input.uri));
  form.append('visit_id', input.visitId);
  form.append('template_id', input.template.id);
  form.append('language', currentLanguage());
  form.append('consent', 'true');
  if (input.target) form.append('field_id', input.target);
  const response = await fetch(API_URL.replace(/\/+$/, '') + path, {
    method: 'POST', body: form, signal: input.signal, redirect: 'error',
    headers: { ...d.header, Authorization: 'Bearer ' + token, 'Idempotency-Key': input.key },
  });
  const body: unknown = await response.json();
  if (!response.ok) throw toApiError(response.status, body);
  if (getContext() !== context || input.signal.aborted) throw Error('session_changed');
  return parseDraft(body, input.template, input.target);
}
