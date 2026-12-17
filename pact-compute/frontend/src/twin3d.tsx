// 3D digital twin (#/platform/twin3d): the fleet as racks of GPUs, live or replayed from a recorded twin run.
// The scene model is twin3d-model.ts (tested); three.js loads only with the 3D view (twin3d-scene.tsx). A 2D grid shows
// the same scene for keyboards, screen readers, and machines without WebGL.
import { Component, lazy, Suspense, useEffect, useMemo, useRef, useState, type KeyboardEvent, type ReactNode } from 'react';
import { Pause, Play, RotateCcw } from 'lucide-react';
import { Empty, Notice, Page, Panel } from './shared';
import { Button } from './ui';
import { Badge } from './ui/kit';
import { cn } from './lib/cn';
import { READ_ALL, useV2 } from './v2';
import { buildLive, buildReplay, countStates, hours, Replayer, STATE_COLOR, STATE_TEXT, STATES, type GpuState, type LiveNode, type LiveWorkload, type Scene,
  type SceneGpu, type Timeline } from './twin3d-model';
import type { ViewCommand } from './twin3d-scene';

const Canvas3D = lazy(() => import('./twin3d-scene'));
export const TWIN3D_ROLES = [...READ_ALL, 'researcher'];

type RunRow = { id: string; status: string; created_at: number; base: Record<string, unknown>; variants: { name: string }[]; fleet: boolean; completed: number };
type RunDoc = { id: string; status: string; results?: { name: string; timeline?: { events: number } | null; capacity_gpus: number }[] };

function webgl() {
  try {
    const c = document.createElement('canvas');
    return Boolean(c.getContext('webgl2') || c.getContext('webgl'));
  } catch { return false; }
}

class SceneBoundary extends Component<{ onFail: () => void; children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() { return { failed: true }; }
  componentDidCatch() { this.props.onFail(); }
  render() { return this.state.failed ? null : this.props.children; }
}

export function Twin3DPage({ role, runId }: { role: string; runId?: string }) {
  const [mode, setMode] = useState<'live' | 'replay'>(runId ? 'replay' : 'live');
  const canGl = useMemo(webgl, []);
  const [view, setView] = useState<'3d' | '2d'>(canGl ? '3d' : '2d');
  const [glFailed, setGlFailed] = useState(!canGl);
  if (!TWIN3D_ROLES.includes(role)) return <Page title="3D digital twin"><Notice>This view is for administrators, operators, auditors and researchers.</Notice></Page>;
  return <Page title="3D digital twin" subtitle="The GPU fleet as racks you can turn and click: live from the platform, or a recorded digital-twin run replayed step by step."
    action={<div className="button-row" role="group" aria-label="Mode and view">
      <Toggle value={mode} options={[['live', 'Live fleet'], ['replay', 'Replay a twin run']]} onChange={v => setMode(v as 'live' | 'replay')} label="Mode" />
      <Toggle value={view} options={[['3d', '3D'], ['2d', '2D grid']]} onChange={v => setView(v as '3d' | '2d')} label="View" disabled={glFailed ? ['3d'] : []} />
    </div>}>
    {glFailed && <Notice type="info">This browser cannot draw WebGL, so the 2D grid is shown. It holds the same data.</Notice>}
    {mode === 'live' ? <LiveTwin view={glFailed ? '2d' : view} onGlFail={() => setGlFailed(true)} />
      : <ReplayTwin view={glFailed ? '2d' : view} onGlFail={() => setGlFailed(true)} initialRun={runId} />}
    <Guide />
  </Page>;
}

function Toggle({ value, options, onChange, label, disabled = [] }: { value: string; options: [string, string][]; onChange: (v: string) => void; label: string; disabled?: string[] }) {
  return <div className="inline-flex rounded-lg border border-border p-0.5" role="radiogroup" aria-label={label}>{options.map(([v, text]) =>
    <button key={v} type="button" role="radio" aria-checked={value === v} disabled={disabled.includes(v)} onClick={() => onChange(v)}
      className={cn('rounded-md px-2.5 py-1 text-[12.5px] font-semibold disabled:opacity-40', value === v ? 'bg-primary-soft text-text' : 'text-muted hover:text-text')}>{text}</button>)}</div>;
}

