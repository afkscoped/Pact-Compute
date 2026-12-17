// Data access for the GPU platform API (/api/v2), shared by the platform pages and the workspaces.
// Every view reads the same API the `pact` CLI uses, so what someone sees here can be checked from a terminal.
import { useCallback, useEffect, useState } from 'react';
import { toast } from 'sonner';
import { LiveFeed, pollEvery, throttle, type LiveStatus, type Notice, type SourceLike, type Topic } from './live';

export class ApiError extends Error {
  constructor(message: string, public status: number) { super(message); }
}

export async function v2<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  if (init.body) headers.set('Content-Type', 'application/json');
  const response = await fetch('/api/v2' + path, { ...init, headers });
  if (!response.ok) {
    const failure = await response.json().catch(() => ({}));
    const detail = typeof failure.detail === 'string' ? failure.detail
      : Array.isArray(failure.detail) ? failure.detail.map((entry: { msg: string }) => entry.msg).join(' · ') : 'Request failed (' + response.status + ').';
    throw new ApiError(detail, response.status);
  }
  const type = response.headers.get('Content-Type') ?? '';
  return (type.includes('json') ? response.json() : response.text()) as Promise<T>;
}

export const send = <T,>(method: string, path: string, body?: unknown) => v2<T>(path, { method, body: body === undefined ? undefined : JSON.stringify(body) });

// One live stream per tab (GET /api/v2/stream), opened the first time a view listens to it.
let feed: LiveFeed | null = null;
export function liveFeed() {
  if (!feed) {
    // The browser's EventSource has the small surface LiveFeed uses (SourceLike); its DOM handler types are just wider.
    feed = new LiveFeed(() => typeof EventSource === 'undefined' ? null : new EventSource('/api/v2/stream') as unknown as SourceLike);
    feed.start();
  }
  return feed;
}

export function useLiveStatus(enabled = true): LiveStatus {
  const [status, setStatus] = useState<LiveStatus>(() => enabled ? liveFeed().status : 'polling');
  useEffect(() => {
    if (!enabled) return;
    const hub = liveFeed();
    setStatus(hub.status);
    return hub.onStatus(setStatus);
  }, [enabled]);
  return status;
}

/** The last few live notices, newest first (the shell's ticker). */
export function useNotices(keep = 8): Notice[] {
  const [notices, setNotices] = useState<Notice[]>([]);
  useEffect(() => liveFeed().onNotice(notice => setNotices(list => [notice, ...list].slice(0, keep))), [keep]);
  return notices;
}

/** Load a v2 route. With `topics`, it also refreshes as soon as a matching live notice arrives; polling stays as the
 *  fallback (unchanged when the stream is down, four times slower while it is live). */
export function useV2<T>(path: string | null, pollMs = 0, topics: Topic[] = []) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const listens = topics.length > 0;
  const topicKey = topics.join(',');
  const status = useLiveStatus(listens);
  const every = pollEvery(status, pollMs, listens);
  const refresh = useCallback(async () => {
    if (!path) return;
    try { setData(await v2<T>(path)); setError(null); }
    catch (failure) { setError(failure instanceof ApiError ? failure : new ApiError(String(failure), 0)); }
  }, [path]);
  useEffect(() => {
    setData(null);
    void refresh();
  }, [refresh]);
  useEffect(() => {
    if (!every) return;
    const timer = window.setInterval(() => void refresh(), every);
    return () => window.clearInterval(timer);
  }, [refresh, every]);
  useEffect(() => {
    if (!topicKey || !path) return;
    return liveFeed().subscribe(topicKey.split(',') as Topic[], throttle(() => void refresh(), 1000));
  }, [refresh, topicKey, path]);
  return { data, error, refresh };
}

export async function act(label: string, run: () => Promise<unknown>, after?: () => void) {
  try { await run(); toast.success(label); after?.(); }
  catch (failure) { toast.error(failure instanceof Error ? failure.message : 'The request failed.'); }
}

// ------------------------------------------------------------------------------------------------ shared types

export type Me = { id: string; username: string; role: string; projects: { id: string; slug: string; name: string; role: string | null }[]; nodes?: NodeRow[] };
export type GpuMetrics = { util?: number; temp_c?: number; power_w?: number; mem_used_mib?: number; mem_free_mib?: number; sm_clock_mhz?: number };
export type Gpu = { id: string; index: number; model: string; catalog_id: string | null; vram_mib: number; sharing: string; mig_layout: string[]; health: string;
  perf_factor: number; perf_source: string; reputation: number; metrics: GpuMetrics | null; sybil: string | null; workloads?: { id: string; name: string; units: number; profile: string; status: string }[] };
