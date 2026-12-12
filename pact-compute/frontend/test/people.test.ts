import assert from 'node:assert/strict';
import { test } from 'node:test';
import { timeline } from '../src/people.ts';

const ev = (kind: string, at: number, details: Record<string, unknown> = {}) => ({ kind, at, ip: '10.0.0.7', user_agent: 'Firefox', details });

test('the timeline is newest first, in plain words, with where it came from', () => {
  const rows = timeline([ev('login_failed', 1, { reason: 'password' }), ev('login_ok', 3, { mfa: true }), ev('account_locked', 2)]);
  assert.deepEqual(rows.map(r => r.at), [3, 2, 1]);
  assert.equal(rows[0].text, 'Signed in with MFA');
  assert.equal(rows[0].tone, 'ok');
  assert.equal(rows[1].tone, 'bad');
  assert.equal(rows[2].text, 'Wrong username or password: password');
  assert.equal(rows[0].where, '10.0.0.7 · Firefox');
});

test('status changes, refusals and unknown kinds still read sensibly', () => {
  const rows = timeline([
    ev('status_suspended', 5, { by: 'admin', reason: 'left the lab' }),
    ev('status_active', 4, { by: 'admin' }),
    ev('login_blocked', 3, { reason: 'admin_mfa_required' }),
    ev('something_new', 2),
  ]);
  assert.equal(rows[0].text, 'Status set to suspended: left the lab (by admin)');
  assert.equal(rows[0].tone, 'bad');
  assert.equal(rows[1].tone, 'ok');
  assert.equal(rows[2].text, 'Sign-in refused: administrators must set up MFA first');
  assert.equal(rows[3].text, 'something new');
});
