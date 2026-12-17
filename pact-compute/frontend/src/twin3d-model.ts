// The 3D digital twin's scene model: what each GPU shows (state, fill, label) and where it stands, built from the live
// fleet (/api/v2/fleet + /workloads) or from a recorded twin run (/api/v2/twin/runs/{id}/timeline) at one moment.
// Pure functions, no React or three.js, so the counts the scene draws can be tested against the data it came from.

export type GpuState = 'idle' | 'busy' | 'borrowed' | 'reclaimed' | 'suspect' | 'unhealthy';
export const STATES: GpuState[] = ['idle', 'busy', 'borrowed', 'reclaimed', 'suspect', 'unhealthy'];
export const STATE_COLOR: Record<GpuState, string> = {
  idle: '#94a3b8', busy: '#2563eb', borrowed: '#f97316', reclaimed: '#a855f7', suspect: '#eab308', unhealthy: '#dc2626',
};
export const STATE_TEXT: Record<GpuState, string> = {
  idle: 'Idle: no work on it.',
  busy: 'Busy: running work inside its project\'s quota.',
  borrowed: 'Borrowed: running work beyond its project\'s quota, on capacity nobody else needed. It is taken back first.',
  reclaimed: 'Reclaimed: taken back from borrowed work for a project still under its quota (replay: in the last 5 minutes; live: the owner reclaimed the machine).',
  suspect: 'Suspect: a check failed (live) or verification caught its node billing for work it did not do (replay). It is watched or quarantined.',
  unhealthy: 'Unhealthy: failed, offline, in maintenance or a duplicate registration. Nothing is placed on it.',
};

export type Provenance = 'real' | 'calibrated simulation' | 'simulated';
export type SceneJob = { id: string; name: string; project: string; kind: string; profile: string; units: number; borrowed: boolean; status: string; since?: number };
export type SceneGpu = {
  key: string; pool: string; node: string; nodeLabel: string; index: number; model: string; provenance: Provenance; state: GpuState;
  units: number; jobs: SceneJob[]; health: string; trust: number | null; metrics: Record<string, number | undefined>; why: string[];
};
export type SceneNode = { id: string; label: string; provenance: Provenance; state: string; gpus: SceneGpu[] };
export type ScenePool = { name: string; nodes: SceneNode[] };
export type QueueBar = { project: string; waiting: number; waitingUnits: number; runningUnits: number; borrowedUnits: number; quota: number | null };
export type Scene = { pools: ScenePool[]; gpus: SceneGpu[]; queues: QueueBar[]; caption: string; events: string[] };

export function countStates(scene: Pick<Scene, 'gpus'>): Record<GpuState, number> {
  const out = Object.fromEntries(STATES.map(s => [s, 0])) as Record<GpuState, number>;
  for (const g of scene.gpus) out[g.state]++;
  return out;
}

const units = (profile: string) => profile.startsWith('fraction-') ? Number(profile.slice(9)) : 1;
const round = (v: number, n = 3) => Math.round(v * 10 ** n) / 10 ** n;

function finish(pools: ScenePool[], queues: QueueBar[], caption: string, events: string[] = []): Scene {
  return { pools, gpus: pools.flatMap(p => p.nodes.flatMap(n => n.gpus)), queues: queues.sort((a, b) => a.project.localeCompare(b.project)), caption, events };
}

// ------------------------------------------------------------------------------------------------ live fleet

export type LiveGpu = { id: string; index: number; model: string; health: string; reputation: number; perf_factor?: number; perf_source?: string;
  sybil?: string | null; metrics?: Record<string, number | undefined> | null; passport?: Record<string, unknown> | null;
  workloads?: { id: string; name: string; units: number; profile: string; status: string }[] };
export type LiveNode = { id: string; name: string; pool: string; provenance: string; state: string; reclaimed?: boolean; gpus: LiveGpu[] };
export type LiveWorkload = { id: string; name: string; status: string; project: string | null; kind: string; profile: string; count: number; units: number;
  over_quota: boolean; created_at?: number; started_at?: number | null };

const DOWN = ['offline', 'maintenance', 'retired', 'requested'];
const QUEUED = ['pending', 'queued', 'suspended'];

