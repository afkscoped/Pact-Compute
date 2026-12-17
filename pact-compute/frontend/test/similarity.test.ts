import { test } from 'node:test';
import assert from 'node:assert/strict';
import { rankImages } from '../src/similarity.ts';

test('cosine ranking ignores scale and excludes the query even with duplicate names', () => {
  const items = [[1,0],[0,1],[2,0],[-1,0]].map((embedding, row) => ({ row, name: 'sample', embedding }));
  assert.deepEqual(rankImages(items, 0).map(x => [x.row, x.score]), [[2,1],[1,0],[3,-1]]);
  assert.equal(rankImages(items, 1).length, 3);
});
test('invalid vectors do not produce misleading scores', () => {
  const items = [[1,0],[0,0],[NaN,1],[1]].map((embedding, row) => ({ row, name: 'x', embedding }));
  assert.deepEqual(rankImages(items, 0), []);
  assert.deepEqual(rankImages(items, 1), []);
});
