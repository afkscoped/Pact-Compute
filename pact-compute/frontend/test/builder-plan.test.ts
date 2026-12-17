import assert from 'node:assert/strict';
import { test } from 'node:test';
import { emptyDraft, migFits, migRoom, NEW_POOL, planBody, problems, quotaProblem, type Context, type Draft, type MigProfile } from '../src/builder-plan.ts';

const profile = (compute: number, memory: number, starts: number[], max_count: number): MigProfile => ({ compute, memory, starts, max_count, units: 0 });
// The A100 80 GB table of catalog.py, as GET /catalog returns it.
const A100 = { '1g.10gb': profile(1, 1, [0, 1, 2, 3, 4, 5, 6], 7), '1g.20gb': profile(1, 2, [0, 2, 4, 6], 4), '2g.20gb': profile(2, 2, [0, 2, 4], 3),
  '3g.40gb': profile(3, 4, [0, 4], 2), '4g.40gb': profile(4, 4, [0], 1), '7g.80gb': profile(7, 8, [0], 1) };
const gpu = (id: string, over = {}) => ({ id, catalog_id: 'a100-80-pcie', model: 'A100', sharing: 'whole', mig_layout: [], workloads: [], ...over });
const context = (over: Partial<Context> = {}): Context => ({ admin: true, kubernetesPools: ['k8s'], mig: { 'a100-80-pcie': A100 },
  nodes: [{ id: 'sim', kind: 'simulated', pool: 'old', lifecycle: 'ready', gpus: [gpu('sim:0'), gpu('sim:1', { sharing: 'fraction' })] },
    { id: 'busy', kind: 'simulated', pool: 'old', lifecycle: 'ready', gpus: [gpu('busy:0', { workloads: [{}] })] },
    { id: 'laptop', kind: 'bridge', pool: 'campus', lifecycle: 'ready', gpus: [gpu('laptop:0', { catalog_id: 'rtx', model: 'RTX 4050' })] }],
  projects: [{ id: 'p', slug: 'vision', name: 'Vision', queue: { quota: 2, limit: 4, weight: 1 } }], ...over });
const draft = (over: Partial<Draft> = {}): Draft => ({ ...emptyDraft(), nodeIds: ['sim'], pool: NEW_POOL, newPool: 'shared', ...over });

test('MIG slices fit like on the server', () => {
  assert.ok(migFits(A100, ['3g.40gb', '3g.40gb']) && migFits(A100, ['4g.40gb', '3g.40gb']) && migFits(A100, Array(7).fill('1g.10gb')));
  assert.ok(!migFits(A100, ['4g.40gb', '4g.40gb']) && !migFits(A100, ['7g.80gb', '1g.10gb']) && !migFits(A100, Array(8).fill('1g.10gb')));
  assert.ok(!migFits(A100, ['9g.90gb']) && !migFits(undefined, ['1g.10gb']));
  assert.deepEqual(migRoom(A100, ['3g.40gb', '3g.40gb']), []);
  assert.ok(migRoom(A100, ['4g.40gb']).includes('3g.40gb') && !migRoom(A100, ['4g.40gb']).includes('4g.40gb'));
});

test('each step says what is missing', () => {
  assert.deepEqual(problems(draft(), context()), [[], [], [], []]);
  const blank = problems(emptyDraft(), context());
  assert.match(blank[0][0], /at least one node/);
  assert.match(blank[1][0], /Choose a pool/);
  assert.match(problems(draft({ newPool: 'Not OK' }), context())[1][0], /lowercase/);
  assert.match(problems(draft({ nodeIds: ['busy'] }), context())[1][0], /Drain it first/);
  assert.deepEqual(problems(draft({ nodeIds: ['busy'], pool: 'old' }), context())[1], [], 'a busy node may stay where it is');
});

test('agent nodes stay out of Kubernetes pools', () => {
  assert.match(problems(draft({ nodeIds: ['laptop'], pool: 'k8s' }), context())[1][0], /PACT agent/);
  assert.match(problems(draft({ pool: 'campus', kubernetes: true }), context())[1][0], /laptop/, 'also one that is already in the pool');
  assert.deepEqual(problems(draft({ nodeIds: ['laptop'] }), context())[1], []);
});

test('layout problems name the GPU', () => {
  const mig = { mode: 'mig' as const, mig: ['4g.40gb', '4g.40gb'] };
  assert.match(problems(draft({ perGpu: { 'sim:0': mig } }), context())[2][0], /does not fit on GPU sim:0/);
  assert.match(problems(draft({ layout: { mode: 'mig', mig: [] } }), context())[2][0], /at least one MIG slice/);
  assert.match(problems(draft({ nodeIds: ['laptop'], layout: { mode: 'mig', mig: ['1g.10gb'] } }), context())[2][0], /RTX 4050.*does not support MIG/);
  assert.match(problems(draft({ nodeIds: ['busy'], pool: 'old', layout: { mode: 'fraction', mig: [] } }), context())[2][0], /running work/);
});

test('quotas are numbers of GPUs, not above the limit', () => {
  assert.equal(quotaProblem({ quota: '2', limit: '4', weight: '1' }), null);
  assert.equal(quotaProblem({ quota: '-1', limit: '-1', weight: '0' }), null);
  for (const bad of [{ quota: '', limit: '4', weight: '1' }, { quota: '5', limit: '4', weight: '1' }, { quota: '-2', limit: '4', weight: '1' },
    { quota: '-1', limit: '4', weight: '1' }, { quota: '1', limit: 'x', weight: '1' }, { quota: '1', limit: '2', weight: '101' }]) assert.ok(quotaProblem(bad), JSON.stringify(bad));
});

test('the request holds only what changes', () => {
  const body = planBody(draft({ kubernetes: true, layout: { mode: 'fraction', mig: [] }, quotas: { p: { quota: '2', limit: '4', weight: '1' } } }), context());
  assert.deepEqual(body, { node_ids: ['sim'], pool: 'shared', kubernetes: true, gpus: [{ gpu_id: 'sim:0', mode: 'fraction', mig_layout: null }], quotas: [] });
  assert.equal(planBody(draft({ pool: 'k8s', kubernetes: true }), context()).kubernetes, null, 'already on Kubernetes');
  assert.deepEqual(planBody(draft({ quotas: { p: { quota: '1', limit: '4', weight: '1' } } }), context()).quotas, [{ project_id: 'p', quota: 1, limit: 4, weight: 1 }]);
});

test('an operator never sends quotas or the Kubernetes switch', () => {
  const body = planBody(draft({ kubernetes: true, quotas: { p: { quota: '9', limit: '9', weight: '1' } } }), context({ admin: false }));
  assert.equal(body.kubernetes, null);
  assert.deepEqual(body.quotas, []);
});
