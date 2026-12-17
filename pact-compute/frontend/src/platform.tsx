// GPU platform console (/api/v2): fleet, workloads, allocations, people, usage, health, integrity and the digital twin.
// Every page reads the same API the `pact` CLI uses, so what an administrator sees here can be checked from a terminal.
import { LayerCards } from './checks';
import { lazy, Suspense, useEffect, useState, type FormEvent, type ReactNode } from 'react';
import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { toast } from 'sonner';
import { date, Empty, LinkButton, Notice, num, pct, Page, Panel, Status, TableScroll } from './shared';
import { Button, Card } from './ui';
import { Badge, Meter, Stat } from './ui/kit';
import { cn } from './lib/cn';
import { PoolSelect } from './pools';
import { act, ago, ApiError, credits, READ_ALL, send, useLiveStatus, useV2, type Budget, type Dept, type Fleet, type GpuMetrics, type Grant, type Health,
  type Me, type NodeRow, type ProjectCredits, type Queue, type Template, type Workload } from './v2';
import { enrollmentStage } from './enrollment';
import { timeline, type AuthEvent } from './people';
import { meterRows, meterSummary, type MeterLine } from './metering';
import { Check, Copy } from 'lucide-react';
import { AgreementsPage } from './agreements';
import { ReputationPage, SchedulerPage } from './governance';

const Twin3DPage = lazy(() => import('./twin3d').then(m => ({ default: m.Twin3DPage })));  // three.js stays out of this chunk

function LiveIndicator() {
  const status = useLiveStatus();
  return <p className="mb-2 flex items-center justify-end gap-1.5 text-[12px] text-muted" role="status" aria-live="polite">
    <span aria-hidden="true" className={cn('h-2 w-2 rounded-full', status === 'live' ? 'bg-success' : status === 'connecting' ? 'bg-warning' : 'bg-muted')} />
    {status === 'live' ? 'Live updates' : status === 'connecting' ? 'Connecting to live updates…' : 'Live updates unavailable: refreshing every few seconds'}</p>;
}

function Problem({ error }: { error: ApiError | null }) {
  if (!error) return null;
  return <Notice>{error.status === 403 ? 'Your role cannot open this view. ' + error.message : error.message}</Notice>;
}

// ------------------------------------------------------------------------------------------------ types

type Person = { id: string; username: string; role: string; full_name: string; email: string | null; status: string; mfa: boolean; last_login_at: number | null;
  last_login_ip: string | null; failed_logins: number; created_at: number };
type PersonDetailData = Person & { organization: string; sign_in_methods: string[]; password_changed_at: number | null; created_by: string | null;
  locked_until: number | null; failed_logins_24h: number; mfa_detail: { enabled: boolean; enrolled_at: number | null; recovery_codes_left: number };
  sessions: { id: string; created_at: number; last_seen: number; ip: string | null; user_agent: string | null; mfa: boolean; active: boolean }[];
  tokens: { id: string; name: string; prefix: string; scopes: string[]; created_at: number; expires_at: number | null; last_used_at: number | null; last_used_ip: string | null; revoked: boolean }[];
  ssh_keys: { id: string; name: string; fingerprint: string; created_at: number }[]; projects: { id: string; slug: string; name: string; role: string | null }[];
  auth_events: AuthEvent[] };
type UsageRow = { name: string; allocated_gpu_hours: number; used_gpu_hours: number; idle_gpu_hours: number; verified_gpu_hours: number; energy_kwh: number;
  carbon_kg: number; carbon_basis: string; metered_credits: number; charged_credits: number };
type Dispute = { id: string; workload_id: string; node_id: string; cents: number; reason: string; created_at: number };
type Finding = { kind: string; severity: string; subject: string; summary: string; evidence: Record<string, unknown> };
type TwinSummary = Record<string, number>;
type TwinResult = { name: string; capacity_gpus: number; trace: { trace: string }; summary: TwinSummary; wait_seconds: Record<string, { p50: number | null; p95: number | null; n: number }>;
  series: { t_h: number; allocated: number; running: number; pending: number }[]; integrity?: Record<string, number | null> };
type CarbonInterval = { start: number; end: number; intensity: number };
export type CarbonFeed = { source: 'live' | 'cached' | 'recorded'; note: string; unit: string; retrieved_at: number | null; intensity_now: number | null; cleanest: CarbonInterval | null; intervals: CarbonInterval[] };
type TwinRun = { id: string; status: string; created_at: number; created_by: string; base: Record<string, unknown>; variants: { name: string; overrides: Record<string, unknown> }[];
  results?: TwinResult[]; comparison?: Record<string, number | string>[]; error?: string; completed?: number; fleet: boolean };

function budgetOutlook(b: Budget) {
  if (!b.limit_cents) return 'No limit set.';
  if (b.spent_cents >= b.limit_cents) return 'Limit reached.';
  if (b.limit_at == null) return 'Not spending now, so no forecast.';
  return `At the current rate the limit is reached ${date(b.limit_at)}${b.period_ends_at == null ? '' : b.before_period_end ? ', before this period ends' : ', after this period ends'}.`;
}
const clock = (ts: number) => new Date(ts * 1000).toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' });

export function GridCarbon({ feed }: { feed: CarbonFeed | null }) {
  const tone = feed?.source === 'live' ? 'green' : feed?.source === 'cached' ? 'gold' : 'slate';
  return <Panel title="Grid carbon now" subtitle="Great Britain grid intensity from NESO's public forecast: how much CO₂ each kWh of GPU power causes, now and over the next 24 hours.">
    {!feed ? <p className="muted">Loading…</p> : <div className="grid gap-4 lg:grid-cols-[minmax(0,14rem)_1fr]">
      <div className="grid content-start gap-2">
        <div><span className="text-3xl font-semibold tabular-nums">{feed.intensity_now != null ? num(feed.intensity_now, 0) : '—'}</span> <span className="muted">{feed.unit}</span></div>
        <div><Badge tone={tone}>{feed.source}</Badge></div>
        <small className="muted">{feed.note}{feed.retrieved_at ? ` Fetched ${ago(feed.retrieved_at)}.` : ''}</small>
        {feed.cleanest && <small>Cleanest half hour ahead: <strong>{clock(feed.cleanest.start)}</strong> at {num(feed.cleanest.intensity, 0)} {feed.unit}.</small>}
      </div>
      {feed.intervals.length > 0 && <div className="h-48"><ResponsiveContainer><LineChart data={feed.intervals.map(i => ({ t: clock(i.start), g: i.intensity }))}>
        <CartesianGrid stroke="var(--border)" /><XAxis dataKey="t" stroke="var(--muted)" interval={7} /><YAxis stroke="var(--muted)" unit=" g" width={56} />
        <Tooltip contentStyle={tooltip} /><Line dataKey="g" name="gCO₂/kWh" stroke={palette[1]} dot={false} isAnimationActive={false} />
      </LineChart></ResponsiveContainer></div>}
    </div>}
  </Panel>;
}

const tooltip = { background: 'var(--panel-2)', border: '1px solid var(--border-strong)', borderRadius: 10, color: 'var(--text)' };
const palette = ['var(--primary)', 'var(--accent)', 'var(--warning)', 'var(--danger)', 'var(--success)', 'var(--muted)', 'var(--text-2)'];
const hours = (s: number | null | undefined) => s == null ? '—' : s < 3600 ? Math.round(s / 60) + ' min' : num(s / 3600, 1) + ' h';

function Field({ label, children, hint }: { label: string; children: ReactNode; hint?: string }) {
  return <label>{label}{children}{hint && <small className="muted">{hint}</small>}</label>;
}

// ------------------------------------------------------------------------------------------------ fleet

export function FleetPage({ role }: { role: string }) {
  const { data, error, refresh } = useV2<Fleet>('/fleet', 5000, ['telemetry', 'alert', 'workload']);
  const ops = ['admin', 'operator'].includes(role);
  return <Page title="GPU fleet" subtitle="Every node and GPU: real machines on the bridge agent or in the cluster, and simulated capacity for the twin.">
    <Problem error={error} />
    {data && <div className="mb-4 grid grid-cols-2 gap-3 lg:grid-cols-4">
      <Stat label="Nodes ready" value={`${data.summary.online} / ${data.summary.nodes}`} />
      <Stat label="GPUs" value={data.summary.gpus} hint={`${data.summary.real_gpus} real · ${data.summary.simulated_gpus} simulated`} />
      <Stat label="Allocated" value={num(data.summary.allocated_units, 2)} hint="GPU units in use (fractions and MIG slices count partly)" />
      <Stat label="Free" value={num(Math.max(0, data.summary.gpus - data.summary.allocated_units), 2)} hint="GPU units" />
    </div>}
    <Panel title="Nodes and GPUs" subtitle="Live utilisation, temperature and power from the agents (1 Hz), and what is running where.">
      {!data ? <p className="muted">Loading the fleet…</p> : !data.nodes.length ? <Empty title="No GPUs yet">Enroll a teammate's machine or add simulated capacity below.</Empty> :
        <div className="stack">{data.nodes.map(n => <NodeCard key={n.id} node={n} ops={ops} onChange={refresh} />)}</div>}
    </Panel>
    {ops && <AddCapacity onDone={refresh} />}
  </Page>;
}

function NodeCard({ node, ops, onChange }: { node: NodeRow; ops: boolean; onChange: () => void }) {
  const lifecycle = (target: string) => act(`${node.id}: ${target}`, () => send('POST', `/nodes/${node.id}/lifecycle`, { target, reason: 'from the console' }), onChange);
  return <Card className="p-4">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <div className="flex flex-wrap items-center gap-2"><strong className="font-mono text-[13px]">{node.id}</strong>
        <Badge tone={node.provenance === 'real' ? 'blue' : 'slate'}>{node.kind === node.provenance ? node.kind : `${node.kind} · ${node.provenance}`}</Badge><Status value={node.state} />
        {node.reclaimed && <Badge tone="gold">owner reclaimed</Badge>}
        <span className="text-xs text-muted">pool {node.pool} · {node.site} · {node.os ?? 'os ?'} · driver {node.driver_version ?? '?'} · CUDA {node.cuda_version ?? '?'} · seen {ago(node.last_seen)}{node.rtt_ms != null ? ` · RTT ${num(node.rtt_ms, 0)} ms` : ''}</span></div>
      {ops && <div className="button-row">
        {node.lifecycle !== 'draining' && <Button size="sm" variant="outline" onClick={() => void lifecycle('draining')}>Drain</Button>}
        {node.lifecycle !== 'ready' && <Button size="sm" variant="outline" onClick={() => void lifecycle('ready')}>Mark ready</Button>}
        {node.lifecycle !== 'maintenance' && <Button size="sm" variant="ghost" onClick={() => void lifecycle('maintenance')}>Maintenance</Button>}
      </div>}
    </div>
    <TableScroll label="GPUs of this node" className="mt-3"><table><thead><tr><th>GPU</th><th>Sharing</th><th>Health</th><th>Trust</th><th>Util</th><th>Temp</th><th>Power</th><th>Memory</th><th>Running</th></tr></thead>
      <tbody>{node.gpus.map(g => {
        const m = g.metrics ?? {};
        const memTotal = (m.mem_used_mib ?? 0) + (m.mem_free_mib ?? 0);
        return <tr key={g.id}>
          <td><strong className="text-[13px]">{g.index}: {g.model}</strong><small>{num(g.vram_mib / 1024, 0)} GB · perf ×{num(g.perf_factor, 2)} ({g.perf_source})</small></td>
          <td>{g.sharing}{g.mig_layout?.length ? <small>{g.mig_layout.join(', ')}</small> : null}</td>
          <td><Status value={g.health} />{g.sybil && <span title={g.sybil}><Badge tone="red">duplicate GPU</Badge><small>{g.sybil}</small></span>}</td>
          <td><Meter value={g.reputation} warn={2} /> <small className="inline">{num(g.reputation * 100, 0)}%</small></td>
          <td>{m.util != null ? <><Meter value={m.util / 100} /> {num(m.util, 0)}%</> : '—'}</td>
          <td className={cn((m.temp_c ?? 0) >= 83 && 'text-warning')}>{m.temp_c != null ? num(m.temp_c, 0) + ' °C' : '—'}</td>
          <td>{m.power_w != null ? num(m.power_w, 0) + ' W' : '—'}</td>
          <td>{memTotal ? `${num((m.mem_used_mib ?? 0) / 1024, 1)} / ${num(memTotal / 1024, 0)} GB` : '—'}</td>
          <td>{g.workloads?.length ? g.workloads.map(w => <a key={w.id} className="block py-[3px] text-[12.5px]" href={'#/platform/workloads/' + w.id}>{w.name} <span className="muted">({num(w.units, 2)})</span></a>) : <span className="muted">idle</span>}</td>
        </tr>;
      })}</tbody></table></TableScroll>
  </Card>;
}

