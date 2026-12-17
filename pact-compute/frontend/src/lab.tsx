// Lab: the research side of PACT in one place (automata, integrity, the digital twin, energy and carbon) and the
// classic exchange that the platform grew from.
import { ArrowUpRight, Boxes, FileSignature, Gauge, BarChart3, FlaskConical, GraduationCap, Leaf, Network, Play, ScanSearch, ShieldAlert, Siren, Store, Wand2, type LucideIcon } from 'lucide-react';
import { useEffect, useState } from 'react';
import { CartesianGrid, ComposedChart, Line, ReferenceArea, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { Empty, Notice, num, Page, Panel, TableScroll } from './shared';
import { Button, Card } from './ui';
import { Badge, SectionTitle, Stat } from './ui/kit';
import { ProvChip } from './calibration';
import { GridCarbon, type CarbonFeed } from './platform';
import { READ_ALL, useV2, v2 } from './v2';

type Area = { to: string; title: string; text: string; icon: LucideIcon; roles?: string[]; hide?: string[] };
const RESEARCH: Area[] = [
  { to: '/campus', title: 'Automata research', icon: GraduationCap, text: 'Written lab rules become temporal-logic monitors; pricing bots are learned as automata and checked against them.' },
  { to: '/campus/policies', title: 'Policy studio', icon: Wand2, text: 'Compile a plain-English rule into an automaton and see each state and the words it came from.' },
  { to: '/campus/audit', title: 'Audit lab', icon: ScanSearch, text: 'Learn a behaviour automaton from a bot\'s actions and find reward-and-punishment patterns.' },
  { to: '/campus/simulate', title: 'Simulation lab', icon: Play, text: 'Competitive, reward-punishment and Q-learning bots on modelled or real demand.' },
  { to: '/lab/collusion', title: 'Live collusion watch', icon: Siren, text: 'Prices stream hour by hour; learned automata and live probes catch producers who punish each other\'s price cuts, side by side with price-only tests.' },
  { to: '/campus/results', title: 'Study results', icon: BarChart3, text: 'The reproduced RQ1 and agent-study numbers, with their seeds.' },
  { to: '/platform/agreements', title: 'Contract agreements', icon: FileSignature, text: 'The Phase-1 governance loop on the platform: plain-English agreements compiled clause by clause, a protocol automaton, a clause-level audit and producers\' pricing automata.' },
  { to: '/platform/integrity', title: 'Integrity', icon: ShieldAlert, roles: ['admin', 'auditor'], text: 'Hoarding, self-dealing, credit rings, challenge gaming and duplicate GPUs, with the evidence behind each finding.' },
  { to: '/platform/twin', title: 'Digital twin', icon: Network, roles: READ_ALL, text: 'Replay the Alibaba GPU trace or our own fleet and compare scheduling policies before changing them.' },
  { to: '/platform/twin3d', title: '3D digital twin', icon: Boxes, roles: [...READ_ALL, 'researcher'], text: 'The fleet as racks of GPUs coloured by state, live or replayed from a twin run: arrivals, queues, borrowing and reclaim, GPU by GPU.' },
  { to: '/lab/carbon', title: 'Energy and carbon', icon: Leaf, text: 'How each job\'s CO₂ is estimated (energy x PUE x grid intensity), per-job receipts, and flexible work moved to cleaner hours within its deadline.' },
  { to: '/lab/calibration', title: 'Why these simulated numbers', icon: Gauge, text: 'Every metric a simulated GPU reports, the real measurements it was fitted to, and its error on a GPU it never saw.' },
  { to: '/research', title: 'Research Lab', icon: FlaskConical, hide: ['producer', 'consumer'], text: 'Scheduling experiments on the real-trace datasets: FCFS, EDF, CP-SAT and carbon-aware placement.' },
  { to: '/market', title: 'Classic GPU exchange', icon: Store, text: 'The original marketplace: offers, quotes and bookings with policy-checked agreements.' },
];

export function LabHome({ role }: { role: string }) {
  const areas = RESEARCH.filter(a => (!a.roles || a.roles.includes(role)) && !(a.hide ?? []).includes(role));
  return <Page title="Lab" subtitle="What makes PACT more than a scheduler: formal rules as automata, learned behaviour checked against them, verified compute, integrity detection, and energy-aware simulation.">
    <SectionTitle count={areas.length}>Research areas</SectionTitle>
    <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">{areas.map(({ to, title, text, icon: Icon }) =>
      <a key={to} href={'#' + to} className="group block text-text">
        <Card className="h-full p-4 transition-colors group-hover:border-primary-line">
          <div className="flex items-center justify-between"><span className="grid h-9 w-9 place-items-center rounded-lg bg-primary-soft text-primary"><Icon size={17} /></span>
            <ArrowUpRight size={16} className="text-muted transition-transform group-hover:-translate-y-0.5 group-hover:translate-x-0.5 group-hover:text-primary" /></div>
          <strong className="mt-3 block text-[14px]">{title}</strong><p className="mt-1 text-[12.5px] leading-snug text-muted">{text}</p></Card></a>)}</div>
    <Panel title="How the pieces fit" subtitle="One loop: rules are compiled, behaviour is observed and learned, the two are compared, and the rules are repaired.">
      <ol className="grid gap-2 text-[13px] md:grid-cols-4">{[
        ['Specify', 'A written rule becomes an automaton (Policy studio, platform rules).'],
        ['Observe', 'Every 10 s of GPU work is metered, verified and signed; agents\' actions are logged.'],
        ['Learn and compare', 'Behaviour automata are learned (AALpy) and checked against the rules (Audit lab, Integrity).'],
        ['Repair and replay', 'Changed rules and policies are tried in the digital twin before they go live.'],
      ].map(([title, text], i) => <li key={title} className="rounded-xl border border-border bg-panel-2 p-3"><span className="text-[11px] font-semibold text-primary">STEP {i + 1}</span>
        <strong className="mt-1 block">{title}</strong><span className="text-[12.5px] text-muted">{text}</span></li>)}</ol>
    </Panel>
  </Page>;
}

