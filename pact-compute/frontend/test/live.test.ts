import assert from 'node:assert/strict';
import { test } from 'node:test';
import { describeNotice, LiveFeed, MAX_FAILURES, parseNotice, pollEvery, RETRY_MS, throttle, type Notice, type SourceLike } from '../src/live.ts';

class FakeSource implements SourceLike {
  readyState = 0;
  onopen: ((event: unknown) => void) | null = null;
  onerror: ((event: unknown) => void) | null = null;
  closed = false;
  listeners = new Map<string, ((event: { data: string }) => void)[]>();
  addEventListener(type: string, listener: (event: { data: string }) => void) {
    this.listeners.set(type, [...(this.listeners.get(type) ?? []), listener]);
  }
  fire(type: string, data = '{}') { for (const l of this.listeners.get(type) ?? []) l({ data }); }
  close() { this.closed = true; this.readyState = 2; }
}

function harness() {
  const sources: FakeSource[] = [];
  const timers: { run: () => void; delay: number }[] = [];
  const feed = new LiveFeed(() => { const s = new FakeSource(); sources.push(s); return s; }, (run, delay) => timers.push({ run, delay }));
  return { feed, sources, timers };
}

test('pollEvery keeps the old interval unless the stream is live and the page listens', () => {
  assert.equal(pollEvery('polling', 5000, true), 5000);
  assert.equal(pollEvery('connecting', 5000, true), 5000);
  assert.equal(pollEvery('live', 5000, false), 5000);
  assert.equal(pollEvery('live', 5000, true), 20000);
  assert.equal(pollEvery('live', 30000, true), 60000);
  assert.equal(pollEvery('live', 0, true), 0);
});

test('notices reach only the listeners of their topic, and unsubscribe works', () => {
  const { feed, sources } = harness();
  feed.start();
  sources[0].onopen?.({});
  assert.equal(feed.status, 'live');
  const got: string[] = [];
  const off = feed.subscribe(['workload', 'meter'], () => got.push('page'));
  sources[0].fire('workload');
  sources[0].fire('alert');
  sources[0].fire('meter');
  off();
  sources[0].fire('workload');
  assert.deepEqual(got, ['page', 'page']);
});

test('a normal reconnect stays live; repeated failures fall back to polling and retry later', () => {
  const { feed, sources, timers } = harness();
  const statuses: string[] = [];
  feed.onStatus(s => statuses.push(s));
  feed.start();
  sources[0].onopen?.({});
  sources[0].onerror?.({});          // the server window ended; the browser reconnects
  sources[0].onopen?.({});
  assert.equal(feed.status, 'live');
  for (let i = 0; i < MAX_FAILURES; i++) sources[0].onerror?.({});
  assert.equal(feed.status, 'polling');
  assert.ok(sources[0].closed);
  assert.equal(timers.length, 1);
  assert.equal(timers[0].delay, RETRY_MS);
  timers[0].run();
  assert.equal(sources.length, 2);
  sources[1].onopen?.({});
  assert.equal(feed.status, 'live');
  assert.deepEqual(statuses, ['live', 'polling', 'connecting', 'live']);
});

test('a refused stream (closed by the browser) falls back at once', () => {
  const { feed, sources } = harness();
  feed.start();
  sources[0].readyState = 2;
  sources[0].onerror?.({});
  assert.equal(feed.status, 'polling');
});

test('signed out falls back to polling and retries, so signing in again in the same tab goes live', () => {
  const { feed, sources, timers } = harness();
  feed.start();
  sources[0].onopen?.({});
  sources[0].fire('end', '{"reason": "signed_out"}');
  assert.equal(feed.status, 'polling');
  assert.ok(sources[0].closed);
  assert.equal(timers.length, 1);
  assert.equal(timers[0].delay, RETRY_MS);
  timers[0].run();                     // the console signs in again without reloading the page
  sources[1].onopen?.({});
  assert.equal(feed.status, 'live');
  const none = new LiveFeed(() => null);
  none.start();
  assert.equal(none.status, 'polling');
});

test('throttle runs at once, then once at the end of a busy period', () => {
  let clock = 0;
  const runs: number[] = [];
  const queued: (() => void)[] = [];
  const t = throttle(() => runs.push(clock), 1000, () => clock, run => queued.push(run));
  t();
  clock = 100; t(); t(); t();
  assert.deepEqual(runs, [0]);
  assert.equal(queued.length, 1);
  clock = 1000; queued[0]();
  assert.deepEqual(runs, [0, 1000]);
});

test('the ticker gets parsed notices but no telemetry ticks or malformed bodies', () => {
  const { feed, sources } = harness();
  feed.start();
  const seen: Notice[] = [];
  const off = feed.onNotice(n => seen.push(n));
  sources[0].fire('workload', JSON.stringify({ kind: 'BudgetSuspend', id: 'w-1' }));
  sources[0].fire('telemetry', JSON.stringify({ at: 1 }));
  sources[0].fire('alert', 'not json');
  sources[0].fire('meter', JSON.stringify({ kind: 'Metered', id: 'w-2' }));
  off();
  sources[0].fire('workload', JSON.stringify({ kind: 'Started', id: 'w-3' }));
  assert.deepEqual(seen.map(n => [n.topic, n.kind, n.id]), [['workload', 'BudgetSuspend', 'w-1'], ['meter', 'Metered', 'w-2']]);
  assert.equal(describeNotice(seen[0]), 'Workload w-1: budget suspend');
  assert.equal(describeNotice(seen[1]), 'Workload w-2: new metering lines');
  assert.equal(parseNotice('alert', JSON.stringify({ kind: 'BUDGET' })), null);
  assert.equal(describeNotice(parseNotice('alert', JSON.stringify({ kind: 'BUDGET', id: 'check-9' }), () => 5)!), 'Alert budget on check-9');
});