// ------------------------------------------------------------------------------------------------ live

function LiveTwin({ view, onGlFail }: { view: '3d' | '2d'; onGlFail: () => void }) {
  const { data: fleet, error } = useV2<{ nodes: LiveNode[]; summary: Record<string, number> }>('/fleet', 5000);
  const { data: workloads } = useV2<LiveWorkload[]>('/workloads?status=active&limit=1000', 5000);
  const scene = useMemo(() => fleet ? buildLive(fleet.nodes, workloads ?? []) : null, [fleet, workloads]);
  if (error) return <Notice>{error.message}</Notice>;
  if (!scene) return <p className="muted">Loading the fleet…</p>;
  if (!scene.gpus.length) return <Empty title="No GPUs yet">Enroll a machine or add simulated capacity on the fleet page.</Empty>;
  return <Explorer scene={scene} view={view} onGlFail={onGlFail} live />;
}

// ------------------------------------------------------------------------------------------------ replay

function ReplayTwin({ view, onGlFail, initialRun }: { view: '3d' | '2d'; onGlFail: () => void; initialRun?: string }) {
  const { data: runs, error } = useV2<RunRow[]>('/twin/runs');
  const [runId, setRunId] = useState<string | null>(initialRun ?? null);
  const [result, setResult] = useState(0);
  useEffect(() => { if (!runId && runs?.length) setRunId(runs.find(r => r.status === 'succeeded')?.id ?? null); }, [runs, runId]);
  const { data: doc } = useV2<RunDoc>(runId ? `/twin/runs/${runId}` : null);
  const { data: tl, error: tlError } = useV2<Timeline>(runId && doc?.status === 'succeeded' ? `/twin/runs/${runId}/timeline?result=${result}` : null);
  const replayer = useMemo(() => tl ? new Replayer(tl) : null, [tl]);
  const [t, setT] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(600);  // simulated seconds per real second
  useEffect(() => { setT(0); setPlaying(false); }, [replayer]);
  useEffect(() => {
    if (!playing || !replayer) return;
    const timer = window.setInterval(() => setT(v => {
      const next = Math.min(replayer.tl.horizon_s, v + speed / 5);
      if (next >= replayer.tl.horizon_s) setPlaying(false);
      return next;
    }), 200);
    return () => window.clearInterval(timer);
  }, [playing, speed, replayer]);
  const scene = useMemo(() => replayer ? buildReplay(replayer.seek(t)) : null, [replayer, t]);
  if (error) return <Notice>{error.status === 403 ? 'Your role cannot read twin runs.' : error.message}</Notice>;
  const pick = <div className="flex flex-wrap items-end gap-3">
    <label className="flex flex-col gap-1 text-[12.5px]"><span className="font-semibold text-muted">Twin run</span><select value={runId ?? ''} onChange={e => { setRunId(e.target.value || null); setResult(0); }}>
      <option value="">Choose a run…</option>
      {(runs ?? []).map(r => <option key={r.id} value={r.id} disabled={r.status !== 'succeeded'}>
        {r.id} · {r.fleet ? 'current fleet' : String(r.base.trace)} · {String(r.base.nodes)} nodes · {String(r.base.hours)} h{r.status !== 'succeeded' ? ` (${r.status})` : ''}</option>)}</select></label>
    {doc?.results && doc.results.length > 1 && <label className="flex flex-col gap-1 text-[12.5px]"><span className="font-semibold text-muted">Result</span><select value={result} onChange={e => setResult(Number(e.target.value))}>
      {doc.results.map((r, i) => <option key={i} value={i}>{r.name}</option>)}</select></label>}
    <a className="text-[12.5px]" href="#/platform/twin">Start a new run on the Digital twin page</a>
  </div>;
  if (!runs) return <p className="muted">Loading twin runs…</p>;
  if (!runs.length) return <Panel title="Replay timeline">{pick}<Empty title="No twin runs yet">Start one on the Digital twin page; every new run records a replay.</Empty></Panel>;
  return <>
    <Panel title="Replay timeline" subtitle="A recorded twin run, step by step: jobs arrive and queue, get placed, borrow idle GPUs and are reclaimed. Simulated.">
      {pick}
      {tlError && <Notice type="info">{tlError.status === 404 ? 'This run has no replay: it was made before replays were recorded, or it is still running. Start a new run.' : tlError.message}</Notice>}
      {replayer && <div className="mt-3 stack">
        <div className="flex flex-wrap items-center gap-3">
          <Button size="sm" variant="outline" onClick={() => { if (t >= replayer.tl.horizon_s) setT(0); setPlaying(!playing); }} aria-label={playing ? 'Pause' : 'Play'}>
            {playing ? <Pause size={14} /> : <Play size={14} />}{playing ? 'Pause' : 'Play'}</Button>
          <Button size="sm" variant="ghost" onClick={() => { setPlaying(false); setT(0); }}><RotateCcw size={14} />Start</Button>
          <label className="flex items-center gap-1.5 text-[12.5px]">Speed<select value={speed} onChange={e => setSpeed(Number(e.target.value))}>
            <option value={60}>1 min per second</option><option value={600}>10 min per second</option><option value={3600}>1 h per second</option></select></label>
          <span className="font-mono text-[12.5px] tabular-nums">{hours(t)} / {hours(replayer.tl.horizon_s)}</span>
        </div>
        <input type="range" min={0} max={replayer.tl.horizon_s} step={replayer.tl.cycle_s} value={t} onChange={e => { setPlaying(false); setT(Number(e.target.value)); }}
          aria-label="Simulated time" aria-valuetext={`${hours(t)} of ${hours(replayer.tl.horizon_s)}`} className="w-full" />
        <small className="muted">{String(replayer.tl.config?.trace ?? '')} · {replayer.tl.capacity_gpus} GPUs · {replayer.tl.tenants.length} projects with {replayer.tl.tenants[0]?.quota} GPUs quota each ·
          seed {String(replayer.tl.config?.seed ?? '')} · {replayer.counters.arrived} arrived, {replayer.counters.started} placements, {replayer.counters.finished} finished,
          {' '}{replayer.counters.reclaimed} reclaimed, {replayer.counters.priority} priority preemptions, {replayer.counters.failures} GPU failures so far.</small>
      </div>}
    </Panel>
    {scene && <Explorer scene={scene} view={view} onGlFail={onGlFail} live={false} playing={playing} />}
  </>;
}

