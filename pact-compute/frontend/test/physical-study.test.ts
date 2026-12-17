import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const read = (path: string) => readFileSync(new URL(path, import.meta.url), 'utf8');
test('the published study reconciles with its anonymized physical job register', () => {
  const html = read('../physical-study.html');
  const rows = Array.from(html.split('<th>Receipts</th>')[1].split('</tbody>')[0].matchAll(/<tr>(.*?)<\/tr>/g),
    match => Array.from(match[1].matchAll(/<td>(.*?)<\/td>/g), cell => Number(cell[1])));
  assert.equal(rows.length, 21);
  for (const row of rows) {
    assert.equal(row[5], Math.floor(row[4] / 1000));
    assert.ok(row[3] <= row[2]);
  }
  const sum = (i: number) => rows.reduce((n, row) => n + row[i], 0);
  assert.ok(html.includes(sum(1) + ' receipts passed'));
  assert.ok(html.includes('Of ' + sum(2) + ' complete ten-second intervals, ' + sum(3) + ' were billable'));
  assert.ok(html.includes('<strong>' + sum(3) + ' </strong>'));
  assert.doesNotMatch(html, /<script|enroll_|\.ts\.net|sashank-rtx|nithesh-gtx|lab-rtx|GPU-[a-f0-9]{8}/i);
  assert.ok(read('../src/evidence.tsx').includes('/assets/physical-study.html'));
  assert.ok(read('../build.mjs').includes('dist/assets/physical-study.html'));
});
