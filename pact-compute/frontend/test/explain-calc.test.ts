import assert from 'node:assert/strict';
import { test } from 'node:test';
import { applyAction, boardFrom, caughtCurve, caughtWithin, groupEdges, jobsToCatch, runTrace, type Dfa } from '../src/explain-calc.ts';

const precedence: Dfa = {
  states: [{ id: 'waiting', label: 'not yet accepted', accepting: true, violation: false }, { id: 'allowed', label: 'accepted', accepting: true, violation: false },
    { id: 'violated', label: 'violated', accepting: false, violation: true }],
  initial: 'waiting',
  delta: { waiting: { quote_accepted: 'allowed', job_starts: 'violated' }, allowed: { quote_accepted: 'allowed', job_starts: 'allowed' },
    violated: { quote_accepted: 'violated', job_starts: 'violated' } },
  alphabet: [{ letter: 'quote_accepted', meaning: '' }, { letter: 'job_starts', meaning: '' }],
  ltlf: '(¬job_starts W quote_accepted)', dwyer: { pattern: 'Precedence', scope: 'Global', template: '¬P W S', binding: {} }, examples: {}, notes: [],
};

test('stepping a trace reports each state and verdict', () => {
  assert.deepEqual(runTrace(precedence, ['quote_accepted', 'job_starts']).map(s => [s.state, s.verdict]), [['allowed', 'accepting'], ['allowed', 'accepting']]);
  assert.deepEqual(runTrace(precedence, ['job_starts', 'quote_accepted']).map(s => s.verdict), ['violated', 'violated']);
  assert.equal(runTrace(precedence, ['not_a_letter']).length, 0);
});

test('edges are grouped per state pair and a sink takes every letter', () => {
  const groups = groupEdges(precedence);
  assert.equal(groups.length, 4);
  assert.deepEqual(groups.find(g => g.from === 'violated')!, { from: 'violated', to: 'violated', letters: ['quote_accepted', 'job_starts'], all: true });
  assert.deepEqual(groups.find(g => g.from === 'waiting' && g.to === 'violated')!.letters, ['job_starts']);
});

test('scheduler actions replay on the GPU board', () => {
  let board = boardFrom([{ gpu: 'n0:0', jobs: [] }, { gpu: 'n0:1', jobs: [{ workload: 'v1', queue: 'a', profile: 'whole', over_quota: false }] }]);
  board = applyAction(board, { kind: 'allocate', workload: 'f', queue: 'b', message: '', gpus: ['n0:0'], units: 0.5 });
  board = applyAction(board, { kind: 'consolidate', workload: 'f', queue: 'b', message: '' });
  assert.deepEqual(board['n0:0'], [{ workload: 'f', queue: 'b', units: 0.5, borrowed: false }]);
  board = applyAction(board, { kind: 'reclaim', workload: 'v1', queue: 'a', message: '', gpus: ['n0:1'] });
  assert.deepEqual(board['n0:1'], []);
  board = applyAction(board, { kind: 'backfill', workload: 'g', queue: 'a', message: '', gpus: ['n0:1'], units: 1 });
  assert.equal(board['n0:1'][0].borrowed, true);
});

test('probability of catching a cheater', () => {
  assert.equal(caughtWithin(0.5, 1), 0.5);
  assert.ok(Math.abs(caughtWithin(0.1, 10) - (1 - 0.9 ** 10)) < 1e-12);
  assert.ok(Math.abs(caughtWithin(0.2, 3, 0.5) - (1 - 0.9 ** 3)) < 1e-12);
  assert.equal(caughtCurve(0.05, 20).length, 20);
  assert.equal(jobsToCatch(0.05, 0.95), 59);
  assert.equal(jobsToCatch(0, 0.95), null);
  assert.equal(jobsToCatch(1, 0.95), 1);
});