export function CopyButton({ text, label }: { text: string; label: string }) {
  const [copied, setCopied] = useState(false);
  async function copy() {
    try { await navigator.clipboard.writeText(text); setCopied(true); window.setTimeout(() => setCopied(false), 2000); } catch { setCopied(false); }
  }
  return <button className="button secondary mt-1 inline-flex" type="button" onClick={() => void copy()}>{copied ? <Check size={15} /> : <Copy size={15} />}{copied ? 'Copied' : label}</button>;
}

// "Waiting for your machine": follows the new node from token issued to ready (see enrollment.ts).
function EnrollmentWait({ nodeId }: { nodeId: string }) {
  const [done, setDone] = useState(false);
  const { data, error } = useV2<NodeRow>(`/nodes/${nodeId}`, done ? 0 : 3000);
  const stage = enrollmentStage(data);
  useEffect(() => { if (stage.done) setDone(true); }, [stage.done]);
  if (error) return <Problem error={error} />;
  const tone = stage.key === 'ready' ? 'bg-success' : stage.key === 'attention' ? 'bg-warning' : 'bg-primary animate-pulse';
  return <p className="mt-2 flex items-start gap-2 text-[13px]" role="status" aria-live="polite">
    <span aria-hidden="true" className={cn('mt-1.5 h-2 w-2 shrink-0 rounded-full', tone)} /><span><strong>{nodeId}:</strong> {stage.text}</span></p>;
}

function AddCapacity({ onDone }: { onDone: () => void }) {
  const { data: cat } = useV2<{ gpus: { id: string; name: string; vram_gb: number }[] }>('/catalog');
  const [sim, setSim] = useState({ node_id: '', pool: 'twin', gpu: 'a100-80-pcie', count: 8, sharing: 'fraction' });
  const [enroll, setEnroll] = useState({ node_id: '', name: '', pool: 'campus', owner: '' });
  const [token, setToken] = useState<{ node_id: string; enrollment_token: string; command: string } | null>(null);
  async function simulate(event: FormEvent) {
    event.preventDefault();
    await act(`Simulated node ${sim.node_id} added`, () => send('POST', '/nodes/simulated', sim), onDone);
  }
  async function makeToken(event: FormEvent) {
    event.preventDefault();
    try { setToken(await send('POST', '/nodes/enrollments', { ...enroll, name: enroll.name || enroll.node_id, owner: enroll.owner || null })); onDone(); }
    catch (failure) { toast.error(failure instanceof Error ? failure.message : 'Could not create the enrollment.'); }
  }
  return <div className="content-grid mt-4">
    <Panel title="Enroll a real GPU" subtitle="A one-time token for a teammate's machine (Windows or WSL). The agent then connects out over HTTPS.">
      <form className="stack" onSubmit={makeToken}>
        <Field label="Node name"><input required minLength={3} maxLength={63} pattern="[a-z0-9][a-z0-9-]*" value={enroll.node_id} onChange={e => setEnroll({ ...enroll, node_id: e.target.value })} placeholder="asha-laptop" /></Field>
        <Field label="Pool"><input value={enroll.pool} onChange={e => setEnroll({ ...enroll, pool: e.target.value })} /></Field>
        <Field label="Owner username" hint="The owner can reclaim their GPU at any time and earns credits for the work it runs."><input value={enroll.owner} onChange={e => setEnroll({ ...enroll, owner: e.target.value })} /></Field>
        <div className="button-row"><Button variant="primary" type="submit">Create enrollment token</Button></div>
      </form>
      {token && <Notice type="success">Single-use token (shown once): <code className="break-all">{token.enrollment_token}</code> <CopyButton text={token.enrollment_token} label="Copy token" /><br />
        On the GPU machine run: <code className="break-all">{token.command.replace('<server-url>', location.origin)}</code> <CopyButton text={token.command.replace('<server-url>', location.origin)} label="Copy command" /></Notice>}
      {token && <EnrollmentWait nodeId={token.node_id} />}
    </Panel>
    <Panel title="Add simulated capacity" subtitle="KWOK-style nodes with modelled telemetry. Work placed here is labelled simulated everywhere and is never presented as real.">
      <form className="stack" onSubmit={simulate}>
        <Field label="Node name"><input required minLength={3} maxLength={63} value={sim.node_id} onChange={e => setSim({ ...sim, node_id: e.target.value })} placeholder="dgx-a" /></Field>
        <Field label="Pool"><input value={sim.pool} onChange={e => setSim({ ...sim, pool: e.target.value })} /></Field>
        <Field label="GPU model"><select value={sim.gpu} onChange={e => setSim({ ...sim, gpu: e.target.value })}>
          {(cat?.gpus ?? [{ id: 'a100-80-pcie', name: 'A100 80GB PCIe', vram_gb: 80 }]).map(g => <option key={g.id} value={g.id}>{g.name} ({g.vram_gb} GB)</option>)}</select></Field>
        <Field label="GPUs"><input type="number" min={1} max={16} value={sim.count} onChange={e => setSim({ ...sim, count: Number(e.target.value) })} /></Field>
        <Field label="Sharing"><select value={sim.sharing} onChange={e => setSim({ ...sim, sharing: e.target.value })}>
          <option value="whole">Whole GPUs only</option><option value="fraction">Fractions allowed</option><option value="mig">MIG partitions</option></select></Field>
        <div className="button-row"><Button type="submit">Add simulated node</Button></div>
      </form>
    </Panel>
  </div>;
}

// ------------------------------------------------------------------------------------------------ workloads

const PROFILES = ['whole', 'fraction-0.5', 'fraction-0.25', 'mig-1g.10gb', 'mig-2g.20gb', 'mig-3g.40gb'];

export function WorkloadsPage({ role }: { role: string }) {
  const [filter, setFilter] = useState('active');
  const { data, error, refresh } = useV2<Workload[]>(`/workloads?status=${filter === 'all' ? '' : filter}`, 4000, ['workload']);
  return <Page title="Workloads" subtitle="Training, fine-tuning, inference and batch jobs on allocated GPUs. Each one is metered, verified and charged in credits.">
    <Problem error={error} />
    {role !== 'auditor' && <SubmitWorkload onDone={refresh} />}
    <Panel title="Workload list" action={<select aria-label="Filter workloads" value={filter} onChange={e => setFilter(e.target.value)}>
      <option value="active">Active</option><option value="all">All</option><option value="succeeded">Succeeded</option><option value="failed">Failed</option><option value="cancelled">Cancelled</option></select>}>
      {!data ? <p className="muted">Loading…</p> : !data.length ? <Empty title="Nothing here">{role === 'auditor' ? 'No workloads match this filter.' : `Submit a workload above${READ_ALL.includes(role) ? '' : ' in one of your projects'}.`}</Empty> :
        <TableScroll label="Workloads"><table><thead><tr><th>Workload</th><th>Project</th><th>Status</th><th>GPUs</th><th>Progress</th><th>Runtime</th><th className="!text-right">Charged</th></tr></thead>
          <tbody>{data.map(w => <tr key={w.id}>
            <td><a href={'#/platform/workloads/' + w.id}><strong className="text-[13px]">{w.name}</strong></a><small>{w.template} · {w.kind}{w.provenance === 'simulated' ? ' · simulated' : ''}{w.backend === 'kubernetes' ? ' · KAI' : ''}</small></td>
            <td>{w.project}<small>{w.member}</small></td>
            <td><Status value={w.status} />{w.pending_reason && <small title={w.pending_reason.message}>{w.pending_reason.code}</small>}</td>
            <td>{w.count} × {w.profile}{w.over_quota && <small>borrowed (preemptible)</small>}</td>
            <td>{w.progress?.fraction != null ? <><Meter value={w.progress.fraction} warn={2} /> {pct(w.progress.fraction)}</> : '—'}{w.progress?.thermal_state && w.progress.thermal_state !== 'normal' ? <small className="block">{String(w.progress.thermal_state)}{w.progress.temp_c != null ? `, ${num(Number(w.progress.temp_c), 0)} °C` : ''}</small> : null}</td>
            <td>{hours(w.runtime_s)}</td>
            <td className="text-right tabular-nums">{credits(w.charged_cents)}</td>
          </tr>)}</tbody></table></TableScroll>}
    </Panel>
  </Page>;
}

function SubmitWorkload({ onDone }: { onDone: () => void }) {
  const { data: me } = useV2<Me>('/me');
  const { data: templates } = useV2<Template[]>('/templates');
  const [form, setForm] = useState({ project_id: '', template: 'resnet50-train', profile: 'whole', count: 1, pool: '', max_hours: 2 });
  const [busy, setBusy] = useState(false);
  const chosen = templates?.find(t => t.id === form.template);
  useEffect(() => { if (me?.projects.length && !form.project_id) setForm(f => ({ ...f, project_id: me.projects[0].id })); }, [me, form.project_id]);
  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    try {
      const w = await send<Workload>('POST', '/workloads', { ...form, pool: form.pool || null });
      toast.success(`Submitted ${w.name}`);
      onDone();
      location.hash = '/platform/workloads/' + w.id;
    } catch (failure) { toast.error(failure instanceof Error ? failure.message : 'Submission failed.'); }
    finally { setBusy(false); }
  }
  if (me && !me.projects.length) return <Notice type="info">You are not a member of any project yet. Ask an administrator to add you to one before submitting work.</Notice>;
  return <Panel title="Submit a workload" subtitle="Credits for the expected runtime are held at submission and released for whatever is not used.">
    <form className="grid gap-3 md:grid-cols-3" onSubmit={submit}>
      <Field label="Project"><select required value={form.project_id} onChange={e => setForm({ ...form, project_id: e.target.value })}>
        {(me?.projects ?? []).map(p => <option key={p.id} value={p.id}>{p.name} ({p.slug})</option>)}</select></Field>
      <Field label="Workload"><select value={form.template} onChange={e => setForm({ ...form, template: e.target.value })}>
        {(templates ?? []).filter(t => t.id !== 'trace-job' && t.id !== 'image-batch').map(t => <option key={t.id} value={t.id}>{t.title}</option>)}</select></Field>
      <Field label="GPU share"><select value={form.profile} onChange={e => setForm({ ...form, profile: e.target.value })}>{PROFILES.map(p => <option key={p}>{p}</option>)}</select></Field>
      <Field label="GPUs (gang)"><input type="number" min={1} max={64} value={form.count} onChange={e => setForm({ ...form, count: Number(e.target.value) })} /></Field>
      <Field label="Pool" hint="Real (campus) or simulated KWOK (twin) GPUs."><PoolSelect value={form.pool} empty="Project's default pool" onChange={pool => setForm({ ...form, pool })} /></Field>
      <Field label="Maximum hours"><input type="number" min={0.1} max={336} step={0.1} value={form.max_hours} onChange={e => setForm({ ...form, max_hours: Number(e.target.value) })} /></Field>
      {chosen && <p className="muted md:col-span-2">{chosen.description} Needs at least {num(chosen.min_vram_mib / 1024, 0)} GB of GPU memory; reports {chosen.metric}.</p>}
      <div className="button-row md:col-span-1 md:justify-end"><Button variant="primary" type="submit" disabled={busy || !form.project_id}>Submit</Button></div>
    </form>
  </Panel>;
}