// ------------------------------------------------------------------------------------------------ the scene, details and queues

function Explorer({ scene, view, onGlFail, live, playing = false }: { scene: Scene; view: '3d' | '2d'; onGlFail: () => void; live: boolean; playing?: boolean }) {
  const [selected, setSelected] = useState<number | null>(null);
  const [command, setCommand] = useState<ViewCommand | null>(null);
  const n = useRef(0);
  const counts = countStates(scene);
  const gpu = selected != null ? scene.gpus[selected] : null;
  useEffect(() => { if (selected != null && selected >= scene.gpus.length) setSelected(null); }, [scene, selected]);
  const send = (kind: ViewCommand['kind'], by: number) => setCommand({ kind, by, n: ++n.current });
  function onKey(e: KeyboardEvent) {
    const last = scene.gpus.length - 1, cur = selected ?? -1;
    const nodeStep = (dir: 1 | -1) => {
      const node = scene.gpus[Math.max(0, cur)]?.node;
      let i = Math.max(0, cur);
      while (i >= 0 && i <= last && scene.gpus[i].node === node) i += dir;
      return Math.min(last, Math.max(0, i));
    };
    const keys: Record<string, () => void> = {
      ArrowRight: () => setSelected(Math.min(last, cur + 1)), ArrowLeft: () => setSelected(Math.max(0, cur - 1)),
      ArrowDown: () => setSelected(nodeStep(1)), ArrowUp: () => setSelected(nodeStep(-1)), Home: () => setSelected(0), End: () => setSelected(last),
      Escape: () => setSelected(null), '[': () => send('rotate', -Math.PI / 12), ']': () => send('rotate', Math.PI / 12),
      '+': () => send('zoom', 0.85), '=': () => send('zoom', 0.85), '-': () => send('zoom', 1.18), '0': () => send('reset', 0),
    };
    const act = keys[e.key];
    if (act) { e.preventDefault(); act(); }
  }
  return <>
    <div className="grid gap-4 xl:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
      <Panel title="Cluster view" subtitle={live ? 'Live from the platform, refreshed every 5 seconds.' : 'Simulated: a digital-twin run, not real hardware.'}>
        <Legend counts={counts} live={live} />
        <div tabIndex={0} onKeyDown={onKey} role="group"
          aria-label="GPU cluster. Arrow keys move between GPUs (up and down jump a machine), Home and End go to the first and last, Escape clears. In 3D, [ and ] turn the view, + and - zoom, 0 resets."
          className="relative mt-2 rounded-xl border border-border bg-panel-2 outline-none focus-visible:ring-2 focus-visible:ring-primary">
          {view === '3d'
            ? <div className="h-[30rem]"><SceneBoundary onFail={onGlFail}><Suspense fallback={<p className="muted p-4">Loading the 3D view…</p>}>
                <Canvas3D scene={scene} selected={selected} onSelect={setSelected} command={command} /></Suspense></SceneBoundary></div>
            : <Grid2D scene={scene} selected={selected} onSelect={setSelected} />}
          {view === '3d' && <div className="pointer-events-none absolute bottom-2 left-3 text-[11.5px] text-muted">Drag to turn · wheel to zoom · click a GPU · keys: arrows, [ ], + −, 0</div>}
        </div>
        <p className="mt-2 text-[13px]" role="status" aria-live={playing ? 'off' : 'polite'}>{scene.caption}</p>
        <p className="text-[12px] text-muted">Pools, front to back: {scene.pools.map(p => `${p.name} (${p.nodes.length} machine${p.nodes.length === 1 ? '' : 's'})`).join(', ')}.
          {' '}Each frame is a rack of up to 8 machines; each block is one GPU.</p>
        {!live && scene.events.length > 0 && <ol className="mt-2 space-y-0.5 font-mono text-[11.5px] text-muted" aria-label="Latest events">{scene.events.map((e, i) => <li key={i}>{e}</li>)}</ol>}
      </Panel>
      <Panel title="Selected GPU" subtitle={gpu ? undefined : 'Click a GPU in the view, or focus the view and use the arrow keys.'}>
        {gpu ? <GpuDetail gpu={gpu} live={live} /> : <Empty title="Nothing selected" />}
      </Panel>
    </div>
    <Queues scene={scene} live={live} />
  </>;
}

