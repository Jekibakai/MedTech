import assert from 'node:assert/strict';
import test from 'node:test';

import { applyDraft, isPng, missingFields, parseDraft, sameContent } from '../src/doctor/model.ts';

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

test('draft fills blanks only and maps null and missing fields to empty strings', () => {
  const draft = parseDraft({ fields: { complaints: 'AI', examination: null } }, template);
  assert.deepEqual(applyDraft(template, { complaints: 'manual' }, draft),
    { complaints: 'manual', examination: '', conclusion: '' });
});

test('dictation only appends to the selected field', () => {
  const fields = applyDraft(template, { conclusion: 'first' },
    { complaints: 'ignore', conclusion: 'second' }, 'conclusion');
  assert.deepEqual(fields, { complaints: '', examination: '', conclusion: 'first\nsecond' });
  assert.throws(() => parseDraft({ fields: {} }, template, 'conclusion'));
});

test('invalid drafts cannot add fields, change templates or supply non-text values', () => {
  for (const value of [null, {}, { fields: [] }, { fields: { other: 'text' } },
    { fields: { conclusion: 3 } }, { template_id: 'other', fields: {} }]) {
    assert.throws(() => parseDraft(value, template));
  }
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
