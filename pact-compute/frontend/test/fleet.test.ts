import { test } from 'node:test';
import assert from 'node:assert/strict';
import { gpuAlert } from '../src/fleet.ts';

test('only unhealthy GPUs get an alert border', () => {
  assert.equal(gpuAlert({ health: 'ok' }), null);           // the normal state: no amber border
  assert.equal(gpuAlert({ health: 'suspect' }), 'warning');
  assert.equal(gpuAlert({ health: 'failed' }), 'failed');
  assert.equal(gpuAlert({ health: 'ok', sybil: 'claimed by another node' }), 'failed');
});