type Statement = {
  quote?: { tariff: string; units: number; source: string; quoted_rate: number; producer_share: number; available_before: number; ceiling_cents: number };
  journal: { entry_id:string; posting_group:number|null; at: number; party: string; kind: string; cents: number; held: number }[];
  window_trace?: {start:number;end:number;status:string;sequences:number[];step_change:number|null;billable_mc:number;new_cents:number;carry_mc:number}[];
  outside_windows?:number;
  reviews: { status: string; cents: number }[];
  posted_cents: number; held_cents: number; net_cents: number; billable_mc: number; remainder_mc: number; window_count: number; override_mc: number;
};

function StatementView({ bill }: { bill: Statement }) {
  const q = bill.quote;
  const [selected, setSelected] = useState<number>();
  const trace = bill.window_trace ?? [];
  const row = trace.find(r=>r.start===selected) ?? trace[trace.length-1];
  return <details className="mt-3 text-sm"><summary>Trace this bill</summary>
    <h4>Agreement and tariff</h4>
    <p>{q ? `${q.tariff} · ${q.source} · ${q.units} GPU units · ${q.quoted_rate} cents/hour quoted · ${q.producer_share * 100}% producer share at submission` : 'No saved quote for this job.'}</p>
    <h4>Reservation</h4>
    <p>{q && `${q.available_before} cents available before, ${q.ceiling_cents} reserved. `}{bill.held_cents} cents still held.</p>
    <h4>Evidence windows</h4>
    <p>{bill.window_count} windows · {bill.billable_mc} billable millicents · {bill.remainder_mc} below the next cent. Window decisions precede the final review.</p>
    {bill.override_mc > 0 && <strong>Charged outside verified windows: {bill.override_mc} millicents. Exclude from strict verified-only comparisons.</strong>}
    {row && <div className="my-3 space-y-2 rounded-lg bg-panel-2 p-3">
      <label>Inspect a billing window<select value={row.start} onChange={e=>setSelected(Number(e.target.value))}>
        {trace.map(r=><option key={r.start} value={r.start}>{new Date(r.start*1000).toISOString()} / {r.status}</option>)}
      </select></label>
      {trace.length < bill.window_count && <p>Showing the latest {trace.length} windows with earlier cost carried forward.</p>}
      <p>Receipt sequences received here: {row.sequences.join(', ') || 'none'}. Reported step change within one attempt: {row.step_change ?? 'unknown'}.</p>
      <p>{row.billable_mc} billable millicents in {(row.end-row.start).toFixed(1)} seconds. With previous fractions this adds {row.new_cents} whole cents and leaves {row.carry_mc} millicents.</p>
      <p>These are server arrivals. Batching can delay a receipt. {bill.outside_windows} arrived outside the metered windows. Steps are diagnostic only. Time pricing uses the interval verdict and any overrides.</p>
    </div>}
    <h4>Journal</h4>
    <p>Each group links a project debit to its payouts by the prior cumulative cent count. A posting can cover several windows. Reviews can change the final totals.</p>
    <table><caption>{bill.posted_cents} cents posted · net across parties {bill.net_cents} cents</caption>
      <thead><tr><th>Party</th><th>Entry</th><th>Cents</th><th>Hold change</th></tr></thead>
      <tbody>{bill.journal.map((e,i) => <tr key={i}><td>{e.party}</td><td>{e.kind}<small>{new Date(e.at*1000).toLocaleTimeString()} · {e.entry_id?.slice(0,8)}{e.posting_group != null && ' · group '+e.posting_group}</small></td><td>{e.cents}</td><td>{e.held}</td></tr>)}</tbody>
    </table>
    <h4>Review</h4><p>{bill.reviews.map(r => r.status + ' ' + r.cents + ' cents').join(', ') || 'No dispute recorded.'}</p>
  </details>;
}

type WorkJournal = { source: string; reconciled: boolean; accepted: number; refunded: number; held_mc: number; released_mc: number; net_mc: number;
  transactions: { id: string; delta: { project: number; producer: number; platform: number } }[] };
type Verify = { work_journal?: WorkJournal; work_quote?: {source:string; accepted:number}; shadow?: {status: string; reason: string; net_mc?: number}; statement?: Statement; sample_count: number; verdict: string; provenance: string; receipts: { count: number; ok: boolean | null; detail?: string }; challenges: { id: string; status: string; size: number; deadline_ms: number; issued_at: number; detail: string }[];
  physics: { status: string; findings?: string[] }; fingerprint: { status: string; label?: string; expected?: string }; intervals: Record<string, number>;
  process?: { status: string; detail: string; shared_gpu: boolean };
  reexecution?: { status: string; node?: string; rel_diff?: number; reason?: string };
  gpus: { id: string; model: string; reputation: number; passport: { status?: string } | null }[]; charged_cents: number; disputed_cents: number };
type Metrics = { history?:({at:number;gpu_id:string} & GpuMetrics)[]; live: Record<string, ({ at: number } & GpuMetrics)[]>; intervals: MeterLine[] };

