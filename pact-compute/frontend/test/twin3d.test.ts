import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { buildLive, buildReplay, countStates, layout, Replayer, RECLAIM_FLASH_S, STATES, type LiveNode, type LiveWorkload, type Timeline } from '../src/twin3d-model.ts';

// A fleet as /api/v2/fleet returns it (trimmed) and the active workloads as /api/v2/workloads?status=active returns them.
const work = (id: string, units: number, profile = 'whole') => ({ id, name: id, units, profile, status: 'running' });
const nodes: LiveNode[] = [
  { id: 'lab-1', name: 'Lab 1', pool: 'campus', provenance: 'real', state: 'ready', gpus: [
    { id: 'g1', index: 0, model: 'RTX 4090', health: 'ok', reputation: 0.9 },
    { id: 'g2', index: 1, model: 'RTX 4090', health: 'ok', reputation: 0.9, workloads: [work('w1', 1)] },
    { id: 'g3', index: 2, model: 'RTX 4090', health: 'ok', reputation: 0.9, workloads: [work('w2', 1)] },
    { id: 'g4', index: 3, model: 'RTX 4090', health: 'suspect', reputation: 0.4, workloads: [work('w5', 1)] }] },
  { id: 'sim-1', name: 'Sim 1', pool: 'twin', provenance: 'simulated', state: 'ready', gpus: [
    { id: 'g5', index: 0, model: 'A100', health: 'failed', reputation: 0.5, passport: { calibration: 'gtx-1650' } },
    { id: 'g6', index: 1, model: 'A100', health: 'ok', reputation: 0.5, sybil: 'claimed by lab-1', passport: { calibration: 'gtx-1650' } },
    { id: 'g7', index: 2, model: 'A100', health: 'ok', reputation: 0.5, passport: { calibration: 'gtx-1650' } },
    { id: 'g8', index: 3, model: 'A100', health: 'ok', reputation: 0.5, workloads: [work('w3', 0.5, 'fraction-0.50'), work('w4', 0.25, 'fraction-0.25')] }] },
  { id: 'sim-2', name: 'Sim 2', pool: 'twin', provenance: 'simulated', state: 'reclaimed', reclaimed: true, gpus: [
    { id: 'g9', index: 0, model: 'T4', health: 'ok', reputation: 0.5, workloads: [work('w6', 1)] },
    { id: 'g10', index: 1, model: 'T4', health: 'ok', reputation: 0.5 }] },
  { id: 'lab-2', name: 'Lab 2', pool: 'campus', provenance: 'real', state: 'offline', gpus: [{ id: 'g11', index: 0, model: 'GTX 1650', health: 'ok', reputation: 0.5 }] },
];
const wl = (id: string, project: string, over: boolean, status = 'running', units = 1): LiveWorkload =>
  ({ id, name: id, status, project, kind: 'train', profile: 'whole', count: 1, units, over_quota: over });
const workloads = [wl('w1', 'vision', false), wl('w2', 'vision', true), wl('w3', 'nlp', false, 'running', 0.5), wl('w4', 'nlp', true, 'running', 0.25),
  wl('w5', 'nlp', false), wl('w6', 'nlp', false), wl('w7', 'vision', false, 'pending', 2), wl('w8', 'nlp', false, 'pending')];
const summary = { gpus: 11, allocated_units: 4.75, real_gpus: 5, simulated_gpus: 6 };  // what /fleet reports for this data

test('live scene: one GPU per fleet GPU, and its state counts match the fleet and workloads it came from', () => {
  const scene = buildLive(nodes, workloads);
  assert.equal(scene.gpus.length, summary.gpus);
  assert.equal(Math.round(scene.gpus.reduce((s, g) => s + g.units, 0) * 1000) / 1000, summary.allocated_units);
  assert.equal(scene.gpus.filter(g => g.provenance === 'real').length, summary.real_gpus);
  assert.equal(scene.gpus.filter(g => g.provenance === 'calibrated simulation').length, 3);  // g5-g7 carry a calibration passport, g8 does not
  assert.equal(scene.gpus.filter(g => g.provenance === 'simulated').length, 3);
  // counted straight from the data: failed / duplicate / offline -> unhealthy; owner reclaimed -> reclaimed; health suspect -> suspect;
  // any over-quota workload -> borrowed; any other workload -> busy
  const over = new Set(workloads.filter(w => w.over_quota).map(w => w.id));
  const expected = { idle: 0, busy: 0, borrowed: 0, reclaimed: 0, suspect: 0, unhealthy: 0 };
  for (const n of nodes) for (const g of n.gpus) {
    const ids = (g.workloads ?? []).map(w => w.id);
    if (g.health === 'failed' || g.sybil || n.state === 'offline') expected.unhealthy++;
    else if (n.reclaimed) expected.reclaimed++;
    else if (g.health === 'suspect') expected.suspect++;
    else if (ids.some(id => over.has(id))) expected.borrowed++;
    else if (ids.length) expected.busy++;
    else expected.idle++;
  }
  assert.deepEqual(countStates(scene), expected);
  assert.deepEqual(expected, { idle: 2, busy: 1, borrowed: 2, reclaimed: 2, suspect: 1, unhealthy: 3 });
  assert.equal(scene.gpus.find(g => g.key === 'g8')!.units, 0.75);  // sized by the fractions it holds
  const vision = scene.queues.find(q => q.project === 'vision')!;
  assert.deepEqual([vision.waiting, vision.waitingUnits, vision.runningUnits, vision.borrowedUnits], [1, 2, 2, 1]);
  assert.deepEqual(scene.pools.map(p => p.name), ['campus', 'twin']);
});

