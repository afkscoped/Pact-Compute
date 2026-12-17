// The platform's state machines, as data, for the "How it works" diagrams and the per-page "Why?" panel.
// Mirrors the backend: workload statuses (platform/allocation.py, inventory.ACTIVE), node lifecycle (inventory.MOVES)
// and Nagios-style check states (platform/sentinel.py). Pure: node tests check it.

export type MState = { id: string; label: string; x: number; y: number; kind?: 'start' | 'final' | 'bad' };
export type MEdge = { from: string; to: string; label: string };
export type Machine = { id: string; title: string; states: MState[]; edges: MEdge[] };

export const WORKLOAD: Machine = {
  id: 'workload', title: 'Workload lifecycle',
  states: [
    { id: 'pending', label: 'pending', x: 0, y: 120, kind: 'start' },
    { id: 'admitted', label: 'admitted', x: 210, y: 120 },
    { id: 'running', label: 'running', x: 420, y: 120 },
    { id: 'succeeded', label: 'succeeded', x: 660, y: 20, kind: 'final' },
    { id: 'failed', label: 'failed', x: 660, y: 120, kind: 'bad' },
    { id: 'cancelled', label: 'cancelled', x: 660, y: 220, kind: 'final' },
    { id: 'preempting', label: 'preempting', x: 300, y: 260 },
    { id: 'suspending', label: 'suspending', x: 470, y: 330 },
    { id: 'suspended', label: 'suspended', x: 150, y: 360 },
    { id: 'stopping', label: 'stopping', x: 560, y: 260 },
    { id: 'expired', label: 'expired', x: 0, y: 260, kind: 'final' },
  ],
  edges: [
    { from: 'pending', to: 'admitted', label: 'scheduler finds room' },
    { from: 'admitted', to: 'running', label: 'agent / pod starts' },
    { from: 'running', to: 'succeeded', label: 'work done + verified' },
    { from: 'running', to: 'failed', label: 'error / failed challenge' },
    { from: 'running', to: 'preempting', label: 'quota reclaimed' },
    { from: 'preempting', to: 'pending', label: 'checkpoint, requeue' },
    { from: 'running', to: 'suspending', label: 'budget hit / suspend' },
    { from: 'suspending', to: 'suspended', label: 'checkpoint saved' },
    { from: 'suspended', to: 'pending', label: 'resume' },
    { from: 'running', to: 'stopping', label: 'cancel' },
    { from: 'stopping', to: 'cancelled', label: 'stopped' },
    { from: 'pending', to: 'cancelled', label: 'cancel' },
    { from: 'pending', to: 'expired', label: 'deadline passed' },
  ],
};

export const NODE: Machine = {
  id: 'node', title: 'GPU node lifecycle',
  states: [
    { id: 'requested', label: 'requested', x: 0, y: 80, kind: 'start' },
    { id: 'burn-in', label: 'burn-in', x: 190, y: 80 },
    { id: 'ready', label: 'ready', x: 380, y: 80 },
    { id: 'draining', label: 'draining', x: 570, y: 0 },
    { id: 'maintenance', label: 'maintenance', x: 380, y: 220 },
    { id: 'offline', label: 'offline', x: 570, y: 160, kind: 'bad' },
    { id: 'retired', label: 'retired', x: 0, y: 220, kind: 'final' },
  ],
  edges: [
    { from: 'requested', to: 'burn-in', label: 'agent enrolls' },
    { from: 'burn-in', to: 'ready', label: 'benchmark passes (L1)' },
    { from: 'ready', to: 'draining', label: 'drain: no new work' },
    { from: 'draining', to: 'ready', label: 'undrain' },
    { from: 'ready', to: 'maintenance', label: 'maintenance' },
    { from: 'maintenance', to: 'burn-in', label: 're-test' },
    { from: 'maintenance', to: 'retired', label: 'retire' },
    { from: 'ready', to: 'offline', label: 'no heartbeat 30 s' },
    { from: 'offline', to: 'ready', label: 'heartbeat back' },
  ],
};