export function WorkloadDetail({ id, role }: { id: string; role: string }) {
  const { data: w, error, refresh } = useV2<Workload>(`/workloads/${id}`, 4000, ['workload', 'meter']);
  const { data: verify, refresh: refreshJournal } = useV2<Verify>(`/workloads/${id}/verify`, 10000, ['meter']);
  const { data: metrics } = useV2<Metrics>(`/workloads/${id}/metrics`, 5000, ['telemetry', 'meter']);
  const { data: logs } = useV2<{ lines: string[] }>(`/workloads/${id}/logs?lines=300`, 5000, ['workload', 'telemetry']);
  const [device,setDevice] = useState('');
  if (error) return <Problem error={error} />;
  if (!w) return <p className="muted">Loading workload…</p>;
  const devices = w.placement.map(p=>p.gpu_id);
  const gpu = devices.includes(device) ? device : devices[0];
  const recent = metrics?.live[gpu] ?? [];
  const historical = !!w.finished_at || !recent.length;
  const stored = metrics?.history?.filter(s=>s.gpu_id===gpu && w.started_at!=null && s.at>=w.started_at &&
      (w.finished_at==null || s.at<w.finished_at)) ?? [];
  const first = historical && stored.length ? stored : recent;
  const series = first.map(s => ({ t: Math.round(s.at - (first[0]?.at ?? 0)), util: s.util, power: s.power_w, temp: s.temp_c }));
  const verdictTone = verify?.verdict === 'verified' ? 'green' : verify?.verdict === 'failed' || verify?.verdict === 'suspect' ? 'red' : verify?.verdict === 'simulated' ? 'blue' : 'gold';
  return <Page title={w.name} help="Workload detail" subtitle={`${w.template} · ${w.kind} · project ${w.project} · submitted by ${w.member}`}
    action={role === 'auditor' ? undefined : <div className="button-row">
      {['pending', 'admitted', 'running', 'suspended'].includes(w.status) && <Button variant="danger" onClick={() => void act('Cancellation requested', () => send('POST', `/workloads/${id}/cancel`), refresh)}>Cancel</Button>}
      {['failed', 'cancelled', 'preempted'].includes(w.status) && <Button onClick={() => void act('Resubmitted from the last checkpoint', () => send('POST', `/workloads/${id}/resume`), refresh)}>Resume</Button>}
    </div>}>
    <div className="content-grid">
      {w.batch && <Panel help="Batch coverage" title={'Batch · ' + w.batch.mode}>
        <p role="status">{!w.batch.coverage_valid ? 'Coverage unknown or inconsistent' : w.batch.complete ? 'All shards complete' : 'Incomplete batch'} · {w.batch.rows ?? 'unknown'} rows</p>
        <p>Charged {credits(w.batch.charged)} cr · disputed {credits(w.batch.disputed)} cr across original jobs</p>
        {w.batch.parts.map(p => <p key={p.job}><a className="underline" href={'#/platform/workloads/' + p.job}>Rows {p.start}–{p.end-1}</a> · {p.status}
          {p.sha256 && <code className="block break-all">{p.sha256}</code>}</p>)}
        {w.batch.mode === 'simulated' ? <p>Simulation produces no embedding files.</p> : <p>Each physical shard needs independent verification before the submitter or an administrator can download the assembled array.</p>}
        {w.batch.manifest_sha256 && <a className="underline" href={'/api/v2/workloads/'+w.id+'/batch-output'}>Download verified embeddings (.npy)</a>}
        {w.batch.manifest_sha256 && <p>Manifest SHA-256 <code className="break-all">{w.batch.manifest_sha256}</code></p>}
      </Panel>}
      <Panel title="Placement and progress">
        <dl className="form-facts">
          <div><dt>Status</dt><dd><Status value={w.status} /> {w.message}</dd></div>
          {w.pending_reason && <div><dt>Why waiting</dt><dd><strong>{w.pending_reason.code}</strong>: {w.pending_reason.message}</dd></div>}
          <div><dt>Request</dt><dd>{w.count} × {w.profile} ({num(w.units, 2)} GPU units) · {w.preemptible ? 'preemptible' : 'not preemptible'}{w.over_quota ? ' · running on borrowed capacity' : ''}</dd></div>
          <div><dt>Placed on</dt><dd>{w.placement.length ? w.placement.map(p => p.gpu_id).join(', ') : '—'}{w.backend === 'kubernetes' ? ' (KAI Scheduler)' : ''}</dd></div>
          <div><dt>Progress</dt><dd>{w.progress?.fraction != null ? pct(w.progress.fraction) : '—'}{w.progress?.metric ? ` · ${w.progress.metric} ${num(w.progress.value, 3)}` : ''}</dd></div>
          {w.progress?.thermal_state != null && <div><dt>Heat and pacing</dt><dd>
            <Status value={String(w.progress.thermal_state)} /> {w.progress.temp_c != null ? `${num(Number(w.progress.temp_c), 0)} °C` : 'temperature unknown'}
            {w.progress.limit_c != null ? ` of a ${num(Number(w.progress.limit_c), 0)} °C stop` : ''} · batch {String(w.progress.batch_size)}
            <small className="block muted">{String(w.progress.pacing ?? '')} Normal: full speed. Paced: smaller batches and pauses as the card warms. Cooldown: waiting for it to cool before the next batch.</small>
          </dd></div>}
          <div><dt>Runtime</dt><dd>{hours(w.runtime_s)} · attempt {w.attempts}</dd></div>
          <div><dt>Credits</dt><dd>held {credits(w.hold_cents)} · charged {credits(w.charged_cents)}{w.disputed_cents ? ` · disputed ${credits(w.disputed_cents)}` : ''}</dd></div>
        </dl>
      </Panel>
      <Panel title="Verification" subtitle="Was the GPU work real? Signed receipts, timed GEMM challenges, power physics and a workload fingerprint.">
        {!verify ? <p className="muted">Checking…</p> : <dl className="form-facts">
          <div><dt>Verdict</dt><dd><Badge tone={verdictTone}>{verify.verdict}</Badge></dd></div>
          <div><dt>L1 · Passport</dt><dd>{verify.gpus.map(g => g.model + ' ' + (g.passport?.status ?? 'unobserved')).join(', ') || 'Unobserved'}</dd></div>
          <div><dt>L5 · Receipts</dt><dd>{verify.receipts.count} records, chain {verify.receipts.ok == null ? verify.receipts.detail ?? 'not started' : verify.receipts.ok ? 'intact' : 'BROKEN: ' + (verify.receipts.detail ?? '')}</dd></div>
          <div><dt>L2 · Challenges</dt><dd>{verify.challenges.length ? verify.challenges.map(c => `${c.status} (n=${c.size})`).join(', ') : 'none yet'}</dd></div>
          <div><dt>L3 · Physics</dt><dd>{verify.sample_count} samples · {verify.physics.status}{verify.physics.findings?.length ? ': ' + verify.physics.findings.join('; ') : ''}</dd></div>
          <div><dt>GPU process</dt><dd>{verify.process ? `${verify.process.status}: ${verify.process.detail}` : 'Unknown: no process evidence.'}</dd></div>
          <div><dt>L6 re-execution</dt><dd>{verify.reexecution?.status ?? 'not_sampled'}{verify.reexecution?.node ? ` on ${verify.reexecution.node}` : ''}{verify.reexecution?.rel_diff != null ? `; max relative difference ${verify.reexecution.rel_diff}` : ''}{verify.reexecution?.reason ? `: ${verify.reexecution.reason}` : ''}</dd></div>
          <div><dt>L4 · Fingerprint</dt><dd>{verify.fingerprint.status}{verify.fingerprint.label ? ` (looks like ${verify.fingerprint.label}, expected ${verify.fingerprint.expected})` : ''}</dd></div>
          <div><dt>10 s intervals</dt><dd>{Object.entries(verify.intervals).map(([k, v]) => `${v} ${k}`).join(' · ') || '—'}</dd></div>
          <div><dt>GPU trust</dt><dd>{verify.gpus.map(g => `${g.model} ${num(g.reputation * 100, 0)}%`).join(', ') || '—'}</dd></div>
        </dl>}
        {verify?.shadow && <p className="mt-2 text-sm"><strong>Experimental work price · {verify.shadow.status}</strong> {verify.shadow.reason}
          {verify.shadow.net_mc != null && <> {verify.shadow.net_mc} millicents at 0.10 credits per accepted row.</>} No wallet posting.</p>}
        {verify && (verify.work_quote || verify.work_journal) &&
          <WorkJournalView key={id} job={id} verify={verify} admin={role === 'admin'} refresh={refreshJournal}/>}
        {verify?.statement && <StatementView bill={verify.statement} />}
        {verify?.provenance === 'simulated' && <p className="muted mt-2">This workload ran on simulated capacity: its telemetry is modelled, so these checks exercise the pipeline but prove nothing about real hardware.</p>}
        {role === 'admin' && <details className="mt-2"><summary>Admin CLI · inspect this job</summary>
          <pre className="overflow-auto">{`pact job ${w.id}\npact logs ${w.id}\npact verify ${w.id} --json`}</pre>
          <small>Check placement and cost, inspect progress, then validate the receipt chain locally.</small>
        </details>}
      </Panel>
    </div>
    <LayerCards id={id} />
    <Panel title="Live metrics" subtitle="Device readings within this attempt. Other processes on the GPU can contribute.">
      <p className="mb-2 text-sm">{w.provenance === 'simulated' ? 'Simulated capacity' : w.provenance === 'real' ? 'Physical allocation' : 'Source pending'} · {historical && stored.length ? 'Stored 10-second aggregates' : w.finished_at ? 'Recent samples retained from this run' : 'Recent device samples'} · {first.length} samples · seconds from first sample</p>
      {devices.length>1 && <label>Chart GPU<select value={gpu} onChange={e=>setDevice(e.target.value)}>{devices.map(id=><option key={id}>{id}</option>)}</select></label>}
      {!series.length ? <p className="muted">No samples available within this attempt. A missing reading does not mean zero utilization.</p> :
        <div className="h-64"><ResponsiveContainer><LineChart data={series}>
          <CartesianGrid stroke="var(--border)" /><XAxis dataKey="t" stroke="var(--muted)" unit=" s" /><YAxis yAxisId="l" stroke="var(--muted)" domain={[0, 100]} /><YAxis yAxisId="r" orientation="right" stroke="var(--muted)" />
          <Tooltip contentStyle={tooltip} /><Legend />
          <Line yAxisId="l" dataKey="util" name="Utilisation %" stroke={palette[0]} dot={false} isAnimationActive={false} />
          <Line yAxisId="l" dataKey="temp" name="Temperature °C" stroke={palette[2]} dot={false} isAnimationActive={false} />
          <Line yAxisId="r" dataKey="power" name="Power W" stroke={palette[1]} dot={false} isAnimationActive={false} />
        </LineChart></ResponsiveContainer></div>}
    </Panel>
    <MeteringLines posted={w.charged_cents} lines={metrics?.intervals ?? null} />
    <Panel title="Logs"><pre className="max-h-96 overflow-auto rounded-lg bg-panel-2 p-3 font-mono text-[12px] leading-relaxed">{logs?.lines.length ? logs.lines.join('\n') : 'No log lines yet.'}</pre></Panel>
    {w.events?.length ? <Panel title="Workload events"><ul className="stack">{w.events.slice(-30).reverse().map((e, i) => <li key={i}><small className="muted">{date(e.at)}</small> <strong>{e.kind}</strong> {e.message}</li>)}</ul></Panel> : null}
  </Page>;
}

// ------------------------------------------------------------------------------------------------ allocations

export function AllocationsPage({ role }: { role: string }) {
  const { data: tree, error, refresh } = useV2<Dept[]>('/org', 10000);
  const { data: grants, refresh: refreshGrants } = useV2<Grant[]>('/grants', 10000);
  const admin = role === 'admin';
  const projects = (tree ?? []).flatMap(d => d.projects.map(p => ({ ...p, dept: d.slug })));
  const reload = () => { void refresh(); void refreshGrants(); };
  return <Page title="Allocations" subtitle="Guaranteed quotas per department and project (KAI queue semantics) and time-bound GPU grants that administrators give to people.">
    <Problem error={error} />
    <Panel title="Quota tree" subtitle="Quota is guaranteed; above it, work may borrow idle GPUs but can be reclaimed. Limit caps borrowing (−1 means no cap).">
      {!tree ? <p className="muted">Loading…</p> : !tree.length ? <Empty title="No departments yet">{admin ? 'Create a department and its projects with the CLI or the API.' : 'You are not in any project yet.'}</Empty> :
        <TableScroll label="Quotas"><table><thead><tr><th>Queue</th><th className="!text-right">Quota</th><th className="!text-right">Limit</th><th className="!text-right">Weight</th><th>In use</th><th>Members</th></tr></thead>
          <tbody>{tree.flatMap(d => [
            <tr key={d.id} className="bg-panel-2"><td><strong>{d.name}</strong><small>department · {d.slug}</small></td><QueueCells q={d.queue} /><td /></tr>,
            ...d.projects.map(p => <tr key={p.id}><td className="!pl-8"><strong className="text-[13px]">{p.name}</strong><small>{p.slug}{p.grants.length ? ` · ${p.grants.length} active grant queue(s)` : ''}</small></td>
              <QueueCells q={p.queue} /><td><small>{p.members.map(m => `${m.username} (${m.role})`).join(', ') || '—'}</small></td></tr>),
          ])}</tbody></table></TableScroll>}
    </Panel>
    <div className="content-grid">
      <Panel title="Time-bound grants" subtitle="A set amount of GPU for a set time. Grants become their own scheduling queue while active.">
        {!grants ? <p className="muted">Loading…</p> : !grants.length ? <Empty title="No grants yet" /> :
          <div className="stack">{grants.map(g => <Card key={g.id} className="p-3">
            <div className="flex flex-wrap items-center justify-between gap-2"><div><strong className="text-[13px]">{g.count} × {g.profile}</strong> <span className="muted">in {g.pool} for {g.project}{g.member ? ` (${g.member})` : ''}</span></div><Status value={g.status} /></div>
            <small className="muted">{date(g.starts_at)} → {date(g.ends_at)}{g.seconds_left != null && g.status === 'active' ? ` · ${hours(g.seconds_left)} left` : ''}{g.preemptible ? ' · preemptible' : ''}{g.reason ? ` · ${g.reason}` : ''}</small>
            {admin && ['requested', 'scheduled', 'active'].includes(g.status) && <div className="button-row mt-2">
              {g.status === 'requested' && <Button size="sm" variant="primary" onClick={() => void act('Grant approved', () => send('POST', `/grants/${g.id}/approve`), reload)}>Approve</Button>}
              <Button size="sm" variant="outline" onClick={() => { const h = window.prompt('Extend by how many hours?', '2'); if (h) void act('Grant extended', () => send('POST', `/grants/${g.id}/extend`, { hours: Number(h) }), reload); }}>Extend</Button>
              <Button size="sm" variant="danger" onClick={() => { const r = window.prompt('Reason for revoking (shown to the user)?', ''); if (r !== null) void act('Grant revoked', () => send('POST', `/grants/${g.id}/revoke`, { reason: r }), reload); }}>Revoke</Button>
            </div>}
          </Card>)}</div>}
      </Panel>
      {role !== 'auditor' && <GrantForm admin={admin} projects={projects} onDone={reload} />}
    </div>
  </Page>;
}

function QueueCells({ q }: { q: Queue }) {
  if (!q) return <><td /><td /><td /><td /></>;
  const share = q.quota > 0 ? q.used / q.quota : q.used > 0 ? 1 : 0;
  return <><td className="text-right tabular-nums">{q.quota < 0 ? '∞' : num(q.quota, 2)}</td><td className="text-right tabular-nums">{q.limit < 0 ? '—' : num(q.limit, 2)}</td>
    <td className="text-right tabular-nums">{num(q.weight, 2)}</td><td><Meter value={share} warn={1.0001} /> {num(q.used, 2)}{q.quota > 0 && q.used > q.quota ? <small className="text-warning">borrowing</small> : null}</td></>;
}