export function provenanceOf(node: { provenance: string }, gpu: { passport?: Record<string, unknown> | null }): Provenance {
  if (node.provenance === 'real') return 'real';
  const p = gpu.passport ?? {};
  return p.calibration || p.calibrated ? 'calibrated simulation' : 'simulated';
}

export function liveState(node: LiveNode, gpu: LiveGpu, jobs: { borrowed: boolean }[]): GpuState {
  if (gpu.health === 'failed' || gpu.sybil || DOWN.includes(node.state)) return 'unhealthy';
  if (node.reclaimed || node.state === 'reclaimed') return 'reclaimed';
  if (gpu.health && gpu.health !== 'ok') return 'suspect';
  if (jobs.some(j => j.borrowed)) return 'borrowed';
  return jobs.length ? 'busy' : 'idle';
}

export function buildLive(nodes: LiveNode[], workloads: LiveWorkload[]): Scene {
  const byId = new Map(workloads.map(w => [w.id, w]));
  const pools = new Map<string, ScenePool>();
  for (const node of [...nodes].sort((a, b) => a.pool.localeCompare(b.pool) || a.id.localeCompare(b.id))) {
    const pool = pools.get(node.pool) ?? { name: node.pool, nodes: [] };
    pools.set(node.pool, pool);
    const provenance = node.provenance === 'real' ? 'real' : 'simulated';
    pool.nodes.push({ id: node.id, label: node.name || node.id, provenance, state: node.state, gpus: node.gpus.map(gpu => {
      const jobs: SceneJob[] = (gpu.workloads ?? []).map(w => {
        const full = byId.get(w.id);
        return { id: w.id, name: w.name, project: full?.project ?? 'not visible to you', kind: full?.kind ?? '', profile: w.profile ?? 'whole', units: w.units,
                 borrowed: Boolean(full?.over_quota), status: w.status, since: full?.started_at ?? undefined };
      });
      const state = liveState(node, gpu, jobs);
      const why = jobs.map(j => j.borrowed
        ? `${j.name} borrowed this GPU: its project was at its quota, so it runs on idle capacity and is reclaimed first.`
        : `${j.name} runs inside its project's quota.`);
      return { key: gpu.id, pool: node.pool, node: node.id, nodeLabel: node.name || node.id, index: gpu.index, model: gpu.model, provenance: provenanceOf(node, gpu),
               state, units: round(jobs.reduce((s, j) => s + j.units, 0)), jobs, health: gpu.health, trust: gpu.reputation ?? null,
               metrics: { ...(gpu.metrics ?? {}), perf_factor: gpu.perf_factor }, why };
    }) });
  }
  const queues = new Map<string, QueueBar>();
  const bar = (project: string) => queues.get(project) ?? queues.set(project, { project, waiting: 0, waitingUnits: 0, runningUnits: 0, borrowedUnits: 0, quota: null }).get(project)!;
  for (const w of workloads) {
    const b = bar(w.project ?? 'unknown');
    if (QUEUED.includes(w.status)) { b.waiting++; b.waitingUnits = round(b.waitingUnits + w.units); }
    else { b.runningUnits = round(b.runningUnits + w.units); if (w.over_quota) b.borrowedUnits = round(b.borrowedUnits + w.units); }
  }
  const scene = finish([...pools.values()], [...queues.values()], '');
  const c = countStates(scene);
  const real = scene.gpus.filter(g => g.provenance === 'real').length;
  scene.caption = `${scene.gpus.length} GPUs in ${scene.pools.length} pool${scene.pools.length === 1 ? '' : 's'} (${real} real, ${scene.gpus.length - real} simulated): `
    + `${c.busy + c.borrowed} working (${c.borrowed} on borrowed capacity), ${c.idle} idle, ${c.suspect + c.unhealthy + c.reclaimed} not fully available. `
    + `${scene.queues.reduce((s, q) => s + q.waiting, 0)} workloads wait.`;
  return scene;
}

// ------------------------------------------------------------------------------------------------ replay of a twin run