type Decision = { defer: boolean; reason: string; intensity_now: number | null; chosen_intensity: number | null; chosen_start: number; at: number;
  slack_total_s: number; slack_used_s: number; runtime_s: number; deadline_at: number | null; co2_now_g?: number; co2_chosen_g?: number; co2_saved_g?: number;
  energy_kwh_est?: number; saving_fraction?: number; power_w_est?: number; power_source?: string; template?: string };
type ChainStep = { step: string; value: number | null; unit: string; provenance: string; how: string };
type JobRow = { workload_id: string; name: string; template: string; kind: string; status: string; provenance: string; energy_provenance: string;
  energy_kwh: number; g_co2: number; if_run_immediately_g: number; saved_g: number; waited_s: number; interval_count: number;
  start: number | null; end: number | null; deferred: boolean; decision: Decision | null; intensity_sources: string[] };
type Footprint = { factor: string; pue: number; pue_info: { value: number; source: string; alternatives: { value: number; label: string }[] };
  factors: Record<string, { label: string; source: string; provenance: string; verified?: boolean }>; intensity_source: string; intensity_note: string;
  timeline: { start: number; intensity: number; source: string }[]; now: number; jobs: JobRow[];
  totals: { energy_kwh: number; g_co2: number; if_run_immediately_g: number; saved_g: number; deferred_jobs: number; jobs: number };
  default_job: { template: string; runtime_hours: number; finish_within_hours: number; note: string; plan: Decision };
  evaluation: null | { summary: Record<string, unknown>; config: Record<string, unknown> }; references: string[] };
type Receipt = { chain: ChainStep[]; g_co2: number; if_run_immediately_g: number; saved_g: number; interval_count: number; name: string;
  intensity_sources: string[]; decision: Decision | null; energy_provenance: string };

const hhmm = (ts: number) => new Date(ts * 1000).toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' });
const g = (v: number | null | undefined) => v == null ? '—' : v >= 1000 ? num(v / 1000, 2) + ' kg' : num(v, 1) + ' g';
const hrs = (s: number | null | undefined) => s == null ? '—' : num(s / 3600, 1) + ' h';

function Chain({ steps }: { steps: ChainStep[] }) {
  return <div className="grid gap-2 md:grid-cols-4">{steps.map(st => <div key={st.step} className="rounded-xl border border-border bg-panel-2 p-3">
    <div className="flex items-center justify-between gap-2"><strong className="text-[13px]">{st.step}</strong><ProvChip p={st.provenance} /></div>
    <div className="mt-1 text-xl font-semibold tabular-nums">{st.value == null ? '—' : num(st.value, st.unit === 'kWh' ? 4 : 2)} <span className="text-[12px] font-normal text-muted">{st.unit}</span></div>
    <p className="mt-1 text-[12px] leading-snug text-muted">{st.how}</p></div>)}</div>;
}