function GrantForm({ admin, projects, onDone }: { admin: boolean; projects: { id: string; name: string; slug: string; dept: string }[]; onDone: () => void }) {
  const [form, setForm] = useState({ project_id: '', pool: 'campus', profile: 'whole', count: 1, start: '', hours: 4, member: '', preemptible: false, reason: '' });
  useEffect(() => { if (projects.length && !form.project_id) setForm(f => ({ ...f, project_id: projects[0].id })); }, [projects, form.project_id]);
  async function submit(event: FormEvent) {
    event.preventDefault();
    const body = { ...form, starts_at: form.start ? new Date(form.start).getTime() / 1000 : null, member: form.member || null };
    await act(admin ? 'Grant created' : 'Request sent to the administrators', () => send('POST', admin ? '/grants' : '/grants/request', body), onDone);
  }
  return <Panel title={admin ? 'Grant GPUs' : 'Request GPUs'} help="Grant GPUs" subtitle={admin ? 'Conflicts with existing grants in the pool are refused with the overlapping grants listed.' : 'An administrator approves or declines your request.'}>
    {!projects.length ? <Empty title="No project to request for">You are not in a project, so there is nothing to choose here. Sign in as a researcher (for example sashank or asha) or a student with a project (priya), or ask an administrator to add you to a project on People and access.</Empty> : <form className="stack" onSubmit={submit}>
      <Field label="Project"><select required value={form.project_id} onChange={e => setForm({ ...form, project_id: e.target.value })}>{projects.map(p => <option key={p.id} value={p.id}>{p.name} ({p.dept}/{p.slug})</option>)}</select></Field>
      <div className="grid grid-cols-3 gap-2">
        <Field label="Pool"><PoolSelect required value={form.pool} onChange={pool => setForm({ ...form, pool })} /></Field>
        <Field label="Share"><select value={form.profile} onChange={e => setForm({ ...form, profile: e.target.value })}>{PROFILES.map(p => <option key={p}>{p}</option>)}</select></Field>
        <Field label="Count"><input type="number" min={1} max={64} value={form.count} onChange={e => setForm({ ...form, count: Number(e.target.value) })} /></Field>
      </div>
      <div className="grid grid-cols-2 gap-2">
        <Field label="Starts" hint="Empty = now."><input type="datetime-local" value={form.start} onChange={e => setForm({ ...form, start: e.target.value })} /></Field>
        <Field label="Hours"><input type="number" min={0.25} step={0.25} max={4320} value={form.hours} onChange={e => setForm({ ...form, hours: Number(e.target.value) })} /></Field>
      </div>
      {admin && <Field label="For one person (username)" hint="Empty = anyone in the project."><input value={form.member} onChange={e => setForm({ ...form, member: e.target.value })} /></Field>}
      <Field label="Reason"><input maxLength={300} value={form.reason} onChange={e => setForm({ ...form, reason: e.target.value })} placeholder="Thesis experiments, deadline 20 Dec" /></Field>
      <label className="flex items-center gap-2"><input type="checkbox" checked={form.preemptible} onChange={e => setForm({ ...form, preemptible: e.target.checked })} /> Preemptible (cheaper, can be reclaimed)</label>
      <div className="button-row"><Button variant="primary" type="submit" disabled={!form.project_id}>{admin ? 'Create grant' : 'Send request'}</Button></div>
    </form>}
  </Panel>;
}

// ------------------------------------------------------------------------------------------------ people

export function PeoplePage({ role }: { role: string }) {
  const [q, setQ] = useState('');
  const { data, error, refresh } = useV2<Person[]>(`/users${q ? '?q=' + encodeURIComponent(q) : ''}`, 0);
  const admin = role === 'admin';
  const canOpen = admin || role === 'auditor';  // GET /users/{id} is for administrators and auditors
  const { data: me } = useV2<Me>('/me');
  const [secret, setSecret] = useState<{ who: string; password: string } | null>(null);
  async function reset(p: Person) {
    if (!window.confirm(`Reset the password of ${p.username}? Their sessions end and they get a temporary password.`)) return;
    try { const r = await send<{ temporary_password: string }>('POST', `/users/${p.id}/reset-password`); setSecret({ who: p.username, password: r.temporary_password }); }
    catch (failure) { toast.error(failure instanceof Error ? failure.message : 'Reset failed.'); }
  }
  return <Page title="People and access" subtitle="Who can sign in, with which role, how they authenticate and when they last did. Every change here is written to the tamper-evident audit chain.">
    <Problem error={error} />
    {secret && <Notice type="success">Temporary password for <strong>{secret.who}</strong> (shown once; they must change it): <code>{secret.password}</code></Notice>}
    <Panel title="Directory" action={<input aria-label="Search people" placeholder="Search usernames" value={q} onChange={e => setQ(e.target.value)} />}>
      {!data ? <p className="muted">Loading…</p> : <TableScroll label="People"><table><thead><tr><th>Person</th><th>Role</th><th>Status</th><th>MFA</th><th>Last sign-in</th><th>Failed</th>{admin && <th>Actions</th>}</tr></thead>
        <tbody>{data.map(p => <tr key={p.id}>
          <td>{canOpen ? <a className="text-[13px] font-semibold" href={'#/platform/people/' + p.id}>{p.full_name || p.username}</a>
            : <strong className="text-[13px]">{p.full_name || p.username}</strong>}<small>{p.username}{p.email ? ' · ' + p.email : ''}</small></td>
          <td>{admin && p.username !== me?.username ? <select className="min-w-[8.5rem]" aria-label={`Role of ${p.username}`} value={p.role} onChange={e => void act(`${p.username} is now ${e.target.value}`, () => send('POST', `/users/${p.id}/role`, { role: e.target.value }), refresh)}>
            {['admin', 'operator', 'auditor', 'researcher', 'producer', 'consumer', 'reviewer', 'submitter'].map(r => <option key={r}>{r}</option>)}</select> : p.role}</td>
          <td><Status value={p.status} /></td>
          <td>{p.mfa ? <Badge tone="green">enrolled</Badge> : <Badge>none</Badge>}</td>
          <td>{ago(p.last_login_at)}<small>{p.last_login_ip ?? ''}</small></td>
          <td className={cn(p.failed_logins > 2 && 'text-warning')}>{p.failed_logins}</td>
          {admin && <td>{p.username === me?.username ? <span className="muted">you</span> : <div className="flex min-w-[15rem] flex-wrap gap-1">
            {p.status === 'active'
              ? <Button size="sm" variant="outline" onClick={() => void act(`${p.username} suspended`, () => send('POST', `/users/${p.id}/status`, { status: 'suspended', reason: 'from the console' }), refresh)}>Suspend</Button>
              : <Button size="sm" variant="outline" onClick={() => void act(`${p.username} reactivated`, () => send('POST', `/users/${p.id}/status`, { status: 'active' }), refresh)}>Activate</Button>}
            <Button size="sm" variant="ghost" onClick={() => void reset(p)}>Reset password</Button>
            {p.mfa && <Button size="sm" variant="ghost" onClick={() => void act('MFA reset', () => send('POST', `/users/${p.id}/mfa-reset`), refresh)}>Reset MFA</Button>}
            <Button size="sm" variant="ghost" onClick={() => void act('Sessions ended', () => send('POST', `/users/${p.id}/revoke-sessions`), refresh)}>Sign out everywhere</Button>
          </div>}</td>}
        </tr>)}</tbody></table></TableScroll>}
    </Panel>
    {admin && <ProjectMembers />}
    {admin && <AddPerson onDone={(who, password) => { setSecret({ who, password }); void refresh(); }} />}
  </Page>;
}

function MeteringLines({ lines, posted }: { posted: number; lines: MeterLine[] | null }) {
  const tone = (status: string) => status === 'verified' ? 'green' : status === 'failed' ? 'red' : status === 'suspect' ? 'gold' : 'slate';
  const sum = lines ? meterSummary(lines) : null;
  return <Panel title="Metering lines" subtitle="Every 10 seconds of GPU use is measured, verified and priced. Only verified lines are charged (unless the operator allows unverified ones).">
    {!lines ? <p className="muted">Loading…</p> : !lines.length ? <Empty title="No metering lines yet">They appear every 10 s once the workload runs.</Empty> : <>
      <p className="mb-2 text-[13px]">{sum!.lines} lines · {sum!.verifiedShare != null ? pct(sum!.verifiedShare) : '—'} verified · billable before rounding {sum!.chargedCredits.toFixed(5)} cr
        {sum!.unchargedCredits > 0 ? ` · not charged ${num(sum!.unchargedCredits, 4)} cr` : ''} · {num(sum!.wh, 1)} Wh</p>
      {sum && <div className="stack mb-3 text-[13px]">
        <strong>Posted to the project · {posted} cents ({(posted / 100).toFixed(2)} credits)</strong>
        {sum.expectedCents == null ? <p>Only the latest 2,000 intervals are visible. Use the full history to check settlement.</p> :
          <p>Billable rows total {sum.expectedCents * 1000 + sum.remainder} millicents. Divide by 1,000 and round down once per job to get {sum.expectedCents} cents. The remaining {sum.remainder} millicents are below the posting threshold.
            {posted !== sum.expectedCents && ' The posted total differs. Refresh and review adjustments or disputes before relying on this comparison.'}</p>}
        {sum.zeroActivity > 0 && <Notice type="info">Review {sum.zeroActivity} billable interval(s) with zero reported activity. Missing readings can also appear as zero. Check signed progress and output before concluding useful work occurred.</Notice>}
        <details><summary>Where do the credits go?</summary>
          <p>The hold reserves a maximum. Each eligible ten-second window adds its signed-off time cost. The project is debited for whole cents. The service splits each posting by GPU units, credits producers according to the rate card and retains the balance as a platform fee. A refund reverses payouts. This view estimates time charges, not a price per image.</p>
          <p>Example at an illustrative 80% share on one node: a 10-cent project debit funds 8 producer cents and 2 platform cents. The entries sum to zero. Actual shares depend on the rate card.</p>
        </details>
      </div>}
      <TableScroll label="Metering lines"><table><thead><tr><th>Time</th><th>GPU busy</th><th>Check</th><th className="!text-right">Credits</th><th className="!text-right">Energy</th></tr></thead>
        <tbody>{meterRows(lines).map(row => <tr key={row.start}>
          <td className="tabular-nums">{new Date(row.start * 1000).toLocaleTimeString()}</td><td>{pct(row.active_fraction)}</td>
          <td><Badge tone={tone(row.status)}>{row.status}</Badge>{!row.charged && <small>not charged</small>}</td>
          <td className="text-right tabular-nums">{row.credits.toFixed(5)}</td><td className="text-right tabular-nums">{num(row.wh, 2)} Wh</td></tr>)}</tbody></table></TableScroll>
    </>}
  </Panel>;
}

