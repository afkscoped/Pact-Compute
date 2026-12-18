import assert from 'node:assert/strict';
import { test } from 'node:test';
import { homeFor, homeOf, matchNav, mayOpen, navFor, resolveRoute, workspaceFor, workspacesFor, WORKSPACES } from '../src/workspaces.ts';

const ROLES = ['admin', 'operator', 'auditor', 'researcher', 'consumer', 'submitter', 'producer', 'reviewer'];

test('every role has its home workspace and the Lab', () => {
  for (const role of ROLES) {
    const mine = workspacesFor(role);
    assert.ok(mine.some(w => w.home === homeFor(role)), role + ' lands in a workspace it has');
    assert.ok(mine.some(w => w.id === 'lab'), role + ' has the Lab');
  }
  assert.deepEqual(workspacesFor('consumer').map(w => w.id), ['compute', 'lab']);
  assert.deepEqual(workspacesFor('producer').map(w => w.id), ['machines', 'lab']);
  assert.deepEqual(workspacesFor('auditor').map(w => w.id), ['control', 'lab']);
  assert.equal(homeFor('admin'), '/control');
  assert.equal(homeFor('consumer'), '/compute');
  assert.equal(homeFor('producer'), '/machines');
});

test('role-limited pages are only listed for those roles', () => {
  const control = WORKSPACES.find(w => w.id === 'control')!;
  const lab = WORKSPACES.find(w => w.id === 'lab')!;
  assert.ok(navFor(control, 'admin').some(i => i.path === '/incidents'));
  assert.ok(!navFor(control, 'auditor').some(i => i.path === '/incidents'));
  assert.deepEqual(['admin', 'operator', 'auditor'].map(role => navFor(control, role).some(i => i.path === '/control/builder')), [true, true, false]);
  assert.ok(!navFor(lab, 'consumer').some(i => i.path === '/platform/twin' || i.path === '/research' || i.path === '/capacity'));
  assert.ok(!navFor(lab, 'producer').some(i => i.path === '/jobs' || i.path === '/agreements'));
  assert.ok(navFor(lab, 'producer').some(i => i.path === '/capacity'));
  assert.ok(navFor(lab, 'auditor').some(i => i.path === '/platform/integrity'));
  assert.ok(!navFor(lab, 'operator').some(i => i.path === '/platform/integrity'));
});

test('routes resolve to their workspace and nav entry', () => {
  assert.equal(resolveRoute('/', 'operator'), '/control');
  assert.equal(resolveRoute('/market', 'operator'), '/market');
  assert.equal(workspaceFor('/compute/request', 'admin', 'control'), 'compute');
  assert.equal(workspaceFor('/control/builder', 'operator', 'compute'), 'control');
  assert.equal(workspaceFor('/platform/workloads', 'admin', 'compute'), 'compute', 'a page in two workspaces stays in the current one');
  assert.equal(workspaceFor('/platform/workloads', 'admin', 'lab'), 'compute', 'else the first workspace that lists it');
  assert.equal(workspaceFor('/campus/audit', 'researcher', 'compute'), 'lab');
  assert.equal(workspaceFor('/bookings/abc', 'consumer', 'compute'), 'lab');
  assert.equal(workspaceFor('/nowhere', 'consumer', 'compute'), 'compute');
  assert.equal(workspaceFor('/nowhere', 'consumer', 'machines'), 'compute', 'a workspace the role lacks is never kept');
  const compute = navFor(WORKSPACES[0], 'consumer');
  assert.equal(matchNav(compute, '/platform/workloads/w-123')?.path, '/platform/workloads');
  assert.equal(matchNav(compute, '/compute/request')?.path, '/compute/request');
});

test('each role opens only the pages it needs', async () => {
  const { mayOpen } = await import('../src/workspaces.ts');
  for (const page of ['/campus/audit', '/lab/evidence', '/research', '/control', '/platform/people'])
    for (const role of ['producer', 'consumer']) assert.equal(mayOpen(page, role), false, role + ' ' + page);
  assert.equal(mayOpen('/machines', 'producer'), true);
  assert.equal(mayOpen('/compute', 'producer'), false);
  assert.equal(mayOpen('/market', 'consumer'), true);
  assert.equal(mayOpen('/lab/evidence', 'researcher'), true);
  assert.equal(mayOpen('/platform/people', 'researcher'), false);
  assert.equal(mayOpen('/platform/people', 'admin'), true);
  assert.equal(mayOpen('/bookings/abc', 'consumer'), true, 'detail pages under an allowed list');
});

test('every workspace button opens a page the role may open', () => {
  for (const role of ['admin', 'operator', 'auditor', 'researcher', 'consumer', 'submitter', 'producer', 'reviewer'])
    for (const w of workspacesFor(role)) {
      const home = homeOf(w, role);
      assert.ok(mayOpen(home, role), `${role} → ${w.id} opens ${home}`);
      assert.equal(workspaceFor(home, role, w.id), w.id, `${role} → ${w.id} stays in ${w.id}`);
    }
  assert.equal(homeOf(WORKSPACES.find(w => w.id === 'lab')!, 'consumer'), '/explain');
});