export type Timeline = {
  version: number; horizon_s: number; cycle_s: number; capacity_gpus: number; name?: string;
  nodes: { id: string; catalog_id: string; gpus: number; source_model: string }[];
  tenants: { name: string; quota: number }[];
  jobs: [string, number, string, string, number, number][];  // id, tenant, kind, profile, count, arrival
  events: unknown[][];
  config?: Record<string, unknown>; summary?: Record<string, number>;
};

export const RECLAIM_FLASH_S = 300;
type Reclaim = { at: number; victim: number; by: number | null };

/** Replays the event log up to a moment. Moving forward continues from where it was; moving back starts again. */
export class Replayer {
  readonly tl: Timeline;
  readonly gpuCount: number;
  private cursor = 0;
  now = 0;
  jobState!: Uint8Array;  // 0 not arrived, 1 waiting, 2 running, 3 done
  jobGpus!: (number[] | null)[];
  jobBorrowed!: Uint8Array;
  jobSince!: Float64Array;
  jobStarts!: Uint16Array;
  gpuJobs!: Set<number>[];
  gpuDown!: (string | null)[];
  gpuReclaim!: (Reclaim | null)[];
  counters = { arrived: 0, started: 0, finished: 0, reclaimed: 0, priority: 0, failures: 0 };
  recent: string[] = [];

  constructor(tl: Timeline) {
    this.tl = tl;
    this.gpuCount = tl.nodes.reduce((s, n) => s + n.gpus, 0);
    this.reset();
  }

  private reset() {
    const n = this.tl.jobs.length;
    this.cursor = 0; this.now = 0;
    this.jobState = new Uint8Array(n); this.jobGpus = new Array(n).fill(null); this.jobBorrowed = new Uint8Array(n);
    this.jobSince = new Float64Array(n); this.jobStarts = new Uint16Array(n);
    this.gpuJobs = Array.from({ length: this.gpuCount }, () => new Set<number>());
    this.gpuDown = new Array(this.gpuCount).fill(null); this.gpuReclaim = new Array(this.gpuCount).fill(null);
    this.counters = { arrived: 0, started: 0, finished: 0, reclaimed: 0, priority: 0, failures: 0 };
    this.recent = [];
  }

  seek(t: number) {
    if (t < this.now) this.reset();
    const ev = this.tl.events;
    let pendingReclaim: Reclaim[] = [];
    while (this.cursor < ev.length && (ev[this.cursor][0] as number) <= t) {
      const e = ev[this.cursor++];
      const at = e[0] as number, code = e[1] as string, i = e[2] as number;
      if (pendingReclaim.length && at !== pendingReclaim[0].at) pendingReclaim = [];
      const name = this.tl.jobs[i]?.[0];
      if (code === 'A') { this.jobState[i] = 1; this.jobSince[i] = at; this.counters.arrived++; this.note(at, `${name} (${this.tl.jobs[i][2]}) arrived and queued`); }
      else if (code === 'S') {
        const gids = e[3] as number[];
        this.jobState[i] = 2; this.jobGpus[i] = gids; this.jobBorrowed[i] = e[4] ? 1 : 0; this.jobSince[i] = at; this.jobStarts[i]++;
        this.counters.started++;
        for (const g of gids) {
          this.gpuJobs[g].add(i);
          const r = pendingReclaim.find(x => x.at === at && this.gpuReclaim[g] === x);
          if (r) r.by = i;
        }
        this.note(at, `${name} placed on ${gids.length} GPU${gids.length > 1 ? 's' : ''}${e[4] ? ', borrowed beyond its quota' : ''}`);
      } else if (code === 'F' || code === 'P') {
        for (const g of this.jobGpus[i] ?? []) this.gpuJobs[g].delete(i);
        if (code === 'P' && e[3] === 'reclaim') {
          for (const g of this.jobGpus[i] ?? []) { const r = { at, victim: i, by: null }; this.gpuReclaim[g] = r; pendingReclaim.push(r); }
        }
        this.jobGpus[i] = null;
        if (code === 'F') { this.jobState[i] = 3; this.counters.finished++; this.note(at, `${name} finished`); }
        else {
          this.jobState[i] = 1; this.jobSince[i] = at;
          const why = e[3] as string;
          if (why === 'reclaim') this.counters.reclaimed++; else if (why === 'priority') this.counters.priority++;
          this.note(at, `${name} ${why === 'reclaim' ? 'was reclaimed for a project under its quota' : why === 'priority' ? 'gave way to higher-priority work of its project'
            : why === 'failure' ? 'lost its GPU to a failure' : 'stopped: its node was quarantined'}; back in the queue from its last checkpoint`);
        }
      } else if (code === 'D') { this.gpuDown[i] = e[3] as string; if (e[3] === 'failure') this.counters.failures++; this.note(at, `GPU ${i} out of service (${e[3]})`); }
      else if (code === 'U') { this.gpuDown[i] = null; this.note(at, `GPU ${i} repaired`); }
    }
    this.now = t;
    return this;
  }