export function PersonDetail({ id }: { id: string }) {
  const { data: p, error } = useV2<PersonDetailData>(`/users/${id}`, 30000);
  if (error) return <Page title="Person" help="Person detail"><Problem error={error} /><p><a href="#/platform/people">Back to People and access</a></p></Page>;
  if (!p) return <p className="muted">Loading…</p>;
  const toneClass = { ok: 'bg-success', warn: 'bg-warning', bad: 'bg-danger', info: 'bg-muted' } as const;
  return <Page title={p.full_name || p.username} help="Person detail" subtitle={`${p.username} · ${p.role} · ${p.organization}`}
    action={<a className="button secondary" href="#/platform/people">All people</a>}>
    <div className="content-grid">
      <Panel title="Account">
        <dl className="form-facts">
          <div><dt>Status</dt><dd><Status value={p.status} />{p.locked_until && p.locked_until > Date.now() / 1000 ? ` · locked until ${date(p.locked_until)}` : ''}</dd></div>
          <div><dt>Email</dt><dd>{p.email ?? '—'}</dd></div>
          <div><dt>Sign-in methods</dt><dd>{p.sign_in_methods.join(', ')}</dd></div>
          <div><dt>MFA</dt><dd>{p.mfa_detail.enabled ? `enrolled ${date(p.mfa_detail.enrolled_at)} · ${p.mfa_detail.recovery_codes_left} recovery codes left` : 'not enrolled'}</dd></div>
          <div><dt>Last sign-in</dt><dd>{ago(p.last_login_at)}{p.last_login_ip ? ` from ${p.last_login_ip}` : ''}</dd></div>
          <div><dt>Failed sign-ins</dt><dd>{p.failed_logins} in a row · {p.failed_logins_24h} in the last 24 h</dd></div>
          <div><dt>Password changed</dt><dd>{p.password_changed_at ? date(p.password_changed_at) : 'never (still the first password)'}</dd></div>
          <div><dt>Created</dt><dd>{date(p.created_at)}{p.created_by ? ` by ${p.created_by}` : ''}</dd></div>
        </dl>
      </Panel>
      <Panel title="Projects and keys">
        {p.projects.length ? <ul className="stack">{p.projects.map(pr => <li key={pr.id}><strong className="text-[13px]">{pr.name}</strong> <span className="muted">{pr.slug}{pr.role ? ' · ' + pr.role : ''}</span></li>)}</ul>
          : <p className="muted">Not in any project.</p>}
        <p className="mt-3 text-[13px]">{p.ssh_keys.length ? `SSH keys: ${p.ssh_keys.map(k => `${k.name} (${k.fingerprint})`).join(', ')}` : 'No SSH keys.'}</p>
      </Panel>
    </div>
    <Panel title="Sign-in timeline" subtitle="The last 50 sign-in and account events, newest first.">
      {!p.auth_events.length ? <Empty title="No sign-in events yet" /> : <ol className="stack">{timeline(p.auth_events).map((row, i) => <li key={i} className="flex items-start gap-2 text-[13px]">
        <span aria-hidden="true" className={cn('mt-1.5 h-2 w-2 shrink-0 rounded-full', toneClass[row.tone])} />
        <span><span className="tabular-nums text-muted">{date(row.at)}</span> {row.text}{row.where ? <small>{row.where}</small> : null}</span></li>)}</ol>}
    </Panel>
    <div className="content-grid">
      <Panel title="Sessions">
        {!p.sessions.length ? <Empty title="No sessions" /> : <TableScroll label="Sessions"><table><thead><tr><th>Started</th><th>Last seen</th><th>From</th><th>MFA</th><th>State</th></tr></thead>
          <tbody>{p.sessions.map(se => <tr key={se.id}><td>{date(se.created_at)}</td><td>{ago(se.last_seen)}</td><td>{se.ip ?? '—'}<small>{se.user_agent ?? ''}</small></td>
            <td>{se.mfa ? 'yes' : 'no'}</td><td>{se.active ? <Badge tone="green">active</Badge> : <Badge>ended</Badge>}</td></tr>)}</tbody></table></TableScroll>}
      </Panel>
      <Panel title="API tokens">
        {!p.tokens.length ? <Empty title="No API tokens" /> : <TableScroll label="API tokens"><table><thead><tr><th>Name</th><th>Scopes</th><th>Last used</th><th>Expires</th><th>State</th></tr></thead>
          <tbody>{p.tokens.map(t => <tr key={t.id}><td>{t.name}<small>pact_{t.prefix}…</small></td><td>{t.scopes.join(', ')}</td><td>{ago(t.last_used_at)}{t.last_used_ip ? <small>{t.last_used_ip}</small> : null}</td>
            <td>{t.expires_at ? date(t.expires_at) : 'never'}</td><td>{t.revoked ? <Badge>revoked</Badge> : <Badge tone="green">valid</Badge>}</td></tr>)}</tbody></table></TableScroll>}
      </Panel>
    </div>
  </Page>;
}

/** Adds existing researchers to a project as members. People already in it are not offered a change, so a lead is never demoted here. */
function ProjectMembers() {
  const { data: tree, error, refresh } = useV2<Dept[]>('/org', 10000);
  const { data: people } = useV2<Person[]>('/users?status=active', 10000);
  const [projectId, setProjectId] = useState('');
  const [username, setUsername] = useState('');
  const [busy, setBusy] = useState(false);
  const projects = (tree ?? []).flatMap(d => d.projects.map(p => ({ ...p, dept: d.slug })));
  const project = projects.find(p => p.id === projectId);
  const researchers = (people ?? []).filter(p => p.role === 'researcher');
  const already = project?.members.some(m => m.username === username) ?? false;
  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!project) return;
    setBusy(true);
    try { await act(`${username} is now a member of ${project.name}`, () => send('POST', `/projects/${project.id}/members`, { username, role: 'member' }), refresh); }
    finally { setBusy(false); }
  }
  return <Panel title="Project membership" subtitle="A researcher can submit work and see a project's jobs only after being added to that project. Their platform role does not change.">
    <Problem error={error} />
    <form className="stack" onSubmit={submit}>
      <div className="grid gap-2 sm:grid-cols-2">
        <Field label="Target project"><select required aria-label="Target project" value={projectId} onChange={e => setProjectId(e.target.value)}><option value="">Choose a project</option>
          {projects.map(p => <option key={p.id} value={p.id}>{p.name} ({p.dept}/{p.slug})</option>)}</select></Field>
        <Field label="Active researcher"><select required aria-label="Active researcher" value={username} onChange={e => setUsername(e.target.value)}><option value="">Choose a researcher</option>
          {researchers.map(p => <option key={p.id} value={p.username}>{p.username}</option>)}</select></Field>
      </div>
      {project && <p className="text-[13px]">Members: {project.members.length ? project.members.map((m, i) => <span key={m.username}>{i > 0 && ', '}<span>{`${m.username} (${m.role})`}</span></span>) : 'none yet'}</p>}
      {already && <p className="muted text-[13px]">{username} is already in this project.</p>}
      <div className="button-row"><Button variant="primary" type="submit" disabled={busy || !project || !username || already}>Add project member</Button></div>
    </form>
  </Panel>;
}

function AddPerson({ onDone }: { onDone: (who: string, password: string) => void }) {
  const [form, setForm] = useState({ username: '', full_name: '', email: '', role: 'researcher' });
  const [csv, setCsv] = useState('');
  async function submit(event: FormEvent) {
    event.preventDefault();
    try { const r = await send<{ username: string; temporary_password: string }>('POST', '/users', { ...form, email: form.email || null }); onDone(r.username, r.temporary_password); setForm({ ...form, username: '', full_name: '', email: '' }); }
    catch (failure) { toast.error(failure instanceof Error ? failure.message : 'Could not create the user.'); }
  }
  async function bulk(event: FormEvent) {
    event.preventDefault();
    await act('Import finished', () => send('POST', '/users/import', { csv }));
  }
  return <div className="content-grid">
    <Panel title="Add a person" subtitle="They get a temporary password that must be changed at first sign-in.">
      <form className="stack" onSubmit={submit}>
        <Field label="Username"><input required pattern="[a-z][a-z0-9._-]{1,63}" placeholder="e.g. student1 (lower case, no spaces)" value={form.username} onChange={e => setForm({ ...form, username: e.target.value })} /></Field>
        <Field label="Full name"><input placeholder="e.g. Student One" value={form.full_name} onChange={e => setForm({ ...form, full_name: e.target.value })} /></Field>
        <Field label="Email"><input type="email" placeholder="optional" value={form.email} onChange={e => setForm({ ...form, email: e.target.value })} /></Field>
        <Field label="Role"><select value={form.role} onChange={e => setForm({ ...form, role: e.target.value })}>{['researcher', 'consumer', 'producer', 'operator', 'auditor', 'admin'].map(r => <option key={r}>{r}</option>)}</select></Field>
        <div className="button-row"><Button variant="primary" type="submit">Create</Button></div>
      </form>
    </Panel>
    <Panel title="Import a class list" subtitle="CSV with a header row: username, role, full_name, email. Add each person to a project afterwards, under Project membership.">
      <form className="stack" onSubmit={bulk}>
        <textarea rows={7} value={csv} onChange={e => setCsv(e.target.value)} placeholder={'username,role,full_name,email\nasha,researcher,Asha R,asha@example.edu'} />
        <div className="button-row"><Button type="submit" disabled={csv.length < 10}>Import</Button></div>
      </form>
    </Panel>
  </div>;
}

// ------------------------------------------------------------------------------------------------ usage, budgets, disputes

