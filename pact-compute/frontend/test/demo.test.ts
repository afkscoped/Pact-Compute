import test from 'node:test';
import assert from 'node:assert/strict';
import { settle } from '../src/settle.ts';

test('maximum hold, release, refund and producer split in millicents', () => {
  assert.deepEqual(settle(90, 5), { hold:1200000, release:300000, refund:50000, net:850000, producer:680000, platform:170000 });
});
test('no accepted output, full refund and every permitted combination conserve credit', () => {
  for (let a=0; a<=120; a++) for (let r=0; r<=a; r++) {
    const s = settle(a,r);
    assert.equal(s.hold, s.release+s.refund+s.net);
    assert.equal(s.producer+s.platform,s.net);
    assert.equal(s.net,(a-r)*10000);
  }
  for (const a of [-1,121,1.1,NaN]) assert.throws(()=>settle(a,0));
  assert.throws(()=>settle(5,6));
});
