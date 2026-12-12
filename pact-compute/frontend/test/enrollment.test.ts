import assert from 'node:assert/strict';
import { test } from 'node:test';
import { enrollmentStage } from '../src/enrollment.ts';

const gpu = (model: string) => ({ model });

test('waits until the agent enrolls, then reports what it found', () => {
  assert.equal(enrollmentStage(null).key, 'waiting');
  assert.equal(enrollmentStage({ lifecycle: 'requested', state: 'requested', gpus: [] }).done, false);
  const checking = enrollmentStage({ lifecycle: 'burn-in', state: 'burn-in', gpus: [gpu('RTX 4050 Laptop GPU')] });
  assert.equal(checking.key, 'checking');
  assert.match(checking.text, /1 GPU \(RTX 4050 Laptop GPU\)/);
});

test('ready stops the wait; a silent agent asks for attention', () => {
  const ready = enrollmentStage({ lifecycle: 'ready', state: 'ready', gpus: [gpu('A'), gpu('A')] });
  assert.equal(ready.key, 'ready');
  assert.equal(ready.done, true);
  assert.match(ready.text, /2 GPUs \(A\)/);
  const offline = enrollmentStage({ lifecycle: 'ready', state: 'offline', gpus: [gpu('A')] });
  assert.equal(offline.key, 'attention');
  assert.equal(offline.done, false);
  assert.equal(enrollmentStage({ lifecycle: 'maintenance', state: 'maintenance', gpus: [] }).done, true);
});
