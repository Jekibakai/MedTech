import assert from 'node:assert/strict';
import test from 'node:test';
import { voiceChoice } from '../src/patient/voiceChoice';

test('Голос выбирает только показанный вариант', () => {
  for (const text of ['біріншісі', 'Бірінші.', 'Первый вариант!', '1']) assert.equal(voiceChoice(text, 2), 0);
  for (const text of ['екінші', 'Второе окно', 'екіншісін']) assert.equal(voiceChoice(text, 2), 1);
  for (const text of ['не первый', '3', 'Завтра утром', 'отменить второй'])
    assert.equal(voiceChoice(text, 2), null);
  assert.equal(voiceChoice('первый', 0), null);
});