test('layout places every GPU once, at its own spot', () => {
  const scene = buildLive(nodes, workloads);
  const l = layout(scene);
  assert.equal(l.placed.length, scene.gpus.length);
  assert.equal(new Set(l.placed.map(p => `${p.x.toFixed(3)},${p.y.toFixed(3)},${p.z.toFixed(3)}`)).size, scene.gpus.length);
  assert.ok(l.placed.every(p => p.h > 0 && p.h <= 0.47));
});

const tl = JSON.parse(readFileSync(new URL('./fixtures/twin-timeline.json', import.meta.url), 'utf8')) as Timeline & { summary: Record<string, number> };

test('replay ends where the twin engine says the run ended', () => {
  const r = new Replayer(tl).seek(tl.horizon_s);
  const scene = buildReplay(r);
  const s = tl.summary;
  assert.equal(scene.gpus.length, tl.capacity_gpus);
  assert.equal([...r.jobState].filter(x => x === 2).length, s.jobs_running_at_end);
  assert.equal([...r.jobState].filter(x => x === 3).length, s.jobs_completed);
  assert.equal(scene.queues.reduce((a, q) => a + q.waiting, 0), s.jobs_waiting_at_end + s.jobs_requeued_at_end);
  assert.equal(r.counters.reclaimed + r.counters.priority, s.preemptions);
  const counts = countStates(scene);
  assert.equal(STATES.reduce((a, k) => a + counts[k], 0), tl.capacity_gpus);
  assert.ok(scene.gpus.every(g => g.units <= 1 + 1e-9));
  const running = scene.queues.reduce((a, q) => a + q.runningUnits, 0);
  assert.ok(Math.abs(running - scene.gpus.reduce((a, g) => a + g.units, 0)) < 1e-6);
});

test('scrubbing forward and back gives the same picture as a fresh replay', () => {
  const r = new Replayer(tl);
  for (const t of [3600, 9000, 1800, 20000, 5000]) {
    const a = buildReplay(r.seek(t)), b = buildReplay(new Replayer(tl).seek(t));
    assert.deepEqual(countStates(a), countStates(b), String(t));
    assert.deepEqual(a.queues, b.queues);
  }
});

test('each kind of event shows on the GPU it happened to', () => {
  const at = (code: string, why?: string) => tl.events.find(e => e[1] === code && (why === undefined || e[3] === why))!;
  const failure = at('D', 'failure'), quarantine = at('D', 'quarantine'), reclaim = at('P', 'reclaim');
  assert.equal(new Replayer(tl).seek(failure[0] as number).gpuState(failure[2] as number), 'unhealthy');
  assert.equal(new Replayer(tl).seek(quarantine[0] as number).gpuState(quarantine[2] as number), 'suspect');
  const r = new Replayer(tl).seek(reclaim[0] as number);
  const reclaimed = r.gpuReclaim.map((x, g) => x && x.at === reclaim[0] ? g : -1).filter(g => g >= 0);
  assert.ok(reclaimed.length > 0);
  const busyNow = reclaimed.filter(g => r.gpuJobs[g].size);
  assert.ok(busyNow.every(g => r.gpuState(g) === 'reclaimed'));  // the freed GPU went to the in-quota job
  assert.ok(busyNow.every(g => r.seek((reclaim[0] as number) + RECLAIM_FLASH_S + 1).gpuState(g) !== 'reclaimed'));
  const start = tl.events.find(e => e[1] === 'S' && e[4] === 1)!;
  assert.equal(new Replayer(tl).seek(start[0] as number).jobBorrowed[start[2] as number], 1);
});
