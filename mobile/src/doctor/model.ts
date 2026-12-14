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

export type Origin = Schema['DraftField']['origin'] & string;
export type Source = { start: number; end: number; text: string };
// How each field got its text: shown to the doctor until they edit the field.
export type Mark = { origin: Origin; sources: Source[] };
export type Marks = Record<string, Mark>;
export type Draft = { values: Fields; marks: Marks };

const ORIGINS: readonly string[] = ['missing', 'transcript', 'summary', 'conflict', 'doctor'];

function isSource(s: unknown): s is Source {
  return !!s && typeof s === 'object' && 'start' in s && 'end' in s && 'text' in s &&
    typeof s.start === 'number' && typeof s.end === 'number' && typeof s.text === 'string';
}

// Server Draft: fields[] with value, origin and timed sources. Unknown fields or templates are rejected.
export function parseDraft(data: unknown, template: Template, target?: string): Draft {
  if (!data || typeof data !== 'object' || !('fields' in data) || !Array.isArray(data.fields) ||
      !('template_id' in data) || data.template_id !== template.id) throw Error('invalid_draft');
  const values: Fields = {};
  const marks: Marks = {};
  const list: unknown[] = data.fields;
  for (const f of list) {
    if (!f || typeof f !== 'object' || !('id' in f) || typeof f.id !== 'string' ||
        !template.fields.some(t => t.id === f.id)) throw Error('invalid_field');
    const value = 'value' in f ? f.value : null;
    const origin = 'origin' in f ? f.origin : 'missing';
    const sources = 'sources' in f ? f.sources : [];
    if ((value !== null && typeof value !== 'string') || typeof origin !== 'string' ||
        !ORIGINS.includes(origin) || !Array.isArray(sources) || !sources.every(isSource)) {
      throw Error('invalid_field');
    }
    if (target && f.id !== target) continue;
    values[f.id] = value ?? '';
    marks[f.id] = { origin: origin as Origin, sources };
  }
  if (target && !values[target]?.trim()) throw Error('empty_dictation');
  return { values, marks };
}

// Marks follow applyDraft: a field the doctor already wrote keeps its text and its mark.
export function applyMarks(template: Template, current: Fields, old: Marks, draft: Marks, target?: string): Marks {
  const next: Marks = { ...old };
  for (const { id } of template.fields) {
    const mark = draft[id];
    if (!mark) continue;
    if (target ? id === target : !current[id]?.trim()) next[id] = mark;
  }
  return next;
}

export function clock(seconds: number) {
  const s = Math.max(0, Math.floor(seconds));
  return `${String(Math.floor(s / 60)).padStart(2, '0')}:${String(s % 60).padStart(2, '0')}`;
}

export function isPng(bytes: Uint8Array) {
  return bytes.length <= 1024 * 1024 &&
    [137, 80, 78, 71, 13, 10, 26, 10].every((n, i) => bytes[i] === n);
}

// Manual entry into the clinic's system. Never include the prefill or hidden fields.
export function transferText(template: Template, fields: Fields) {
  return template.fields
    .filter(({ id }) => fields[id]?.trim())
    .map(({ label, id }) => label + '\n' + fields[id].trim())
    .join('\n\n');
}