  private note(at: number, text: string) {
    this.recent.push(`${hours(at)} · ${text}`);
    if (this.recent.length > 8) this.recent.shift();
  }

  gpuState(g: number): GpuState {
    if (this.gpuDown[g] === 'failure') return 'unhealthy';
    if (this.gpuDown[g] === 'quarantine') return 'suspect';
    const r = this.gpuReclaim[g];
    if (r && this.now - r.at <= RECLAIM_FLASH_S && this.gpuJobs[g].size) return 'reclaimed';
    if (!this.gpuJobs[g].size) return 'idle';
    return [...this.gpuJobs[g]].some(i => this.jobBorrowed[i]) ? 'borrowed' : 'busy';
  }
}

export function hours(seconds: number) {
  const h = Math.floor(seconds / 3600), m = Math.floor((seconds % 3600) / 60);
  return `${h}h${String(m).padStart(2, '0')}`;
}

export function buildReplay(r: Replayer): Scene {
  const tl = r.tl;
  const strategy = String(tl.config?.strategy ?? 'binpack');
  const pools = new Map<string, ScenePool>();
  const job = (i: number): SceneJob => {
    const [id, tenant, kind, profile] = tl.jobs[i];
    return { id, name: id, project: tl.tenants[tenant]?.name ?? String(tenant), kind, profile, units: units(profile), borrowed: Boolean(r.jobBorrowed[i]),
             status: 'running', since: r.jobSince[i] };
  };
  let g = 0;
  for (const node of tl.nodes) {
    const pool = pools.get(node.source_model) ?? { name: node.source_model, nodes: [] };
    pools.set(node.source_model, pool);
    const gpus: SceneGpu[] = [];
    for (let k = 0; k < node.gpus; k++, g++) {
      const jobs = [...r.gpuJobs[g]].map(job);
      const why: string[] = jobs.map(j => (strategy === 'spread' ? `${j.id} went to the least-loaded GPU that fits (spread placement).`
        : `${j.id} went to the fullest GPU it still fits (bin-packing), which keeps whole GPUs free for large jobs.`)
        + (j.borrowed ? ' Its project was over its quota, so it borrows this capacity and is reclaimed first.' : ''));
      const rec = r.gpuReclaim[g];
      if (rec && r.now - rec.at <= RECLAIM_FLASH_S) {
        why.push(`At ${hours(rec.at)} this GPU was taken back from ${tl.jobs[rec.victim][0]} (${tl.tenants[tl.jobs[rec.victim][1]]?.name}, borrowed)`
          + (rec.by != null ? ` for ${tl.jobs[rec.by][0]} (${tl.tenants[tl.jobs[rec.by][1]]?.name}, under quota).` : '.'));
      }
      if (r.gpuDown[g]) why.push(r.gpuDown[g] === 'failure' ? 'Failed (simulated hardware fault); jobs restart from their last checkpoint elsewhere.'
        : 'Quarantined: verification caught its node billing for work it did not do.');
      gpus.push({ key: `${node.id}:${k}`, pool: node.source_model, node: node.id, nodeLabel: node.id, index: k, model: node.catalog_id, provenance: 'simulated',
                  state: r.gpuState(g), units: round(jobs.reduce((s, j) => s + j.units, 0)), jobs,
                  health: r.gpuDown[g] === 'failure' ? 'failed' : r.gpuDown[g] === 'quarantine' ? 'quarantined' : 'ok',
                  trust: r.gpuDown[g] === 'quarantine' ? 0 : null, metrics: {}, why });
    }
    pool.nodes.push({ id: node.id, label: node.id, provenance: 'simulated', state: 'ready', gpus });
  }
  const queues: QueueBar[] = tl.tenants.map(t => ({ project: t.name, waiting: 0, waitingUnits: 0, runningUnits: 0, borrowedUnits: 0, quota: t.quota }));
  for (let i = 0; i < tl.jobs.length; i++) {
    const q = queues[tl.jobs[i][1]];
    const u = units(tl.jobs[i][3]) * tl.jobs[i][4];
    if (r.jobState[i] === 1) { q.waiting++; q.waitingUnits += u; }
    else if (r.jobState[i] === 2) { q.runningUnits += u; if (r.jobBorrowed[i]) q.borrowedUnits += u; }
  }
  for (const q of queues) { q.waitingUnits = round(q.waitingUnits); q.runningUnits = round(q.runningUnits); q.borrowedUnits = round(q.borrowedUnits); }
  const scene = finish([...pools.values()], queues, '', [...r.recent].reverse());
  const c = countStates(scene);
  const waiting = queues.reduce((s, q) => s + q.waiting, 0);
  scene.caption = `At ${hours(r.now)} of ${hours(tl.horizon_s)}: ${c.busy + c.borrowed + c.reclaimed} of ${scene.gpus.length} GPUs working`
    + ` (${c.borrowed} on borrowed capacity, ${c.reclaimed} just reclaimed), ${waiting} jobs waiting, ${r.counters.finished} finished.`
    + (c.unhealthy + c.suspect ? ` ${c.unhealthy} failed and ${c.suspect} quarantined.` : '');
  return scene;
}

