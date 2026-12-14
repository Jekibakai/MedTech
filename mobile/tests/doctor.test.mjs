import assert from 'node:assert/strict';
import test from 'node:test';

import { applyDraft, applyMarks, clock, isPng, missingFields, parseDraft, sameContent } from '../src/doctor/model.ts';

const template = {
  id: 'therapist',
  fields: [
    { id: 'complaints', required: true },
    { id: 'examination', required: false },
    { id: 'conclusion', required: true },
  ],
};

test('required fields use template order and reject whitespace', () => {
  assert.deepEqual(missingFields(template, { conclusion: ' \n' }), ['complaints', 'conclusion']);
  assert.deepEqual(missingFields(template, { complaints: 'a', conclusion: 'b' }), []);
});

const src = { start: 42, end: 46, text: 'голова болит' };
const serverDraft = (fields, template_id = 'therapist') => ({ id: 'd', template_id, audio_id: 'a', fields });

test('draft fills blanks only and maps null and missing fields to empty strings', () => {
  const draft = parseDraft(serverDraft([
    { id: 'complaints', value: 'AI', origin: 'summary', sources: [src] },
    { id: 'examination', value: null, origin: 'missing', sources: [] },
  ]), template);
  assert.deepEqual(applyDraft(template, { complaints: 'manual' }, draft.values),
    { complaints: 'manual', examination: '', conclusion: '' });
  assert.deepEqual(draft.marks.complaints, { origin: 'summary', sources: [src] });
  // The doctor's own text keeps no AI mark; the empty field is marked as missing.
  const marks = applyMarks(template, { complaints: 'manual' }, {}, draft.marks);
  assert.deepEqual(Object.keys(marks), ['examination']);
  assert.equal(marks.examination.origin, 'missing');
});

test('dictation only appends to the selected field', () => {
  const fields = applyDraft(template, { conclusion: 'first' },
    { complaints: 'ignore', conclusion: 'second' }, 'conclusion');
  assert.deepEqual(fields, { complaints: '', examination: '', conclusion: 'first\nsecond' });
  const dictated = parseDraft(serverDraft([
    { id: 'complaints', value: null, origin: 'missing', sources: [] },
    { id: 'conclusion', value: 'итог', origin: 'doctor', sources: [src] },
  ]), template, 'conclusion');
  assert.deepEqual(dictated.values, { conclusion: 'итог' });
  assert.deepEqual(Object.keys(applyMarks(template, { conclusion: 'x' }, {}, dictated.marks, 'conclusion')), ['conclusion']);
  assert.throws(() => parseDraft(serverDraft([{ id: 'conclusion', value: null, origin: 'missing' }]), template, 'conclusion'));
});

test('invalid drafts cannot add fields, change templates or supply non-text values', () => {
  for (const value of [null, {}, { fields: [] }, { template_id: 'therapist', fields: {} },
    serverDraft([{ id: 'other', value: 'text', origin: 'summary' }]),
    serverDraft([{ id: 'conclusion', value: 3, origin: 'summary' }]),
    serverDraft([{ id: 'conclusion', value: 'x', origin: 'invented' }]),
    serverDraft([{ id: 'conclusion', value: 'x', origin: 'summary', sources: [{ text: 1 }] }]),
    serverDraft([], 'other')]) {
    assert.throws(() => parseDraft(value, template));
  }
});

test('source time is shown as mm:ss', () => {
  assert.equal(clock(0), '00:00');
  assert.equal(clock(190.7), '03:10');
  assert.equal(clock(-3), '00:00');
});

test('reconciliation ignores field order and missing blanks but detects changed values or templates', () => {
  const base = { template_id: 'a', fields: { x: '1', y: '2' } };
  assert.ok(sameContent(base, { template_id: 'a', fields: { y: '2', x: '1', z: '' } }));
  assert.ok(!sameContent(base, { ...base, template_id: 'b' }));
  assert.ok(!sameContent(base, { ...base, fields: { x: '1' } }));
});

test('PNG signature and 1 MiB inclusive limit', () => {
  const bytes = new Uint8Array(1024 * 1024 + 1);
  bytes.set([137, 80, 78, 71, 13, 10, 26, 10]);
  assert.ok(isPng(bytes.subarray(0, -1)));
  assert.ok(!isPng(bytes));
  assert.ok(!isPng(bytes.subarray(1)));
});

test('manual transfer only includes completed template fields in order', async () => {
  const { transferText } = await import('../src/doctor/model.ts');
  const fields = template.fields.map(f => ({ ...f, label: f.id }));
  assert.equal(transferText({ fields }, {
    conclusion: 'итог', examination: ' ', patient_name: 'секрет', complaints: 'нет',
  }), 'complaints\nнет\n\nconclusion\nитог');
});