export type NodeRow = { id: string; name: string; kind: string; provenance: string; lifecycle: string; state: string; pool: string; site: string; os: string | null;
  labels?: Record<string, string>;
  driver_version: string | null; cuda_version: string | null; last_seen: number; rtt_ms: number | null; reclaimed: boolean; gpus: Gpu[] };
export type Fleet = { nodes: NodeRow[]; summary: { nodes: number; gpus: number; allocated_units: number; online: number; real_gpus: number; simulated_gpus: number } };
export type Reason = { code: string; message: string } | null;
export type Workload = { batch_id?: string; batch?: { mode: string; rows: number | null; complete: boolean; coverage_valid: boolean;
  charged: number; disputed: number; manifest_sha256: string | null;
  parts: { job: string; start: number; end: number; status: string; complete: boolean; sha256: string | null }[] }; id: string; name: string; template: string; kind: string; status: string; project: string; member: string; profile: string; count: number;
  units: number; preemptible: boolean; placement: { gpu_id: string; node_id: string; units: number }[]; pending_reason: Reason; provenance: string; backend: string;
  created_at: number; started_at: number | null; finished_at: number | null; deadline_at?: number | null; runtime_s: number | null; progress: { fraction?: number; metric?: string; value?: number; thermal_state?: string; temp_c?: number | null; limit_c?: number | null; batch_size?: number; pacing?: string };
  hold_cents: number; charged_cents: number; disputed_cents: number; over_quota: boolean; attempts: number; message: string;
  events?: { at: number; kind: string; message: string }[] };
export type Template = { id: string; title: string; kind: string; description: string; min_vram_mib: number; metric: string; minutes?: [number, number] };
export type Queue = { name: string; quota: number; limit: number; weight: number; used: number; pool: string | null } | null;
export type Dept = { id: string; slug: string; name: string; queue: Queue; projects: { id: string; slug: string; name: string; queue: Queue; members: { username: string; role: string }[]; grants: Queue[] }[] };
export type Grant = { id: string; project: string; project_id: string; member: string | null; pool: string; profile: string; count: number; gpu_units: number;
  starts_at: number; ends_at: number; preemptible: boolean; status: string; reason: string; seconds_left: number | null; extensions: number };
export type Budget = { id: string; scope_type: string; scope_id: string; period: string; limit_cents: number; spent_cents: number; burn_cents_hour: number; hard_action: string;
  soft_thresholds: number[]; limit_at: number | null; before_period_end: boolean | null; period_ends_at: number | null };
export type ProjectCredits = { id: string; slug: string; name: string; credits: { balance_cents: number; held_cents: number; burn_cents_per_hour: number; hours_left: number | null; exhausted_at: number | null } };
export type Check = { id: string; host: string; service: string; state: string; state_type: string; attempt: number; max_attempts: number; output: string; flapping: boolean; acknowledged: boolean; ack_by: string | null };
export type Health = { counts: Record<string, number>; problems: Check[]; alerts: { id: string; at: number; host: string; service: string; kind: string; state: string; message: string; suppressed: boolean }[] };
export type Estimate = { template: string; kind: string; profile: string; count: number; units: number; pool: string | null; max_seconds: number;
  rate_cents_hour: number; borrowed_rate_cents_hour: number; max_cost_cents: number; available_cents: number; affordable: boolean;
  pool_gpus: number; suitable_gpus: number; free_units: number; waiting_ahead: number; queue: { name: string; quota: number; used: number }; borrowed: boolean;
  outlook: 'now' | 'queued' | 'no_capacity'; message: string };
export type NodeDetail = NodeRow & { checks: Check[]; workloads: Workload[]; earned_cents: number };

// ------------------------------------------------------------------------------------------------ formatting

export const credits = (cents: number | null | undefined) => cents == null ? '—' : (cents / 100).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 });
export const ago = (ts: number | null | undefined) => !ts ? 'never' : (s => s < 90 ? Math.round(s) + ' s ago' : s < 5400 ? Math.round(s / 60) + ' min ago' : Math.round(s / 3600) + ' h ago')(Date.now() / 1000 - ts);
export const hoursText = (s: number | null | undefined) => s == null ? '—' : s < 3600 ? Math.round(s / 60) + ' min' : (Math.round(s / 360) / 10) + ' h';
export const READ_ALL = ['admin', 'operator', 'auditor'];
