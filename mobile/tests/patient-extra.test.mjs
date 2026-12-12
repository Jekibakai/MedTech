import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';

import { allowedChild, sampleChildren } from '../src/patient/extra/family.ts';
import { earlier, isUpcoming, matchesOffer, priced, sameTerms } from '../src/patient/extra/guards.ts';
import { dailyPlans, samplePlans, validTime } from '../src/patient/extra/plans.ts';
import { comparable, difference, forPeriod, sampleReports } from '../src/patient/extra/series.ts';

const slot = {
  id: 's', clinic_id: 'a', branch_id: 'b', doctor_id: 'd', service_id: 'svc',
  start: '2026-12-16T10:30:00+05:00', duration_minutes: 30, price: '12000.00',
};
const preview = { slot, doctor: 'D', service: 'S', clinic: 'C', branch: 'B', address: 'A' };
const offer = {
  slot_id: slot.id, clinic_id: 'a', branch_id: 'b', doctor: 'D', service: 'S', clinic: 'C',
  branch: 'B', date: '2026-12-16', time: '10:30', duration_minutes: 30, price: '12000',
};

test('chat requires a verified quote including price, time and provider', () => {
  assert.ok(matchesOffer(offer, preview));
  for (const key of Object.keys(offer)) {
    assert.equal(matchesOffer({ ...offer, [key]: 'different' }, preview), false, key);
  }
  for (const price of [undefined, null, '', ' ', '-2', 'free', '0.123']) assert.equal(priced(price), false);
  assert.equal(priced('0.00'), true);
  assert.equal(matchesOffer(offer, { ...preview, slot: { ...slot, price: null } }), false);
});

test('changes before confirmation invalidate the displayed terms', () => {
  assert.ok(sameTerms(preview, structuredClone(preview)));
  for (const key of Object.keys(slot)) {
    assert.equal(sameTerms(preview, { ...preview, slot: { ...slot, [key]: 'new' } }), false, key);
  }
});

test('a new booking is upcoming before clinic confirmation', () => {
  const start = Date.parse(slot.start);
  for (const status of ['created', 'confirmed']) {
    assert.ok(isUpcoming({ status, slot }, start - 1));
    assert.equal(isUpcoming({ status, slot }, start), false);
  }
  for (const status of ['completed', 'cancelled', 'no_show', 'unknown']) {
    assert.equal(isUpcoming({ status, slot }, start - 1), false);
  }
});

test('only an earlier, still available time for the same visit is eligible', () => {
  const visit = { slot: { ...slot, id: 'old', start: '2026-12-19T10:00:00+05:00' },
    status: 'confirmed', can_reschedule: true };
  const now = Date.parse('2026-12-12');
  assert.ok(earlier(visit, slot, now));
  assert.ok(earlier({ ...visit, status: 'created' }, slot, now));
  for (const key of ['clinic_id', 'branch_id', 'doctor_id', 'service_id']) {
    assert.equal(earlier(visit, { ...slot, [key]: 'another' }, now), false);
  }
  assert.equal(earlier(visit, slot, Date.parse(slot.start)), false);
  assert.equal(earlier(visit, { ...slot, start: visit.slot.start }, now), false);
  assert.equal(earlier({ ...visit, status: 'cancelled' }, slot, now), false);
  assert.equal(earlier({ ...visit, can_reschedule: false }, slot, now), false);
});

test('dynamic ranges come from each report and incompatible series stay separate', () => {
  const rows = sampleReports('u');
  const other = { ...rows[0], unit: 'mg' };
  const series = comparable([...rows.reverse(), other, { ...other, method: '' }, { ...other, low: 99 }]);
  assert.equal(series.length, 4);
  const group = series.find(g => g.length === 4);
  assert.deepEqual(forPeriod(group, 90, '2026-12-22').map(r => r.value), [18, 15, 12]);
  assert.deepEqual(forPeriod(group, 30, '2026-12-22').map(r => r.id), ['x4']);
  assert.deepEqual(difference(group.at(-1)), { key: 'higher', diff: 2 });
  assert.deepEqual(difference({ ...other, value: 4 }), { key: 'lower', diff: 2 });
  assert.equal(difference({ ...other, value: other.high }).key, 'within');
});

test('today merges published active plans only and retains their source visits', () => {
  const day = '2026-12-12';
  const plans = samplePlans(day);
  const { tasks, next } = dailyPlans(day, [
    ...plans, { ...plans[0], active: false }, { ...plans[1], published: false },
  ]);
  assert.deepEqual(tasks.map(t => t.time), ['08:00', '13:00', '19:00']);
  assert.deepEqual(tasks.map(t => t.plan.id), ['central', 'north', 'central']);
  assert.equal(next.length, 2);
  assert.deepEqual(dailyPlans('2026-12-25', plans), { tasks: [], next: [] });
  assert.ok(validTime('00:00') && validTime('23:59'));
  for (const value of ['', '24:00', '09:60', '12', '8:10']) assert.equal(validTime(value), false);
});

test('revoked or unknown child profiles cannot be selected', () => {
  const [child, pending] = sampleChildren;
  assert.equal(allowedChild(sampleChildren, child.id), child);
  assert.equal(allowedChild(sampleChildren, pending.id), undefined);
  assert.equal(allowedChild([{ ...child, verified: false }], child.id), undefined);
  assert.equal(allowedChild([], child.id), undefined);
});

test('Russian and Kazakh strings have matching placeholders', () => {
  const load = lang => JSON.parse(readFileSync(new URL('../src/i18n/extra.' + lang + '.json', import.meta.url), 'utf8'));
  const ru = load('ru');
  const kk = load('kk');
  const params = text => (text.match(/{{\w+}}/g) ?? []).sort();
  assert.deepEqual(Object.keys(ru).sort(), Object.keys(kk).sort());
  for (const key in ru) {
    assert.ok(ru[key] && kk[key]);
    assert.deepEqual(params(ru[key]), params(kk[key]), key);
  }
});