export function UsagePage({ role }: { role: string }) {
  const [days, setDays] = useState(30);
  const { data: usage, error } = useV2<UsageRow[]>(`/usage?days=${days}`, 30000, ['meter']);
  const { data: budgets } = useV2<Budget[]>('/budgets', 30000, ['meter', 'alert']);
  const { data: projectCredits } = useV2<ProjectCredits[]>('/projects', 30000, ['meter']);
  const { data: grid } = useV2<CarbonFeed>('/carbon', 300000);
  const { data: disputes, refresh: refreshDisputes } = useV2<Dispute[]>('/disputes', 30000, ['meter']);
  const { data: reconcile } = useV2<{ ok: boolean; charged_cents: number; paid_out_cents: number; held_cents: number; ledger_held_cents: number }>(['admin', 'auditor'].includes(role) ? '/credits/reconcile' : null, 60000);
  const admin = role === 'admin';
  const total = (usage ?? []).reduce((acc, r) => ({ alloc: acc.alloc + r.allocated_gpu_hours, used: acc.used + r.used_gpu_hours, kwh: acc.kwh + r.energy_kwh, co2: acc.co2 + r.carbon_kg, cr: acc.cr + r.charged_credits }), { alloc: 0, used: 0, kwh: 0, co2: 0, cr: 0 });
  return <Page title="Usage and budgets" subtitle="How much GPU work each project did, at what rate and for how long; what it cost in credits, energy and carbon.">
    <Problem error={error} />
    <div className="mb-4 grid grid-cols-2 gap-3 lg:grid-cols-5">
      <Stat label="Allocated" value={num(total.alloc, 1) + ' h'} hint="GPU-hours" />
      <Stat label="Busy" value={total.alloc ? pct(total.used / total.alloc) : '—'} hint="share of allocated time the GPU was working" />
      <Stat label="Charged" value={num(total.cr, 2) + ' cr'} hint="verified intervals only" />
      <Stat label="Energy" value={num(total.kwh, 2) + ' kWh'} />
      <Stat label="Carbon" value={num(total.co2, 2) + ' kg'} hint={usage?.[0]?.carbon_basis} />
    </div>
    <GridCarbon feed={grid} />
    <Panel title="GPU usage by project" action={<select aria-label="Period" value={days} onChange={e => setDays(Number(e.target.value))}><option value={7}>7 days</option><option value={30}>30 days</option><option value={90}>90 days</option></select>}>
      {!usage ? <p className="muted">Loading…</p> : !usage.length ? <Empty title="No metered usage in this period" /> :
        <TableScroll label="GPU usage by project"><table><thead><tr><th>Project</th><th className="!text-right">Allocated h</th><th className="!text-right">Busy h</th><th className="!text-right">Idle h</th><th className="!text-right">Verified h</th><th className="!text-right">kWh</th><th className="!text-right">kg CO₂</th><th className="!text-right">Charged cr</th></tr></thead>
          <tbody>{usage.map(r => <tr key={r.name}><td><strong className="text-[13px]">{r.name}</strong></td>
            {[r.allocated_gpu_hours, r.used_gpu_hours, r.idle_gpu_hours, r.verified_gpu_hours, r.energy_kwh, r.carbon_kg, r.charged_credits].map((v, i) => <td key={i} className="text-right tabular-nums">{num(v, 2)}</td>)}</tr>)}</tbody></table></TableScroll>}
    </Panel>
    <div className="content-grid">
      <Panel title="Budgets" subtitle="Soft thresholds alert; the hard limit blocks new work or suspends running work.">
        {!budgets ? <p className="muted">Loading…</p> : !budgets.length ? <Empty title="No budgets set" /> : <div className="stack">{budgets.map(b => <div key={b.id}>
          <div className="flex justify-between text-[13px]"><span>{b.scope_type} {b.scope_id.slice(0, 10)} · {b.period}</span><span className="tabular-nums">{credits(b.spent_cents)} / {credits(b.limit_cents)} cr</span></div>
          <Meter value={b.limit_cents ? b.spent_cents / b.limit_cents : 0} /> <small className="muted">burn {credits(b.burn_cents_hour)} cr/h · at the limit: {b.hard_action} · alerts at {b.soft_thresholds.map(t => pct(t)).join(', ')}</small>
          <small className={cn(b.before_period_end ? 'text-warning' : 'muted')}>{budgetOutlook(b)}</small></div>)}</div>}
      </Panel>
      <Panel title="Project credits" subtitle="Each project's credit balance and, at its spending rate over the last 15 minutes, when it runs out.">
        {!projectCredits ? <p className="muted">Loading…</p> : !projectCredits.length ? <Empty title="No projects yet" /> :
          <TableScroll label="Project credits"><table><thead><tr><th>Project</th><th className="!text-right">Balance cr</th><th className="!text-right">Burn cr/h</th><th>Runs out</th></tr></thead>
            <tbody>{projectCredits.map(p => <tr key={p.id}><td><strong className="text-[13px]">{p.name}</strong><small>{p.slug}</small></td>
              <td className="text-right tabular-nums">{credits(p.credits.balance_cents)}</td><td className="text-right tabular-nums">{credits(p.credits.burn_cents_per_hour)}</td>
              <td className={cn(p.credits.hours_left != null && p.credits.hours_left < 24 && 'text-warning')}>{p.credits.balance_cents <= 0 ? 'no credits left'
                : p.credits.exhausted_at ? `${date(p.credits.exhausted_at)} (in ${hours((p.credits.hours_left ?? 0) * 3600)})` : 'not spending'}</td></tr>)}</tbody></table></TableScroll>}
      </Panel>
      <Panel title="Open disputes" subtitle="Time that ran but could not be verified is not charged until an administrator reviews the evidence.">
        {!disputes ? <p className="muted">Loading…</p> : !disputes.length ? <Empty title="No open disputes" /> : <div className="stack">{disputes.map(d => <Card key={d.id} className="p-3">
          <div className="text-[13px]"><a href={'#/platform/workloads/' + d.workload_id}>workload {d.workload_id.slice(0, 10)}</a> on {d.node_id}: {credits(d.cents)} cr</div><small className="muted">{d.reason}</small>
          {admin && <div className="button-row mt-2">
            <Button size="sm" onClick={() => void act('Charged', () => send('POST', `/disputes/${d.id}`, { decision: 'charge' }), refreshDisputes)}>Charge (work was real)</Button>
            <Button size="sm" variant="outline" onClick={() => void act('Waived', () => send('POST', `/disputes/${d.id}`, { decision: 'waive' }), refreshDisputes)}>Waive</Button></div>}
        </Card>)}</div>}
      </Panel>
    </div>
    {reconcile && <Panel title="Ledger check" subtitle="Double-entry check: every credit charged to a project was paid out to a GPU owner or the platform, and holds match the ledger.">
      <p>{reconcile.ok ? <Badge tone="green">balanced</Badge> : <Badge tone="red">MISMATCH</Badge>} charged {credits(reconcile.charged_cents)} · paid out {credits(reconcile.paid_out_cents)} · held {credits(reconcile.held_cents)} (ledger {credits(reconcile.ledger_held_cents)})</p>
    </Panel>}
  </Page>;
}

// ------------------------------------------------------------------------------------------------ monitoring

export function HealthPage({ role }: { role: string }) {
  const { data, error, refresh } = useV2<Health>('/monitoring', 8000);
  const ops = ['admin', 'operator'].includes(role);
  const tone = (s: string) => s === 'CRITICAL' ? 'red' : s === 'WARNING' ? 'gold' : s === 'UNKNOWN' || s === 'UNREACHABLE' ? 'slate' : 'green';
  return <Page title="Fleet health" subtitle="Nagios-style checks per node and GPU: soft states retry before becoming hard, flapping is damped, and planned downtime silences alerts.">
    <Problem error={error} />
    {data && <div className="mb-4 flex flex-wrap gap-2">{Object.entries(data.counts).map(([k, v]) => <Badge key={k} tone={tone(k) as 'red'}>{v} {k}</Badge>)}</div>}
    <Panel title="Problems">
      {!data ? <p className="muted">Loading…</p> : !data.problems.length ? <Empty title="All checks OK" /> :
        <TableScroll label="Health checks"><table><thead><tr><th>Host</th><th>Check</th><th>State</th><th>Output</th>{ops && <th />}</tr></thead>
          <tbody>{data.problems.map(c => <tr key={c.id}>
            <td><strong className="font-mono text-[12.5px]">{c.host}</strong></td><td>{c.service}</td>
            <td><Badge tone={tone(c.state) as 'red'}>{c.state}</Badge> <small>{c.state_type} {c.attempt}/{c.max_attempts}{c.flapping ? ' · flapping' : ''}{c.acknowledged ? ` · ack ${c.ack_by}` : ''}</small></td>
            <td><small>{c.output}</small></td>
            {ops && <td><div className="button-row">
              {!c.acknowledged && <Button size="sm" variant="outline" onClick={() => { const m = window.prompt('Acknowledge with a comment:', 'Looking into it'); if (m) void act('Acknowledged', () => send('POST', `/monitoring/checks/${c.id}/ack`, { comment: m }), refresh); }}>Acknowledge</Button>}
              <Button size="sm" variant="ghost" onClick={() => { const h = window.prompt(`Schedule downtime for ${c.host} (hours):`, '2'); if (h) void act('Downtime scheduled', () => send('POST', '/monitoring/downtime', { host: c.host, hours: Number(h), comment: 'scheduled from the console' }), refresh); }}>Downtime</Button>
            </div></td>}
          </tr>)}</tbody></table></TableScroll>}
    </Panel>
    <Panel title="Notifications">
      {!data ? null : !data.alerts.length ? <Empty title="No notifications yet" /> : <ul className="stack">{data.alerts.slice(0, 40).map(a => <li key={a.id} className={cn(a.suppressed && 'opacity-60')}>
        <small className="muted">{date(a.at)}</small> <Badge tone={tone(a.state) as 'red'}>{a.kind}</Badge> <span className="font-mono text-[12px]">{a.host}</span> {a.service}: {a.message}{a.suppressed ? ' (suppressed)' : ''}</li>)}</ul>}
    </Panel>
  </Page>;
}

// ------------------------------------------------------------------------------------------------ integrity

export function IntegrityPage() {
  const [days, setDays] = useState(7);
  const { data, error } = useV2<{ findings: Finding[]; counts: Record<string, number>; errors: Record<string, string> }>(`/integrity?days=${days}`, 60000);
  const { data: chain } = useV2<{ ok: boolean; entries: number; broken_at?: number; reason?: string }>('/audit/verify', 60000);
  const [open, setOpen] = useState<number | null>(null);
  const tone = (s: string) => s === 'critical' ? 'red' : s === 'warning' ? 'gold' : 'slate';
  return <Page title="Integrity" subtitle="Abuse the per-interval checks cannot see alone: idle hoarding, self-dealing, credit rings, separation of duties, nodes that only work when challenged, and one GPU registered twice.">
    <Problem error={error} />
    <Panel title="Findings" subtitle="Evidence for a person to review, never automatic punishment. Open a finding for the numbers it rests on."
      action={<select aria-label="Window" value={days} onChange={e => setDays(Number(e.target.value))}><option value={1}>1 day</option><option value={7}>7 days</option><option value={30}>30 days</option></select>}>
      {data && Object.keys(data.errors).length > 0 && <Notice>Some detectors failed: {Object.entries(data.errors).map(([k, v]) => `${k}: ${v}`).join('; ')}</Notice>}
      {!data ? <p className="muted">Scanning…</p> : !data.findings.length ? <Empty title="Nothing suspicious in this window" /> :
        <div className="stack">{data.findings.map((f, i) => <Card key={i} className="p-3">
          <button type="button" className="w-full text-left" onClick={() => setOpen(open === i ? null : i)} aria-expanded={open === i}>
            <div className="flex flex-wrap items-center gap-2"><Badge tone={tone(f.severity) as 'red'}>{f.severity}</Badge><Badge>{f.kind.replace('_', ' ')}</Badge><strong className="text-[13px]">{f.subject}</strong></div>
            <p className="mt-1 text-[13px]">{f.summary}</p></button>
          {open === i && <pre className="mt-2 max-h-72 overflow-auto rounded-lg bg-panel-2 p-2 font-mono text-[11.5px]">{JSON.stringify(f.evidence, null, 2)}</pre>}
        </Card>)}</div>}
    </Panel>
    <Panel title="Audit chain" subtitle="Every administrative action is a hash-chained entry; editing or deleting any past entry breaks the chain from that point.">
      {!chain ? <p className="muted">Verifying…</p> : chain.ok ? <p><Badge tone="green">intact</Badge> {chain.entries} entries verified.</p>
        : <Notice>Chain broken at entry {chain.broken_at}: {chain.reason}</Notice>}
    </Panel>
  </Page>;
}

// ------------------------------------------------------------------------------------------------ digital twin

const VARIANTS: Record<string, Record<string, unknown>> = {
  'Spread instead of bin-pack': { strategy: 'spread' },
  'No reclaim or priority preemption': { reclaim: false },
  'No verification': { verification: false },
  'Higher load (1.2)': { synthetic_load: 1.2 },
  'Checkpoint every 30 min': { checkpoint_minutes: 30 },
  'Quotas at 100% of capacity': { quota_fraction: 1.0 },
  'Carbon-aware batch and training': { carbon_aware: true },
};