function DecisionCard({ d }: { d: Decision }) {
  return <div className="grid gap-3 md:grid-cols-4">
    <Stat label="Intensity if started now" value={num(d.intensity_now, 0)} hint="gCO₂/kWh, mean over the run" tone="red" />
    <Stat label="Chosen start" value={d.defer ? hhmm(d.chosen_start) : 'now'} hint={d.defer ? `${num(d.chosen_intensity, 0)} gCO₂/kWh` : d.reason} tone={d.defer ? 'green' : 'slate'} />
    <Stat label="Slack used" value={hrs(d.slack_used_s)} hint={`of ${hrs(d.slack_total_s)} before the deadline`} tone="blue" />
    <Stat label="CO₂ saved (expected)" value={g(d.co2_saved_g)} hint={`${g(d.co2_now_g)} now → ${g(d.co2_chosen_g)} chosen`} tone="green" />
  </div>;
}

export function CarbonPage() {
  const [factor, setFactor] = useState('gb');
  const [pue, setPue] = useState<number | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const query = `/carbon/footprint?factor=${factor}` + (pue != null ? `&pue=${pue}` : '');
  const { data: grid } = useV2<CarbonFeed>('/carbon', 300000);
  const { data, error } = useV2<Footprint>(query, 30000);
  const { data: receipt } = useV2<Receipt>(open ? `/carbon/receipts/${open}?factor=${factor}` + (pue != null ? `&pue=${pue}` : '') : null);
  const [form, setForm] = useState({ template: 'resnet50-train', runtime_hours: 1.5, finish_within_hours: 12 });
  const [whatIf, setWhatIf] = useState<Decision | null>(null);
  useEffect(() => { setWhatIf(null); }, [factor, pue]);
  async function plan() {
    setWhatIf(await v2<Decision>('/carbon/plan', { method: 'POST', body: JSON.stringify({ ...form, factor, pue }) }));
  }
  const shown = whatIf ?? data?.default_job.plan ?? null;
  const chartData = (data?.timeline ?? []).map(t => ({ t: t.start, g: t.intensity, forecast: t.source === 'forecast' ? t.intensity : null }));
  const placed = (data?.jobs ?? []).filter(j => j.start && j.end);
  const fleetChain: ChainStep[] = data ? [
    { step: 'Energy', value: data.totals.energy_kwh, unit: 'kWh', provenance: 'measured', how: 'Metered board energy of every 10 s interval: measured on real GPUs, calibrated power on simulated ones.' },
    { step: 'x PUE', value: data.pue, unit: '', provenance: 'modelled', how: data.pue_info.source },
    { step: 'x grid intensity', value: data.totals.energy_kwh ? data.totals.g_co2 / (data.totals.energy_kwh * data.pue) : null, unit: 'gCO₂/kWh (energy-weighted)',
      provenance: data.factors[data.factor]?.provenance ?? 'modelled', how: data.factors[data.factor]?.source ?? '' },
    { step: '= emissions', value: data.totals.g_co2, unit: 'gCO₂', provenance: 'derived', how: 'Each interval\'s energy x PUE x the intensity of its half hour, summed.' },
  ] : [];
  const evalSummary = data?.evaluation?.summary as undefined | Record<string, { mean: number; ci95: number[] } & Record<string, { mean: number; ci95: number[] }>>;
  return <Page title="Energy and carbon" subtitle="How the CO₂ of every GPU job is estimated, step by step, and how flexible work is moved to cleaner hours within its deadline.">
    <div className="mb-3 flex flex-wrap items-center gap-3 text-[13px]">
      <label className="flex items-center gap-2">Grid factor <select value={factor} onChange={e => setFactor(e.target.value)}>
        <option value="gb">Great Britain, NESO half-hourly</option><option value="india">India grid average (to be checked against CEA)</option></select></label>
      <label className="flex items-center gap-2">PUE <select value={pue ?? ''} onChange={e => setPue(e.target.value ? Number(e.target.value) : null)}>
        <option value="">{data ? `${data.pue_info.value} (industry average, default)` : 'default'}</option>
        {data?.pue_info.alternatives.map(a => <option key={a.value} value={a.value}>{a.value}: {a.label}</option>)}</select></label>
      {factor === 'india' && <Badge tone="gold">Not yet verified against the CEA CO₂ Baseline Database</Badge>}
    </div>
    {error && <Notice>{error.message}</Notice>}
    <GridCarbon feed={grid} />
    <Panel title="Grid intensity and job placements" subtitle="Half-hourly gCO₂/kWh from 24 h ago to 24 h ahead. Shaded bands are jobs: green ones waited for a cleaner slot.">
      {!data ? <p className="muted">Loading…</p> : <>
        <div className="h-64"><ResponsiveContainer><ComposedChart data={chartData}>
          <CartesianGrid stroke="var(--border)" /><XAxis dataKey="t" type="number" domain={['dataMin', 'dataMax']} tickFormatter={hhmm} stroke="var(--muted)" />
          <YAxis stroke="var(--muted)" unit=" g" width={56} />
          <Tooltip labelFormatter={v => hhmm(Number(v))} contentStyle={{ background: 'var(--panel-2)', border: '1px solid var(--border-strong)', borderRadius: 10 }} />
          {placed.map(j => <ReferenceArea key={j.workload_id} x1={j.start!} x2={Math.max(j.end!, j.start! + 600)} fill={j.deferred ? 'var(--success)' : 'var(--primary)'} fillOpacity={0.18} ifOverflow="hidden" />)}
          <Line dataKey="g" name="gCO₂/kWh" stroke="var(--accent)" dot={false} isAnimationActive={false} />
          <ReferenceLine x={data.now} stroke="var(--text-2)" strokeDasharray="4 4" label={{ value: 'now', fill: 'var(--muted)', fontSize: 11 }} />
        </ComposedChart></ResponsiveContainer></div>
        <p className="mt-1 text-[12px] text-muted">Intensity source: {data.intensity_source}. {data.intensity_note} Past half hours without a forecast use the recorded NESO value for that time of day. <ProvChip p="real-trace" /></p>
      </>}
    </Panel>
    <Panel title="How CO₂ is estimated" subtitle="Energy × PUE × grid intensity = CO₂, for all visible jobs. Each step shows where its number comes from.">
      {data ? <Chain steps={fleetChain} /> : <p className="muted">Loading…</p>}
    </Panel>
    <Panel title="Fleet carbon totals" subtitle="The visible jobs' emissions and what they would have been had every job started the moment it was submitted.">
      {data && <div className="grid gap-3 md:grid-cols-4">
        <Stat label="Emitted" value={g(data.totals.g_co2)} hint={`${num(data.totals.energy_kwh, 3)} kWh across ${data.totals.jobs} jobs`} />
        <Stat label="If run immediately" value={g(data.totals.if_run_immediately_g)} hint="same energy, at the submission time's intensity" tone="red" />
        <Stat label="Saved by waiting" value={g(data.totals.saved_g)} hint="counterfactual minus actual" tone="green" />
        <Stat label="Jobs that waited" value={data.totals.deferred_jobs} hint="flexible batch and training jobs with a finish-by time" tone="blue" />
      </div>}
    </Panel>
    <Panel title="Deferral what-if" subtitle="The decision the scheduler would take for a flexible job submitted now. Preloaded with a ResNet-50 training run that must finish within 12 hours.">
      <div className="mb-3 flex flex-wrap items-end gap-3 text-[13px]">
        <label className="flex flex-col">Template<select value={form.template} onChange={e => setForm({ ...form, template: e.target.value })}>
          {['resnet50-train', 'bert-finetune', 'lora-finetune', 'gemm-burn', 'embeddings', 'llm-inference', 'workspace'].map(t => <option key={t}>{t}</option>)}</select></label>
        <label className="flex flex-col">Runtime (h)<input type="number" min={0.1} max={72} step={0.5} value={form.runtime_hours} onChange={e => setForm({ ...form, runtime_hours: Number(e.target.value) })} /></label>
        <label className="flex flex-col">Must finish within (h)<input type="number" min={0.5} max={72} step={1} value={form.finish_within_hours} onChange={e => setForm({ ...form, finish_within_hours: Number(e.target.value) })} /></label>
        <Button onClick={() => { plan().catch(() => undefined); }}>Plan this job</Button>
      </div>
      {shown ? <><DecisionCard d={shown} /><p className="mt-2 text-[13px]">{shown.reason} Estimated energy {num(shown.energy_kwh_est ?? null, 3)} kWh from the calibrated power of {shown.template ?? form.template} ({num(shown.power_w_est ?? null, 0)} W, <ProvChip p="calibrated" note={shown.power_source} />) × PUE {num(data?.pue ?? null, 2)}.
        Interactive and inference work never waits.</p></> : <p className="muted">Loading…</p>}
    </Panel>
    <Panel title="Carbon receipts" subtitle="Per job: measured or calibrated energy, emissions, the run-immediately counterfactual and the scheduler's decision. Open one for its chain.">
      {data && (data.jobs.length === 0 ? <Empty title="No jobs yet">Submit a batch or training job with a finish-by time to see a receipt.</Empty> :
        <TableScroll label="Carbon receipts"><table><thead><tr><th>Job</th><th>Kind</th><th>Energy</th><th>CO₂</th><th>If run immediately</th><th>Saved</th><th>Waited</th><th>Decision</th></tr></thead><tbody>
          {data.jobs.map(j => <tr key={j.workload_id} className="cursor-pointer" onClick={() => setOpen(open === j.workload_id ? null : j.workload_id)}>
            <td>{j.name}<br /><small className="muted">{j.template} · {j.status}</small></td><td>{j.kind}</td>
            <td className="tabular-nums">{num(j.energy_kwh, 4)} kWh <ProvChip p={j.energy_provenance} /></td><td className="tabular-nums">{g(j.g_co2)}</td>
            <td className="tabular-nums">{g(j.if_run_immediately_g)}</td><td className="tabular-nums">{g(j.saved_g)}</td><td>{hrs(j.waited_s)}</td>
            <td className="text-[12px]">{j.decision ? (j.decision.defer ? <Badge tone="green">waited for {num(j.decision.chosen_intensity, 0)} g</Badge> : 'ran now') : '—'}</td></tr>)}
        </tbody></table></TableScroll>)}
      {receipt && open && <div className="mt-3 rounded-xl border border-border p-3"><strong className="text-[13px]">Receipt: {receipt.name}</strong>
        <div className="mt-2"><Chain steps={receipt.chain} /></div>
        <p className="mt-2 text-[13px]">{receipt.interval_count} metered intervals; intensity from {receipt.intensity_sources.join(', ') || '—'}. If run immediately: {g(receipt.if_run_immediately_g)}; saved {g(receipt.saved_g)}.</p>
        {receipt.decision && <div className="mt-2"><DecisionCard d={receipt.decision} /></div>}</div>}
    </Panel>
    <Panel title="Carbon-aware vs carbon-agnostic, evaluated" subtitle="Digital twin on the real openb trace and recorded NESO grid, 20 seeds, paired, 95 % bootstrap confidence intervals.">
      {evalSummary ? <ul className="stack text-[13px]">
        <li>CO₂ attributable to jobs saved: <strong>{num(evalSummary.job_co2_saved_pct.mean, 2)} %</strong> (95 % CI {num(evalSummary.job_co2_saved_pct.ci95[0], 2)} to {num(evalSummary.job_co2_saved_pct.ci95[1], 2)} %).</li>
        <li>p95 start delay of deferrable jobs: {num(evalSummary.p95_delay_h.agnostic.mean, 2)} h carbon-agnostic → {num(evalSummary.p95_delay_h.aware.mean, 2)} h carbon-aware.</li>
        <li>Deadline misses: {num(evalSummary.deadline_miss_pct.agnostic.mean, 2)} % → {num(evalSummary.deadline_miss_pct.aware.mean, 2)} % of judged jobs.</li>
        <li className="text-muted">Full table: reports/carbon/carbon-eval.md. <ProvChip p="simulated" note="Simulated on real traces with calibrated power." /></li>
      </ul> : <p className="muted">Run scripts/carbon_eval.py to produce the evaluation.</p>}
    </Panel>
    <Panel title="Method and references" subtitle="Where the method comes from.">
      <ul className="stack text-[12.5px]">{(data?.references ?? []).map(r => <li key={r}>{r}</li>)}</ul>
    </Panel>
  </Page>;
}
