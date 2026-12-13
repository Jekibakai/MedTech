import type { components } from '@/api/schema';

type Schema = components['schemas'];
export type Appointment = Schema['Appointment'];
export type Chart = Schema['PatientChart'];
export type Document = Schema['Document'];
export type Protocol = Schema['Protocol'];
export type Template = Schema['ProtocolTemplate'];
export type Fields = Schema['ProtocolInput']['fields'];
export type Images = Schema['SignatureInput'];

export function missingFields(template: Template, fields: Fields) {
  return template.fields.filter(f => f.required && !fields[f.id]?.trim()).map(f => f.id);
}

// Only the selected template defines writable keys. Never replace the doctor's text.
export function applyDraft(template: Template, current: Fields, draft: Fields, target?: string): Fields {
  return Object.fromEntries(template.fields.map(({ id }) => {
    const previous = current[id] ?? '';
    const value = draft[id]?.trim();
    if (target) return [id, target === id && value ? [previous, value].filter(Boolean).join('\n') : previous];
    return [id, previous.trim() ? previous : value ?? ''];
  }));
}

export function sameContent(a: Protocol['content'], b: Protocol['content']) {
  return a.template_id === b.template_id &&
    [...Object.keys(a.fields), ...Object.keys(b.fields)].every(id => (a.fields[id] ?? '') === (b.fields[id] ?? ''));
}

export function parseDraft(data: unknown, template: Template, target?: string): Fields {
  if (!data || typeof data !== 'object' || !('fields' in data) || !data.fields ||
      typeof data.fields !== 'object' || Array.isArray(data.fields) ||
      ('template_id' in data && data.template_id !== template.id)) throw Error('invalid_draft');
  const entries = Object.entries(data.fields);
  if (entries.some(([id, value]) => !template.fields.some(f => f.id === id) ||
      (value !== null && typeof value !== 'string'))) throw Error('invalid_field');
  const fields: Fields = Object.fromEntries(entries.map(([id, value]) => [id, value ?? '']));
  if (target && !fields[target]?.trim()) throw Error('empty_dictation');
  return fields;
}

export function isPng(bytes: Uint8Array) {
  return bytes.length <= 1024 * 1024 &&
    [137, 80, 78, 71, 13, 10, 26, 10].every((n, i) => bytes[i] === n);
}