function Legend({ counts, live }: { counts: Record<GpuState, number>; live: boolean }) {
  return <ul className="flex flex-wrap gap-x-3 gap-y-1 text-[12px]" aria-label="Colours">
    {STATES.map(s => <li key={s} className="flex items-center gap-1.5" title={STATE_TEXT[s]}>
      <span aria-hidden="true" className="inline-block h-3 w-3 rounded-sm" style={{ background: STATE_COLOR[s] }} />{s} <span className="tabular-nums text-muted">{counts[s]}</span></li>)}
    {live && <li className="flex items-center gap-1.5"><span aria-hidden="true" className="text-[#ca8a04]">◆</span>real GPU</li>}
    <li className="text-muted">Block height = share of the GPU in use</li>
  </ul>;
}

function Grid2D({ scene, selected, onSelect }: { scene: Scene; selected: number | null; onSelect: (i: number) => void }) {
  let i = 0;
  return <div className="max-h-[30rem] overflow-auto p-3 stack">{scene.pools.map(pool => <section key={pool.name}>
    <h3 className="text-[12px] font-semibold uppercase tracking-wide text-muted">Pool {pool.name}</h3>
    <div className="mt-1 space-y-1">{pool.nodes.map(node => <div key={node.id} className="flex items-center gap-2">
      <span className="w-40 truncate font-mono text-[11.5px]" title={node.label}>{node.label}</span>
      <div className="flex flex-wrap gap-1">{node.gpus.map(g => {
        const index = i++;
        return <button key={g.key} type="button" tabIndex={-1} onClick={() => onSelect(index)} aria-pressed={selected === index}
          aria-label={`GPU ${g.node} ${g.index}: ${g.state}, ${Math.round(g.units * 100)} % in use, ${g.provenance}`} title={`${g.nodeLabel} GPU ${g.index}: ${g.state}`}
          className={cn('relative h-7 w-7 overflow-hidden rounded border-2', selected === index ? 'border-sky-500' : 'border-transparent')} style={{ background: STATE_COLOR[g.state] + '40' }}>
          <span aria-hidden="true" className="absolute inset-x-0 bottom-0" style={{ height: `${Math.max(12, g.units * 100)}%`, background: STATE_COLOR[g.state] }} />
          {g.provenance === 'real' && <span aria-hidden="true" className="absolute right-0 top-0 text-[9px] leading-none text-[#ca8a04]">◆</span>}
        </button>;
      })}</div></div>)}</div>
  </section>)}</div>;
}

