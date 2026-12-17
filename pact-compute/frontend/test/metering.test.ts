import assert from 'node:assert/strict';
import { test } from 'node:test';
import { meterRows, meterSummary } from '../src/metering.ts';

const line = (start: number, status: string, charged: boolean, cost = 2_778, energy = 1_800) =>
  ({ start, end: start + 10, status, charged, cost_millicents: cost, energy_j: energy, active_fraction: 0.9 });

test('rows are the newest lines first, in credits and watt-hours', () => {
  const rows = meterRows([line(0, 'verified', true), line(20, 'suspect', false), line(10, 'verified', true)], 2);
  assert.deepEqual(rows.map(r => r.start), [20, 10]);
  assert.equal(rows[0].credits, 0.02778);
  assert.equal(rows[0].wh, 0.5);
});

test('the summary separates charged from uncharged work', () => {
  const s = meterSummary([line(0, 'verified', true, 100_000), line(10, 'verified', true, 50_000), line(20, 'failed', false, 25_000)]);
  assert.equal(s.lines, 3);
  assert.equal(s.verified, 2);
  assert.equal(Math.round((s.verifiedShare ?? 0) * 100), 67);
  assert.equal(s.chargedCredits, 1.5);
  assert.equal(s.unchargedCredits, 0.25);
  assert.equal(meterSummary([]).verifiedShare, null);
});

test('meter preview separates billable fractions, posted cents and zero activity', () => {
  const idle = { ...line(0, 'verified', true, 231), active_fraction: 0 };
  const rows = [idle, line(10, 'suspect', false, 800)];
  const s = meterSummary(rows);
  assert.equal(s.expectedCents, 0);
  assert.equal(s.remainder, 231);
  assert.equal(s.zeroActivity, 1);
  assert.equal(meterSummary([...rows, line(20, 'verified', true, 769)]).expectedCents, 1);
  assert.equal(meterSummary(Array.from({ length: 2000 }, (_, i) => line(i * 10, 'verified', true))).expectedCents, null);
});
