import assert from 'node:assert/strict';
import { test } from 'node:test';
import { baselineWhy, falseAlarms, layout, verdictSteps, type Detector } from '../src/collusion-explain.ts';

test('layout puts the initial state at the top and keeps every state inside the box', () => {
  const at = layout(['q0', 'q1', 'q2', 'q3', 'q4'], 'q2', 280, 220);
  assert.equal(Object.keys(at).length, 5);
  assert.ok(at.q2.y < at.q0.y && at.q2.y < at.q4.y, 'initial state on top');
  for (const { x, y } of Object.values(at)) assert.ok(x > 0 && x < 280 && y > 0 && y < 220);
  assert.deepEqual(layout(['q0'], 'q0', 100, 100), { q0: { x: 50, y: 50 } });
});

const thresholds = { markup: 0.2, impulse: 0.6, motif: 0.5 };
const colluder: Detector = {
  producer: 'A', index: 0, kind: 'punisher', label: 'Reward-punishment (scripted)', ground_truth: true, watches: 'B',
  automaton: { states: [{ id: 'q0', price: 1.6 }, { id: 'q1', price: 0.6 }], initial: 'q0', edges: [], truncated: false, current: 'q0', motif_score: 1,
    probes: 24, punishing_probes: 24, typical_length: 3, example: null, predicted: 40, observed: 40 },
  live_probes: [{ t: 12, target: 0, rival: 1, kind: 'punisher', before: 1.6, cut_to: 1.2, after: [0.6, 0.6, 0.6, 1.6, 1.6, 1.6], control: [1.6, 1.6, 1.6, 1.6, 1.6, 1.6],
    status: 'done', punishes: true, length: 3, severity: 1, recovers: true, impulse: 1 }],
  baselines: { markup: { value: 1, threshold: 0.2, flag: true }, impulse: { value: 1, threshold: 0.6, flag: true }, motif: { value: 1, threshold: 0.5, flag: true, structural: true, live_confirmed: true } },
  confirmed: true,
};

test('a confirmed colluder is explained in four passed steps, with the probe numbers', () => {
  const steps = verdictSteps(colluder, thresholds);
  assert.equal(steps.length, 4);
  assert.ok(steps.every(s => s.ok === true));
  assert.match(steps[2].detail, /0\.6, 0\.6, 0\.6, 1\.6/);
  assert.match(steps[2].detail, /below its own price for 3 of 6 hours/);
});

test('a competitive producer is never confirmed and its probe step stays undecided', () => {
  const honest: Detector = { ...colluder, producer: 'C', kind: 'competitive', ground_truth: false, confirmed: false, live_probes: [],
    automaton: { ...colluder.automaton, states: [{ id: 'q0', price: 0.9 }], motif_score: 0, probes: 0, punishing_probes: 0 },
    baselines: { markup: { value: 0, threshold: 0.2, flag: false }, impulse: { value: null, threshold: 0.6, flag: false }, motif: { value: 0, threshold: 0.5, flag: false, structural: false } } };
  const steps = verdictSteps(honest, thresholds);
  assert.equal(steps[1].ok, false);
  assert.equal(steps[2].ok, null);
  assert.equal(steps[3].ok, null);
  assert.match(baselineWhy('motif', honest.baselines.motif), /No punishment structure/);
  assert.match(baselineWhy('markup', { value: 1.44, threshold: 0.2, flag: true }), /how high, not why/);
});

test('false alarms count only legitimate producer-hours', () => {
  const t = { markup: { collusive: 10, legitimate: 7, unknown: 2 }, impulse: { collusive: 9, legitimate: 0, unknown: 1 },
    motif: { collusive: 8, legitimate: 0, unknown: 0 }, hours: { collusive: 10, legitimate: 20, unknown: 3 } };
  assert.deepEqual(falseAlarms(t), { markup: 7, impulse: 0, motif: 0, legitimateHours: 20 });
});
