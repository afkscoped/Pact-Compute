import assert from 'node:assert/strict';
import { test } from 'node:test';
import { sharing } from '../src/sharing.ts';

test('weighted service conserves the parent clock at every quantum', () => {
  for (const quantum of [100,250,500]) for (const weight of [1,3]) {
    const {jobs, trace, idle, overhead, horizon} = sharing(quantum, weight, 70, 170, 5);
    assert.equal(jobs[0].service + jobs[1].service + idle + overhead,horizon);
    assert.ok(jobs.every(j=>j.rows > 0 && j.rows*j.step === j.service));
    assert.ok(Math.abs(jobs[0].service/weight-jobs[1].service) <= quantum+170);
    assert.ok(trace.every((t,i)=>!i || t.start >= trace[i-1].start+trace[i-1].duration));
    assert.ok(trace.some(t=>t.overrun>0));
  }
});
test('no incomplete steps, unsupported quantum or zero-duration spins', () => {
  assert.equal(sharing(100,1,50,50,0,49).fairness,null);
  assert.equal(sharing(100,1,50,50,0).fairness,1);
  assert.throws(()=>sharing(101,1,50,50,0));
  assert.throws(()=>sharing(100,1,0,50,0));
});