// ------------------------------------------------------------------------------------------------ layout

export type Placed = { gpu: number; x: number; y: number; z: number; w: number; d: number; h: number };
export type Rack = { pool: string; x: number; z: number; w: number; d: number; h: number };
export const NODES_PER_RACK = 8;

/** Positions in scene units: pools front to back (z), racks left to right (x), nodes stacked in a rack (y), GPUs side by side. */
export function layout(scene: Scene) {
  const placed: Placed[] = [], racks: Rack[] = [];
  const nodeH = 0.55, slot = 0.32, rackGap = 0.7, poolGap = 2.2;
  let gpu = 0, z = 0, maxX = 0, maxY = 0;
  for (const pool of scene.pools) {
    const across = Math.min(8, Math.max(1, ...pool.nodes.map(n => n.gpus.length)));
    const rows = Math.max(1, ...pool.nodes.map(n => Math.ceil(n.gpus.length / across)));
    const rackW = across * slot + 0.2, rackD = rows * 0.55 + 0.3;
    pool.nodes.forEach((node, n) => {
      const rack = Math.floor(n / NODES_PER_RACK), level = n % NODES_PER_RACK;
      const x0 = rack * (rackW + rackGap), y = level * nodeH;
      if (level === 0) racks.push({ pool: pool.name, x: x0 + rackW / 2, z: z + rackD / 2, w: rackW, d: rackD, h: Math.min(NODES_PER_RACK, pool.nodes.length - n) * nodeH + 0.05 });
      node.gpus.forEach((g, k) => {
        const h = 0.06 + 0.4 * Math.min(1, g.units);
        placed.push({ gpu: gpu++, x: x0 + 0.1 + (k % across) * slot + slot / 2, y: y + 0.04, z: z + 0.15 + Math.floor(k / across) * 0.55 + 0.25, w: slot * 0.8, d: 0.42, h });
      });
      maxX = Math.max(maxX, x0 + rackW); maxY = Math.max(maxY, y + nodeH);
    });
    z += rackD + poolGap;
  }
  const size = Math.max(maxX, z, maxY, 2);
  return { placed, racks, center: [maxX / 2, maxY / 3, Math.max(0, z - poolGap) / 2] as [number, number, number], radius: size * 1.15 };
}