export const CHECK: Machine = {
  id: 'check', title: 'Health check (Nagios semantics)',
  states: [
    { id: 'OK', label: 'OK', x: 0, y: 100, kind: 'start' },
    { id: 'SOFT', label: 'problem (SOFT)', x: 220, y: 100 },
    { id: 'HARD', label: 'problem (HARD) → alert', x: 460, y: 100, kind: 'bad' },
    { id: 'ACK', label: 'acknowledged', x: 460, y: 240 },
    { id: 'FLAP', label: 'flapping (alerts held)', x: 220, y: 240 },
  ],
  edges: [
    { from: 'OK', to: 'SOFT', label: 'check fails' },
    { from: 'SOFT', to: 'SOFT', label: 'retry (attempt n of max)' },
    { from: 'SOFT', to: 'OK', label: 'passes again: no alert' },
    { from: 'SOFT', to: 'HARD', label: 'max attempts reached' },
    { from: 'HARD', to: 'OK', label: 'RECOVERY alert' },
    { from: 'HARD', to: 'ACK', label: 'operator acknowledges' },
    { from: 'ACK', to: 'OK', label: 'recovers' },
    { from: 'OK', to: 'FLAP', label: 'state changes > 20 % of last 21' },
    { from: 'FLAP', to: 'OK', label: 'settles' },
  ],
};

/** The workload state each event moves to; events not listed (ChallengePassed, Reexecution, ...) keep the state. */
const EVENT_STATE: Record<string, string> = {
  Submitted: 'pending', Scheduled: 'admitted', Started: 'running', Requeued: 'pending', Evicted: 'pending', Resumed: 'pending',
  Suspended: 'suspended', Succeeded: 'succeeded', Failed: 'failed', Cancelled: 'cancelled', Expired: 'expired',
};

export type Step = { at: number; kind: string; message: string; state: string; moved: boolean };

/** Replays a workload's events (any order) through the lifecycle machine: the state after each event. */
export function replay(events: { at: number; kind: string; message: string; details?: Record<string, unknown> }[]): Step[] {
  let state = 'pending';
  return [...events].sort((a, b) => a.at - b.at).map(e => {
    const target = String(e.details?.target ?? '');
    const next = e.kind === 'StopRequested' ? ({ pending: 'preempting', suspended: 'suspending' } as Record<string, string>)[target] ?? 'stopping'
      : EVENT_STATE[e.kind] ?? state;
    const moved = next !== state;
    state = next;
    return { at: e.at, kind: e.kind, message: e.message, state, moved };
  });
}

/** Which state a Nagios check is in, as drawn in CHECK. */
export function checkState(c: { state: string; state_type: string; flapping: boolean; acknowledged: boolean }): string {
  if (c.flapping) return 'FLAP';
  if (c.state === 'OK' || c.state === 'PENDING') return 'OK';
  if (c.acknowledged) return 'ACK';
  return c.state_type === 'HARD' ? 'HARD' : 'SOFT';
}

export function counts(values: string[]): Record<string, number> {
  const out: Record<string, number> = {};
  for (const v of values) out[v] = (out[v] ?? 0) + 1;
  return out;
}

export type WhyTopic = { topic: 'fleet' | 'workloads' | 'workload' | 'quotas' | 'usage' | 'health' | 'people' | 'mine'; ref?: string };

/** The /api/v2/why topic that explains a console route; null for pages explained on the Explainable AI page instead. */
export function whyTopic(route: string): WhyTopic | null {
  const detail = route.match(/^\/platform\/workloads\/([^/]+)$/);
  if (detail) return { topic: 'workload', ref: detail[1] };
  const map: Record<string, WhyTopic['topic']> = {
    '/control': 'fleet', '/control/timeline': 'quotas', '/control/builder': 'fleet', '/platform/fleet': 'fleet', '/machines': 'fleet',
    '/platform/workloads': 'workloads', '/platform/allocations': 'quotas', '/platform/usage': 'usage', '/platform/health': 'health',
    '/platform/people': 'people', '/team': 'people', '/compute': 'mine', '/compute/cluster': 'mine', '/compute/request': 'mine', '/how': 'workloads',
    '/lab': 'fleet', '/lab/carbon': 'usage', '/platform/twin': 'fleet', '/platform/integrity': 'workloads',
  };
  if (route.startsWith('/platform/fleet/') || route.startsWith('/machines/')) return { topic: 'fleet' };
  return map[route] ? { topic: map[route] } : null;
}
