// Live feed client for the GPU platform console (no React, so it can be unit-tested with `node --test`).
// One EventSource on /api/v2/stream per tab. Notices only say "something changed"; pages refetch their scoped REST
// route. If the stream is unsupported, refused or keeps failing, the status becomes 'polling' and pages keep their
// original polling interval; the feed retries after a minute.

export type Topic = 'workload' | 'alert' | 'meter' | 'telemetry';
export type LiveStatus = 'connecting' | 'live' | 'polling';
export const TOPICS: Topic[] = ['workload', 'alert', 'meter', 'telemetry'];
export const MAX_FAILURES = 3;   // consecutive errors without a successful open
export const RETRY_MS = 60_000;  // try the stream again after falling back to polling
const CLOSED = 2;                // EventSource.CLOSED: the browser gave up (for example 401 or 429)

/** A live notice as the stream sends it: only a kind and the id of something the reader may already see. */
export type Notice = { topic: Topic; kind: string; id: string; at: number };

export function parseNotice(topic: Topic, data: string | undefined, now: () => number = Date.now): Notice | null {
  try {
    const body = JSON.parse(data ?? '');
    if (typeof body?.kind !== 'string' || typeof body?.id !== 'string') return null;
    return { topic, kind: body.kind, id: body.id, at: now() };
  } catch { return null; }
}

/** Plain-English line for the ticker. */
export function describeNotice(notice: Notice): string {
  const short = notice.id.length > 12 ? notice.id.slice(0, 12) + '…' : notice.id;
  if (notice.topic === 'meter') return `Workload ${short}: new metering lines`;
  if (notice.topic === 'alert') return `Alert ${notice.kind.toLowerCase()} on ${short}`;
  const words = notice.kind.replace(/([a-z])([A-Z])/g, '$1 $2').toLowerCase();
  return `Workload ${short}: ${words}`;
}

export type SourceLike = {
  readyState: number;
  onopen: ((event: unknown) => void) | null;
  onerror: ((event: unknown) => void) | null;
  addEventListener(type: string, listener: (event: { data: string }) => void): void;
  close(): void;
};

/** While the stream is live, a page that listens to topics still polls, four times less often, for anything a notice
 *  does not cover (for example progress bars). Without the stream it polls exactly as before. */
export function pollEvery(status: LiveStatus, pollMs: number, listens: boolean): number {
  if (!pollMs) return 0;
  return status === 'live' && listens ? Math.min(pollMs * 4, 60_000) : pollMs;
}

/** Run `fn` at most once per `ms`; a call inside the quiet period runs once at its end, so the last change is shown. */
export function throttle(fn: () => void, ms: number, now: () => number = Date.now,
                         schedule: (run: () => void, delay: number) => unknown = setTimeout): () => void {
  let last = -Infinity;
  let pending = false;
  return () => {
    const wait = last + ms - now();
    if (wait <= 0) { last = now(); fn(); return; }
    if (pending) return;
    pending = true;
    schedule(() => { pending = false; last = now(); fn(); }, wait);
  };
}

export class LiveFeed {
  status: LiveStatus = 'connecting';
  private failures = 0;
  private source: SourceLike | null = null;
  private topicListeners = new Map<Topic, Set<() => void>>();
  private statusListeners = new Set<(status: LiveStatus) => void>();
  private noticeListeners = new Set<(notice: Notice) => void>();
  private open: () => SourceLike | null;
  private schedule: (run: () => void, delay: number) => unknown;

  constructor(open: () => SourceLike | null, schedule: (run: () => void, delay: number) => unknown = setTimeout) {
    this.open = open;
    this.schedule = schedule;
  }

  start(): void {
    this.failures = 0;
    const source = this.open();
    this.source = source;
    if (!source) { this.setStatus('polling'); return; }  // EventSource unsupported
    this.setStatus('connecting');
    source.onopen = () => { this.failures = 0; this.setStatus('live'); };
    source.onerror = () => {
      // A normal end of the server's window also lands here, and the browser reconnects with Last-Event-ID.
      this.failures += 1;
      if (source.readyState === CLOSED || this.failures >= MAX_FAILURES) this.fallBack();
    };
    // Signed out or suspended. Retry later: the console signs in again without reloading the page, and a retry while
    // still signed out costs one refused request a minute.
    source.addEventListener('end', () => this.fallBack());
    for (const topic of TOPICS) source.addEventListener(topic, event => this.emit(topic, event.data));
  }

  subscribe(topics: Topic[], listener: () => void): () => void {
    for (const topic of topics) {
      if (!this.topicListeners.has(topic)) this.topicListeners.set(topic, new Set());
      this.topicListeners.get(topic)!.add(listener);
    }
    return () => { for (const topic of topics) this.topicListeners.get(topic)?.delete(listener); };
  }

  /** Every notice with its parsed body (the console's live ticker). Telemetry ticks carry no kind and are skipped. */
  onNotice(listener: (notice: Notice) => void): () => void {
    this.noticeListeners.add(listener);
    return () => { this.noticeListeners.delete(listener); };
  }

  onStatus(listener: (status: LiveStatus) => void): () => void {
    this.statusListeners.add(listener);
    return () => { this.statusListeners.delete(listener); };
  }

  private emit(topic: Topic, data?: string): void {
    for (const listener of [...(this.topicListeners.get(topic) ?? [])]) listener();
    if (topic === 'telemetry' || !this.noticeListeners.size) return;
    const notice = parseNotice(topic, data);
    if (notice) for (const listener of [...this.noticeListeners]) listener(notice);
  }

  private fallBack(): void {
    this.source?.close();
    this.source = null;
    this.setStatus('polling');
    this.schedule(() => this.start(), RETRY_MS);
  }

  private setStatus(status: LiveStatus): void {
    if (status === this.status) return;
    this.status = status;
    for (const listener of [...this.statusListeners]) listener(status);
  }
}