function GpuDetail({ gpu, live }: { gpu: SceneGpu; live: boolean }) {
  const first = gpu.jobs[0];
  const { data: work } = useV2<{ events?: { at: number; kind: string; message: string }[] }>(live && first ? `/workloads/${first.id}` : null);
  const placedBy = (work?.events ?? []).filter(e => ['Scheduled', 'Preempted', 'Reclaimed'].includes(e.kind)).slice(-3);
  const m = gpu.metrics;
  return <div className="stack text-[13px]">
    <div><strong className="font-mono">{gpu.nodeLabel} · GPU {gpu.index}</strong> <span className="text-muted">{gpu.model}</span></div>
    <div className="flex flex-wrap gap-1.5"><Badge tone={gpu.provenance === 'real' ? 'green' : 'gold'}>{gpu.provenance === 'real' ? 'real GPU' : gpu.provenance}</Badge>
      <span className="inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-semibold text-white" style={{ background: STATE_COLOR[gpu.state] }}>{gpu.state}</span>
      <Badge>pool {gpu.pool}</Badge></div>
    <p className="text-muted">{STATE_TEXT[gpu.state]}</p>
    <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1">
      <dt className="text-muted">In use</dt><dd>{Math.round(gpu.units * 100)} % of the GPU</dd>
      <dt className="text-muted">Health</dt><dd>{gpu.health}</dd>
      <dt className="text-muted">Trust</dt><dd>{gpu.trust == null ? 'not modelled in replay' : `${Math.round(gpu.trust * 100)} % (verification reputation)`}</dd>
      {live && <><dt className="text-muted">Now</dt><dd>{[m.util != null && `${Math.round(m.util)} % busy`, m.temp_c != null && `${Math.round(m.temp_c)} °C`, m.power_w != null && `${Math.round(m.power_w)} W`]
        .filter(Boolean).join(' · ') || 'no recent telemetry'}</dd>
        <dt className="text-muted">Speed</dt><dd>{m.perf_factor != null ? `${m.perf_factor.toFixed(2)}× the reference GPU` : '—'}</dd></>}
    </dl>
    <div><strong className="text-[12.5px]">Current work</strong>{!gpu.jobs.length ? <p className="muted">None.</p> :
      <ul className="mt-1 space-y-1">{gpu.jobs.map(j => <li key={j.id} className="rounded-lg border border-border p-2">
        <div className="flex flex-wrap items-center gap-1.5"><span className="font-mono text-[12px]">{live ? <a href={`#/platform/workloads/${j.id}`}>{j.name}</a> : j.name}</span>
          {j.borrowed && <Badge tone="gold">borrowed</Badge>}</div>
        <small className="muted">{j.project} · {j.kind || 'workload'} · {j.profile}{!live && j.since != null ? ` · since ${hours(j.since)}` : ''}</small></li>)}</ul>}</div>
    <div><strong className="text-[12.5px]">Why it is here</strong>
      <ul className="mt-1 list-disc space-y-1 pl-4">{gpu.why.map((w, i) => <li key={i}>{w}</li>)}
        {placedBy.map((e, i) => <li key={'e' + i}>{e.message}</li>)}
        {!gpu.why.length && !placedBy.length && <li className="muted">Nothing was placed here.</li>}</ul></div>
  </div>;
}

