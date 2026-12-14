import { Platform } from 'react-native';
import { browserHeaders } from '@/session/browser';
import { fetch } from 'expo/fetch';
import { File } from 'expo-file-system';

import { api, unwrap } from '@/api/client';
import { toApiError } from '@/api/errors';
import type { components } from '@/api/schema';
import { API_URL } from '@/config';
import { currentLanguage } from '@/i18n';
import { getContext, getTokens } from '@/session/store';

import { type Doctor, readProtocol } from './data';
import { parseDraft, type Template } from './model';

export type Consent = components['schemas']['ConsentState'];
export type Step = 'upload' | 'draft';

// The patient gives consent in their own app; the gateway checks it on every call.
export function readConsent(d: Doctor, visit_id: string) {
  return unwrap(api.GET('/api/v1/doctor/visits/{visit_id}/voice/consent', {
    params: { header: d.header, path: { visit_id } },
  }));
}

// Whisper and the draft are external processing: both consents are required.
export const canTranscribe = (c: Consent) => !!(c.recording && c.transcript && c.external);

/**
 * Recording → gateway (stored under the patient's consent) → Whisper + template draft.
 * Both calls are idempotent: a retry after a lost response reuses the same keys and the
 * gateway returns the stored result without transcribing again.
 */
export async function requestDraft(d: Doctor, input: {
  visitId: string; template: Template; target?: string;
  uri: string; key: string; signal: AbortSignal; onStep: (step: Step) => void;
}) {
  const context = getContext();
  if (context?.role !== 'doctor' || context.clinicId !== d.place.clinicId ||
      context.branchId !== d.place.branchId) throw Error('session_changed');
  // Recheck access via the normal client, including token renewal after long recordings.
  await readProtocol(d, input.visitId);
  const token = getTokens()?.access_token;
  if ((!token && !browserHeaders['X-Web-Context']) || context !== getContext() || input.signal.aborted) throw Error('session_changed');
  input.onStep('upload');
  const visit = encodeURIComponent(input.visitId);
  const web=Platform.OS==='web';
  const audio=web?await (await globalThis.fetch(input.uri)).arrayBuffer():await new File(input.uri).bytes();
  if(!audio.byteLength||getContext()!==context)throw Error('missing_audio');
  const response = await (web?globalThis.fetch:fetch)(`${API_URL.replace(/\/+$/, '')}/api/v1/doctor/visits/${visit}/voice`, {
    method: 'POST', body: audio, signal: input.signal, redirect: 'error',
    headers: {
      ...d.header, ...(token?{Authorization:'Bearer '+token}:browserHeaders), 'Idempotency-Key': input.key,
      'Content-Type': 'application/octet-stream',
    },
  });
  const receipt: unknown = await response.json();
  if (!response.ok) throw toApiError(response.status, receipt);
  if (!receipt || typeof receipt !== 'object' || !('audio_id' in receipt) ||
      typeof receipt.audio_id !== 'string') throw Error('invalid_receipt');
  if (getContext() !== context || input.signal.aborted) throw Error('session_changed');
  input.onStep('draft');
  const draft = await unwrap(api.POST('/api/v1/doctor/visits/{visit_id}/voice/draft', {
    params: { header: { ...d.header, 'Idempotency-Key': `${input.key}-draft` }, path: { visit_id: input.visitId } },
    body: {
      audio_id: receipt.audio_id, template_id: input.template.id, language: currentLanguage(),
      use_ai: !input.target, field_id: input.target ?? null,
    },
    signal: input.signal,
  }));
  if (getContext() !== context || input.signal.aborted) throw Error('session_changed');
  return parseDraft(draft, input.template, input.target);
}
