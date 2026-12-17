import { test } from 'node:test';
import assert from 'node:assert/strict';
import { CHECK, checkState, NODE, replay, WORKLOAD, whyTopic } from '../src/automata.ts';

test('every edge of every machine joins two drawn states', () => {
  for (const m of [WORKLOAD, NODE, CHECK]) {
    const ids = new Set(m.states.map(s => s.id));
    for (const e of m.edges) assert.ok(ids.has(e.from) && ids.has(e.to), `${m.id}: ${e.from} -> ${e.to}`);
  }
});

test('a preempted workload is replayed through preempting back to pending, then to succeeded', () => {
  const steps = replay([
    { at: 5, kind: 'Started', message: '' },
    { at: 1, kind: 'Submitted', message: '' },
    { at: 3, kind: 'Scheduled', message: '' },
    { at: 7, kind: 'StopRequested', message: '', details: { target: 'pending' } },
    { at: 8, kind: 'ChallengePassed', message: '' },
    { at: 9, kind: 'Requeued', message: '' },
    { at: 12, kind: 'Succeeded', message: '' },
  ]);
  assert.deepEqual(steps.map(s => s.state), ['pending', 'admitted', 'running', 'preempting', 'preempting', 'pending', 'succeeded']);
  assert.equal(steps[4].moved, false);  // an annotation event keeps the state
});

test('Nagios check states', () => {
  assert.equal(checkState({ state: 'OK', state_type: 'HARD', flapping: false, acknowledged: false }), 'OK');
  assert.equal(checkState({ state: 'CRITICAL', state_type: 'SOFT', flapping: false, acknowledged: false }), 'SOFT');
  assert.equal(checkState({ state: 'CRITICAL', state_type: 'HARD', flapping: false, acknowledged: false }), 'HARD');
  assert.equal(checkState({ state: 'WARNING', state_type: 'HARD', flapping: false, acknowledged: true }), 'ACK');
  assert.equal(checkState({ state: 'CRITICAL', state_type: 'HARD', flapping: true, acknowledged: false }), 'FLAP');
});

test('pages map to explanation topics', () => {
  assert.deepEqual(whyTopic('/platform/workloads/abc123'), { topic: 'workload', ref: 'abc123' });
  assert.deepEqual(whyTopic('/control'), { topic: 'fleet' });
  assert.deepEqual(whyTopic('/platform/usage'), { topic: 'usage' });
  assert.equal(whyTopic('/market'), null);
});