function Queues({ scene, live }: { scene: Scene; live: boolean }) {
  const max = Math.max(1, ...scene.queues.map(q => Math.max(q.runningUnits, q.waitingUnits, q.quota ?? 0)));
  return <Panel title="Queues by project" subtitle={live ? 'Active workloads you may see, by project.' : "Each project's waiting jobs and the GPUs it holds, against its quota."}>
    {!scene.queues.length ? <Empty title="No active work" /> : <ul className="stack">{scene.queues.map(q => <li key={q.project} className="grid gap-1 md:grid-cols-[10rem_1fr] md:items-center">
      <span className="truncate font-mono text-[12.5px]">{q.project}</span>
      <div className="stack gap-1">
        <div className="relative h-3 rounded bg-panel-2" role="img"
          aria-label={`${q.project}: ${q.runningUnits} GPUs running, ${q.borrowedUnits} of them borrowed${q.quota != null ? `, quota ${q.quota}` : ''}`}>
          <span className="absolute inset-y-0 left-0 rounded" style={{ width: `${(q.runningUnits - q.borrowedUnits) / max * 100}%`, background: STATE_COLOR.busy }} />
          <span className="absolute inset-y-0 rounded" style={{ left: `${(q.runningUnits - q.borrowedUnits) / max * 100}%`, width: `${q.borrowedUnits / max * 100}%`, background: STATE_COLOR.borrowed }} />
          {q.quota != null && <span aria-hidden="true" className="absolute -inset-y-0.5 w-0.5 bg-text" style={{ left: `${q.quota / max * 100}%` }} />}
        </div>
        <div className="relative h-2 rounded bg-panel-2" role="img" aria-label={`${q.project}: ${q.waiting} waiting, asking for ${q.waitingUnits} GPUs`}>
          <span className="absolute inset-y-0 left-0 rounded" style={{ width: `${Math.min(100, q.waitingUnits / max * 100)}%`, background: STATE_COLOR.idle }} />
        </div>
        <small className="muted">{q.runningUnits} GPUs running ({q.borrowedUnits} borrowed){q.quota != null ? ` · quota ${q.quota}` : ''} · {q.waiting} waiting for {q.waitingUnits} GPUs</small>
      </div></li>)}</ul>}
  </Panel>;
}

function Guide() {
  return <Panel title="How to read this">
    <ul className="grid gap-2 text-[13px] md:grid-cols-2">
      <li><strong>Blocks are GPUs.</strong> They sit in machines, machines sit in racks (the frames, up to 8 machines each), racks stand in rows by pool. In a replay the pools are the GPU models of the Alibaba trace.</li>
      <li><strong>Colour is the state.</strong> {STATES.map(s => STATE_TEXT[s]).join(' ')}</li>
      <li><strong>Height is how much of the GPU is in use.</strong> A flat block is idle; a half-height block runs a half-GPU slice. Several small jobs can share one GPU.</li>
      <li><strong>Real or simulated.</strong> A gold diamond marks a real GPU. Others are simulated; those tuned from a real GPU's measurements say "calibrated simulation". Every replay is simulated.</li>
      <li><strong>Borrowing and reclaim.</strong> A project may use idle GPUs beyond its quota (orange). When another project under its quota needs them, they are taken back (purple) and the borrowed job waits again, resuming from its last checkpoint.</li>
      <li><strong>Queues.</strong> The bars under the view show, per project, the GPUs it holds (blue inside quota, orange borrowed, the black tick is its quota) and the work waiting.</li>
      <li><strong>Keyboard.</strong> Focus the view: arrows move between GPUs, up and down jump a machine, Escape clears, [ and ] turn the 3D view, + and − zoom, 0 resets. The 2D grid shows the same scene.</li>
      <li><strong>Replay.</strong> Pick a twin run, press Play or drag the time slider. The events list says what just happened. The twin's own checks are in reports/twin-validation.</li>
    </ul>
  </Panel>;
}