export function TwinPage({ role }: { role: string }) {
  const { data: runs, error, refresh } = useV2<TwinRun[]>('/twin/runs', 3000);
  const [selected, setSelected] = useState<string | null>(null);
  const { data: run } = useV2<TwinRun>(selected ? `/twin/runs/${selected}` : null, 3000);
  const ops = ['admin', 'operator'].includes(role);
  useEffect(() => { if (!selected && runs?.length) setSelected(runs[0].id); }, [runs, selected]);
  return <Page title="Digital twin" subtitle="Simulate the platform on a real Alibaba GPU-cluster trace (or synthetic load, or the current fleet) and compare what-if policies before changing them. Results are simulations."
    action={<LinkButton to={selected ? `/platform/twin3d/${selected}` : '/platform/twin3d'}>See it in 3D</LinkButton>}>
    <Problem error={error} />
    {ops && <TwinForm onStarted={id => { setSelected(id); void refresh(); }} />}
    <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_minmax(0,2.2fr)]">
      <Panel title="Runs">{!runs ? <p className="muted">Loading…</p> : !runs.length ? <Empty title="No runs yet" /> :
        <div className="stack max-h-[36rem] overflow-auto">{runs.map(r => <button type="button" key={r.id} onClick={() => setSelected(r.id)} className={cn('rounded-lg border p-2.5 text-left', selected === r.id ? 'border-primary-line bg-primary-soft' : 'border-border')}>
          <div className="flex items-center justify-between"><strong className="font-mono text-[12.5px]">{r.id}</strong><Status value={r.status} /></div>
          <small className="muted">{r.fleet ? 'current fleet' : String(r.base.trace)} · {String(r.base.nodes)} nodes · {String(r.base.hours)} h · {r.variants.length} variant(s) · {r.created_by} · {ago(r.created_at)}</small></button>)}</div>}
      </Panel>
      <Panel title="Results" subtitle="Same seed and trace for every variant, so differences come from the change alone."
        action={run?.status === 'succeeded' ? <a className="text-[12.5px]" href={`#/platform/twin3d/${run.id}`}>Replay this run in 3D</a> : undefined}>
        {!run ? <p className="muted">Pick a run.</p> : run.status === 'failed' ? <Notice>{run.error}</Notice> : !run.results?.length ? <p className="muted">Simulating…</p> : <TwinResults run={run} />}
      </Panel>
    </div>
  </Page>;
}

function TwinForm({ onStarted }: { onStarted: (id: string) => void }) {
  const [base, setBase] = useState({ trace: 'openb', nodes: 32, hours: 24, strategy: 'binpack', tenants: 4, mtbf_hours: 0, dishonest_fraction: 0, synthetic_load: 0.85, seed: 7, carbon: 'recorded' });
  const [variants, setVariants] = useState<string[]>(['Spread instead of bin-pack']);
  const [fleet, setFleet] = useState(false);
  async function submit(event: FormEvent) {
    event.preventDefault();
    try {
      const r = await send<TwinRun>('POST', '/twin/runs', { base, fleet, variants: variants.map(name => ({ name, overrides: VARIANTS[name] })) });
      toast.success('Simulation started'); onStarted(r.id);
    } catch (failure) { toast.error(failure instanceof Error ? failure.message : 'Could not start.'); }
  }
  const set = (k: string, v: unknown) => setBase({ ...base, [k]: v });
  return <Panel title="Run a what-if">
    <form className="grid gap-3 md:grid-cols-4" onSubmit={submit}>
      <Field label="Workload"><select value={fleet ? 'fleet' : base.trace} onChange={e => { setFleet(e.target.value === 'fleet'); if (e.target.value !== 'fleet') set('trace', e.target.value); }}>
        <option value="openb">Alibaba GPU trace (openb)</option><option value="synthetic">Synthetic DL cluster</option><option value="fleet">Our current fleet</option></select></Field>
      <Field label="Nodes"><input type="number" min={1} max={400} value={base.nodes} disabled={fleet} onChange={e => set('nodes', Number(e.target.value))} /></Field>
      <Field label="Hours"><input type="number" min={0.5} max={336} value={base.hours} onChange={e => set('hours', Number(e.target.value))} /></Field>
      <Field label="Placement"><select value={base.strategy} onChange={e => set('strategy', e.target.value)}><option value="binpack">Bin-pack</option><option value="spread">Spread</option></select></Field>
      <Field label="Offered load" hint="Share of capacity the arrivals ask for."><input type="number" min={0.1} max={3} step={0.05} value={base.synthetic_load} onChange={e => set('synthetic_load', Number(e.target.value))} /></Field>
      <Field label="GPU MTBF (hours)" hint="0 = no failures."><input type="number" min={0} value={base.mtbf_hours} onChange={e => set('mtbf_hours', Number(e.target.value))} /></Field>
      <Field label="Dishonest nodes" hint="Share that bill for work they do not do."><input type="number" min={0} max={1} step={0.05} value={base.dishonest_fraction} onChange={e => set('dishonest_fraction', Number(e.target.value))} /></Field>
      <Field label="Seed"><input type="number" value={base.seed} onChange={e => set('seed', Number(e.target.value))} /></Field>
      <Field label="Grid carbon" hint="Live uses today's NESO forecast, so the run cannot be repeated exactly later."><select value={base.carbon} onChange={e => set('carbon', e.target.value)}>
        <option value="recorded">Recorded (Oct 2025, repeatable)</option><option value="live">Live forecast (next 24 h)</option></select></Field>
      <fieldset className="md:col-span-3"><legend className="text-[13px]">Compare against</legend><div className="flex flex-wrap gap-3">{Object.keys(VARIANTS).map(name =>
        <label key={name} className="flex items-center gap-1.5 text-[13px]"><input type="checkbox" checked={variants.includes(name)} onChange={e => setVariants(e.target.checked ? [...variants, name] : variants.filter(v => v !== name))} />{name}</label>)}</div></fieldset>
      <div className="button-row md:justify-end"><Button variant="primary" type="submit">Simulate</Button></div>
    </form>
  </Panel>;
}

function TwinResults({ run }: { run: TwinRun }) {
  const results = run.results ?? [];
  const keys: [string, string, (v: number) => string][] = [['allocation_rate', 'Allocated', pct], ['busy_rate', 'Busy', pct], ['mean_fragmentation', 'Fragmentation', pct],
    ['preemptions', 'Preemptions', v => num(v, 0)], ['lost_gpu_hours', 'Lost GPU-h', v => num(v, 1)], ['energy_kwh', 'kWh', v => num(v, 0)], ['carbon_kg', 'kg CO₂', v => num(v, 0)], ['mean_carbon_g_kwh', 'g CO₂/kWh', v => num(v, 0)],
    ['carbon_deferred_jobs', 'Held for cleaner power', v => num(v, 0)],
    ['jain_fairness', 'Fairness (Jain)', v => num(v, 3)], ['jobs_completed', 'Jobs done', v => num(v, 0)]];
  const chart = (results[0]?.series ?? []).map((point, i) => Object.fromEntries([['t', point.t_h], ...results.map(r => [r.name, r.series[i]?.allocated ?? null])]));
  const kinds = [...new Set(results.flatMap(r => Object.keys(r.wait_seconds)))];
  return <div className="stack">
    <small className="muted">{results[0].trace.trace} · {results[0].capacity_gpus} GPUs</small>
    <TableScroll label="Results"><table><thead><tr><th>Metric</th>{results.map(r => <th key={r.name} className="!text-right">{r.name}</th>)}</tr></thead>
      <tbody>{keys.map(([k, label, fmt]) => <tr key={k}><td>{label}</td>{results.map(r => <td key={r.name} className="text-right tabular-nums">{r.summary[k] != null ? fmt(r.summary[k]) : '—'}</td>)}</tr>)}
        {kinds.map(kind => <tr key={kind}><td>Wait p95, {kind}</td>{results.map(r => <td key={r.name} className="text-right tabular-nums">{hours(r.wait_seconds[kind]?.p95)}</td>)}</tr>)}
        {results.some(r => r.integrity) && <tr><td>Fake share of billing</td>{results.map(r => <td key={r.name} className="text-right tabular-nums">{r.integrity ? pct(r.integrity.fake_share_of_billing as number) : '—'}</td>)}</tr>}
      </tbody></table></TableScroll>
    <div className="h-60"><ResponsiveContainer><LineChart data={chart}>
      <CartesianGrid stroke="var(--border)" /><XAxis dataKey="t" stroke="var(--muted)" unit=" h" /><YAxis stroke="var(--muted)" domain={[0, 1]} tickFormatter={v => Math.round(v * 100) + '%'} />
      <Tooltip contentStyle={tooltip} formatter={v => pct(typeof v === 'number' ? v : null)} /><Legend />
      {results.map((r, i) => <Line key={r.name} dataKey={r.name} stroke={palette[i % palette.length]} dot={false} strokeWidth={2} isAnimationActive={false} />)}
    </LineChart></ResponsiveContainer></div>
  </div>;
}

// ------------------------------------------------------------------------------------------------ routing

export function PlatformRoute({ route, role }: { route: string; role: string }) {
  const parts = route.split('/');  // ['', 'platform', page, id]
  const page = parts[2] ?? 'fleet';
  return <><LiveIndicator />{platformPage(page, parts[3], role)}</>;
}

function platformPage(page: string, id: string | undefined, role: string) {
  if (page === 'workloads' && id) return <WorkloadDetail key={id} id={id} role={role} />;
  if (page === 'workloads') return <WorkloadsPage role={role} />;
  if (page === 'allocations') return <AllocationsPage role={role} />;
  if (page === 'people' && id) return <PersonDetail key={id} id={id} />;
  if (page === 'people') return <PeoplePage role={role} />;
  if (page === 'usage') return <UsagePage role={role} />;
  if (page === 'health') return <HealthPage role={role} />;
  if (page === 'integrity') return <IntegrityPage />;
  if (page === 'agreements') return <AgreementsPage role={role} />;
  if (page === 'twin') return <TwinPage role={role} />;
  if (page === 'twin3d') return <Suspense fallback={<p className="muted">Loading the 3D digital twin…</p>}><Twin3DPage role={role} runId={id} /></Suspense>;
  if (page === 'scheduler') return <SchedulerPage />;
  if (page === 'reputation') return <ReputationPage />;
  return <FleetPage role={role} />;
}

function WorkJournalView({job, verify, admin, refresh}: {job:string; verify:Verify; admin:boolean; refresh:()=>void}) {
  const [count, change] = useState(1);
  const j = verify.work_journal;
  const close = (n:number) => void act('Shadow journal updated', () =>
    send('POST', '/workloads/'+job+'/shadow?refund_through='+n), refresh);
  return <details className="mt-3">
    <summary>Work journal sandbox / {j?.source ?? verify.work_quote?.source}</summary>
    <p>Persistent exercise only. No funds move. Simulated runs assume every requested row succeeds. Physical estimates require signed evidence and replay agreement.</p>
    {!j && <p>{verify.work_quote?.accepted} rows at 0.10 credits each. The producer gets 80%.</p>}
    {!j && admin && <Button onClick={()=>close(0)}>Record sandbox close</Button>}
    {j && <>
      <p role="status">{j.reconciled ? 'Balanced' : 'Divergence detected. Stop and investigate.'} / {j.accepted} accepted / {j.refunded} refunded</p>
      <p>Millicents held {j.held_mc}, released {j.released_mc}, net {j.net_mc}</p>
      <TableScroll label="Work journal"><table><caption>Sandbox entries in millicents</caption>
        <thead><tr><th>Transaction</th><th>Project</th><th>Producer</th><th>Platform</th></tr></thead>
        <tbody>{j.transactions.map(t=><tr key={t.id}><td>{t.id}</td><td>{t.delta.project}</td><td>{t.delta.producer}</td><td>{t.delta.platform}</td></tr>)}</tbody>
      </table></TableScroll>
      {admin && j.reconciled && j.refunded < j.accepted && <>
        <label>Refund the first N rows, including earlier refunds<input type="number" min={j.refunded+1} max={j.accepted} value={count} onChange={e=>change(+e.target.value)}/></label>
        <Button disabled={!Number.isInteger(count)||count<=j.refunded||count>j.accepted} onClick={()=>close(count)}>Record sandbox reversal</Button>
      </>}
    </>}
  </details>;
}
