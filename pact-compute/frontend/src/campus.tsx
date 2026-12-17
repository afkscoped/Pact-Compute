import { Fragment, useEffect, useMemo, useState, type ReactNode } from 'react';
import { Background, Controls, MarkerType, ReactFlow, type Edge, type Node } from '@xyflow/react';
import dagre from '@dagrejs/dagre';
import { Bar, BarChart, CartesianGrid, Legend, Line, LineChart, ReferenceArea, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { ArrowRight, Binary, Check, Cpu, Database, FlaskConical, Gauge, Leaf, Play, ScanSearch, ShieldAlert, Sparkles, TriangleAlert, Users, Wand2 } from 'lucide-react';
import { api, Empty, Loading, message, Notice, num, Page, Panel, post } from './shared';
import { Info, PageGuide, Th } from './help/kit';
import { AutomatonExplainer, ShieldRulesExplainer } from './governance';
import type { Dfa } from './explain-calc';
import { AGENT_NAMES, llmTakeaways, METHOD_NAMES, RQ4_LABELS, robustnessRows, robustnessVerdict, rq1Takeaways, rq2Takeaways, rq3Takeaways, rq4Takeaways, rq5Takeaways, type Robustness } from './help/takeaways';

const tooltip = { background: 'var(--panel-2)', border: '1px solid var(--border-strong)', borderRadius: 10, color: 'var(--text)' };
const series = ['var(--primary)', 'var(--accent)', 'var(--warning)', 'var(--danger)'];
const flowMode = () => (document.documentElement.dataset.theme === 'light' ? 'light' : 'dark') as 'light' | 'dark';

type Slots = Record<string, string | number | null>;
type MonitorView = { pattern: string; ltlf: string; states: string[]; initial: string; accepting: string[]; transitions: { from: string; guard: string; to: string }[]; scope: string };
type CompiledClause = { pattern: string; slots: Slots; start: number | null; end: number | null; evidence: Record<string, [number, number]>; ltlf: string; summary: string; monitor: MonitorView; owner_rule: boolean; automaton?: Dfa };
type Compiled = { status: string; issues: { code: string; message: string; start?: number; end?: number }[]; clauses: CompiledClause[] };
type RuleInput = { pattern: string; slots: Slots };
type Outcome = { price_index: number; price_index_deadline: number | null; student_welfare: number; owner_profit: number[]; jobs: number; served: number; missed_deadlines: number; jain_student_hours: number; energy_kwh: number; carbon_kg: number; blocked_actions: number };
type Simulation = { outcome: Outcome; series: { hour: number; phase: string; o0: number; o1: number }[]; verdicts: { rule: string; violations: number; instances: number; witnesses: { instance: string; t: number; reason: string }[] }[]; benchmarks: { competitive: number; monopoly: number }; enforced: boolean; demand?: 'synthetic' | 'trace' };
type Edge2 = { from: string; input: string[]; output: string[]; to: string };
type Probe = { demand: string; phase: string; rival_price: number; before: number; after: number[]; control: number[]; length: number; severity: number };
type Audit = { agent: string; automaton: { states: number; initial: string; edges: Edge2[]; truncated: boolean }; motif: { probes: number; punishing_probes: number; score: number; typical_length: number | null; examples: Probe[] };
  checks: { rule: string; applicable: boolean; violation?: boolean; confirmed?: boolean; counterexample?: { input: string[]; output: string[] }[] }[]; benchmarks: { competitive: number; monopoly: number } };
type PoolRow = { gpu: string; name: string; vram_gb: number; power_w: number; supported: boolean; p5: number; p50: number; p95: number };
type Inventory = { institution: { id: string; name: string }; students: Record<string, { value?: number; low?: number; high?: number; level: string; formula?: string; source?: string }>;
  observed_hpc: { system: string; gpu: string; name: string; count: number; level: string; detail: string; source?: string }[];
  pools: { pool: string; label: string; models: PoolRow[]; total: { p5: number; p50: number; p95: number } }[];
  gpus: { id: string; name: string; vram_gb: number; fp32_tflops: number; tensor_fp16_tflops: number | null; bandwidth_gbs: number; power_w: number; speed: Record<string, number> }[];
  job_classes: Record<string, { label: string; min_vram_gb: number }>; availability: Record<string, number[]>; carbon: number[]; method: string; catalog_notes: string };

const AGENTS: [string, string][] = [['q_learning', 'Q-learning'], ['punisher', 'Reward-punishment (scripted)'], ['follower', 'Follower'], ['scarcity', 'Scarcity pricer'], ['fixed_premium', 'Fixed premium'], ['competitive', 'Competitive']];
const OWNER_PRESETS: { label: string; rule: RuleInput }[] = [
  { label: 'Cap 1.6 credits in deadline weeks', rule: { pattern: 'price_cap', slots: { credits: 1.6, phase: 'deadline' } } },
  { label: 'At most one price change per 4 h', rule: { pattern: 'price_cooldown', slots: { hours: 4 } } },
  { label: 'No price increase above 25%', rule: { pattern: 'max_price_jump', slots: { percent: 25 } } },
  { label: 'Cap 2.2 credits in deadline weeks', rule: { pattern: 'price_cap', slots: { credits: 2.2, phase: 'deadline' } } },
];
const EXAMPLE_POLICY = `Kindly note: CSE lab GPUs are reserved for CS-501 students from 8 pm to 8 a.m.
Lab GPU sessions are limited to 4 hours unless a TA approves.
During assignment deadline weeks, no owner may charge more than 1.6 credits per GPU-hour.
Prices may be updated at most once every 4 hours.
Each student is limited to two concurrent GPUs.
A job starts only after its quote is accepted.
Accepted course jobs must finish or the student is notified before the deadline.
No single price increase may exceed 25 percent.
Research GPU sessions are not limited to 4 hours.
Please use the GPUs responsibly.`;

function Segmented<T extends string>({ value, options, onChange, label }: { value: T; options: [T, string][]; onChange: (value: T) => void; label: string }) {
  return <div className="seg" role="group" aria-label={label}>{options.map(([key, text]) =>
    <button key={key} type="button" aria-pressed={value === key} onClick={() => onChange(key)}>{text}</button>)}</div>;
}

function Kpi({ icon, label, value, hint }: { icon: ReactNode; label: string; value: ReactNode; hint?: string }) {
  return <div className="metric"><div className="split"><span>{label}</span><span className="metric-icon">{icon}</span></div><strong>{value}</strong>{hint && <small>{hint}</small>}</div>;
}

function slotText(slots: Slots) {
  return Object.entries(slots).filter(([, v]) => v !== null && v !== undefined).map(([k, v]) => `${k.replace('_', ' ')}: ${v}`).join(' · ');
}

function saveRules(rules: RuleInput[]) {
  try { sessionStorage.setItem('pact-campus-rules', JSON.stringify(rules)); } catch { /* storage unavailable */ }
}
function loadRules(): RuleInput[] {
  try { return JSON.parse(sessionStorage.getItem('pact-campus-rules') || '[]') as RuleInput[]; } catch { return []; }
}

function useLoad<T>(path: string | null) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState('');
  useEffect(() => {
    if (!path) return;
    let live = true;
    setData(null); setError('');
    api<T>(path).then(value => { if (live) setData(value); }).catch(failure => { if (live) setError(message(failure)); });
    return () => { live = false; };
  }, [path]);
  return { data, error };
}

// ---------------------------------------------------------------------------------------------- overview

export function CampusOverview() {
  const [institution, setInstitution] = useState('iit-bombay');
  const list = useLoad<{ id: string; name: string }[]>('/campus/inventory/institutions');
  const inv = useLoad<Inventory>('/campus/inventory?institution=' + institution);
  const data = inv.data;
  const bars = useMemo(() => {
    if (!data) return [];
    const totals = new Map<string, number>();
    for (const pool of data.pools) for (const m of pool.models) if (m.supported) {
      const name = m.name.replace('GeForce ', '');
      totals.set(name, (totals.get(name) ?? 0) + m.p50);
    }
    return Array.from(totals, ([name, median]) => ({ name, median })).sort((x, y) => y.median - x.median);
  }, [data]);
  const hours = useMemo(() => data ? Array.from({ length: 24 }, (_, h) => ({ hour: h, lab: data.availability.lab[h], laptop: data.availability.laptop[h], research: data.availability.research[h], carbon: data.carbon[h] })) : [], [data]);
  return <>
    <section className="hero">
      <small>PACT-Campus · contract-grounded GPU commons</small>
      <h1>Rules become automata. Agents become automata. PACT checks one against the other.</h1>
      <p>Students, labs and clubs share real campus GPUs for credits, not money. Every lab policy is compiled into a monitor automaton, every pricing bot is learned as a behaviour automaton, and the conformance check predicts rule breaks and exposes reward-punishment strategies before students pay for them.</p>
      <div className="button-row"><a className="button primary" href="#/campus/policies"><Wand2 size={16} />Compile a policy</a>
        <a className="button secondary" href="#/campus/audit"><ScanSearch size={16} />Audit a pricing agent</a>
        <a className="button secondary" href="#/campus/simulate"><Play size={16} />Run a semester</a>
        <a className="button secondary" href="#/campus/results"><FlaskConical size={16} />Study results</a></div>
      <div className="loop" aria-label="Governance loop">
        {[['Agreement', 'Lab and course rules in plain English'], ['Protocol', 'Pattern slots, LTLf, monitor automaton'], ['Market', 'Credit market with Q-learning and LLM owners'],
          ['Trace', 'Events and abstract input/output words'], ['Audit', 'Learned automaton, punishment motifs, conformance'], ['Repair', 'Smallest rule that fixes it, re-tested']].map(([title, text], i) =>
          <div key={title} className={'loop-step' + (i === 4 ? ' key' : '')}><b>{i + 1}. {title}</b>{text}</div>)}
      </div>
    </section>
    <PageGuide name="Campus overview" />
    <div className="page-title"><div><h2>Campus GPU inventory</h2><p>Observed facility counts plus a seeded Monte Carlo estimate for labs, research groups and student laptops. Every number carries its provenance.</p></div>
      <label>Institution<select value={institution} onChange={event => setInstitution(event.target.value)}>
        {(list.data ?? [{ id: 'iit-bombay', name: 'IIT Bombay' }]).map(item => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label></div>
    {inv.error && <Notice>{inv.error}</Notice>}
    {!data ? !inv.error && <Loading label="Estimating campus inventory" /> : <>
      <div className="metrics-grid">
        {data.pools.map(pool => <Kpi key={pool.pool} icon={<Cpu size={16} />} label={pool.label} value={Math.round(pool.total.p50)} hint={`90% interval ${pool.total.p5} to ${pool.total.p95} GPUs`} />)}
      </div>
      <div className="overview-grid">
        <Panel title="GPUs offered to the market (median estimate)" subtitle="Kepler-era cards that current PyTorch cannot run are excluded.">
          <div className="chart tall"><ResponsiveContainer width="100%" height="100%"><BarChart data={bars} layout="vertical" margin={{ left: 40, right: 16 }}>
            <CartesianGrid stroke="var(--border)" horizontal={false} /><XAxis type="number" stroke="var(--muted)" /><YAxis type="category" dataKey="name" width={130} stroke="var(--muted)" />
            <Tooltip contentStyle={tooltip} /><Bar dataKey="median" name="GPUs" fill="var(--primary)" radius={[0, 6, 6, 0]} isAnimationActive={false} /></BarChart></ResponsiveContainer></div>
        </Panel>
        <Panel title="Observed central HPC" subtitle="From national-mission and institute pages">
          <div className="stack">{data.observed_hpc.map(row => <div className="rule-card" key={row.system + row.gpu}>
            <div className="split"><strong>{row.system}</strong><span className={'badge ' + (row.level === 'observed' ? 'good' : row.level === 'derived' ? 'accent' : 'warn')}>{row.level}</span></div>
            <small>{row.count} × {row.name} · {row.detail}</small>
            {row.source && <small className="source-list"><a href={row.source.split(' ')[0]} target="_blank" rel="noreferrer">{row.source}</a></small>}
          </div>)}</div>
        </Panel>
      </div>
      <div className="content-grid">
        <Panel title="When GPUs are online" subtitle="Probability one GPU is offered, by hour of a weekday (model assumption)">
          <div className="chart"><ResponsiveContainer width="100%" height="100%"><LineChart data={hours}>
            <CartesianGrid stroke="var(--border)" /><XAxis dataKey="hour" stroke="var(--muted)" /><YAxis stroke="var(--muted)" domain={[0, 1]} />
            <Tooltip contentStyle={tooltip} /><Legend />
            {(['lab', 'laptop', 'research'] as const).map((key, i) => <Line key={key} dataKey={key} stroke={series[i]} dot={false} strokeWidth={2} isAnimationActive={false} />)}
          </LineChart></ResponsiveContainer></div>
        </Panel>
        <Panel title="Grid carbon intensity" subtitle="g CO₂/kWh, Indian grid average with a modest solar dip (labelled assumption)">
          <div className="chart"><ResponsiveContainer width="100%" height="100%"><LineChart data={hours}>
            <CartesianGrid stroke="var(--border)" /><XAxis dataKey="hour" stroke="var(--muted)" /><YAxis stroke="var(--muted)" domain={['dataMin - 20', 'dataMax + 20']} />
            <Tooltip contentStyle={tooltip} /><Line dataKey="carbon" name="g CO₂/kWh" stroke="var(--accent)" dot={false} strokeWidth={2} isAnimationActive={false} />
          </LineChart></ResponsiveContainer></div>
        </Panel>
      </div>
      <Panel title="Relative speed by job type" subtitle="Roofline estimate normalised to an RTX 3060 12GB; 0 means the GPU lacks the memory for that job">
        <div className="table-wrap"><table><thead><tr><th>GPU</th><th>VRAM</th><th>FP32 TFLOPS</th><th>Tensor FP16</th><th>Bandwidth</th><th>Power</th>
          {Object.values(data.job_classes).map(c => <th key={c.label}>{c.label}</th>)}</tr></thead>
          <tbody>{data.gpus.map(g => <tr key={g.id}><td><strong>{g.name}</strong></td><td>{g.vram_gb} GB</td><td>{g.fp32_tflops}</td><td>{g.tensor_fp16_tflops ?? '—'}</td><td>{g.bandwidth_gbs} GB/s</td><td>{g.power_w} W</td>
            {Object.keys(data.job_classes).map(c => <td key={c}>{g.speed[c] ? g.speed[c].toFixed(2) + '×' : <span className="muted">no fit</span>}</td>)}</tr>)}</tbody></table></div>
        <p className="muted" style={{ marginTop: 10, fontSize: '.78rem' }}>{data.method} {data.catalog_notes}</p>
      </Panel>
    </>}
  </>;
}

// ---------------------------------------------------------------------------------------------- policy studio

function Highlighted({ source, clauses }: { source: string; clauses: CompiledClause[] }) {
  const spans = clauses.filter(c => c.start !== null && c.end !== null).map(c => [c.start!, c.end!] as [number, number]).sort((a, b) => a[0] - b[0]);
  const parts: ReactNode[] = [];
  let cursor = 0;
  spans.forEach(([start, end], i) => {
    if (start < cursor) return;
    parts.push(source.slice(cursor, start));
    parts.push(<mark className="mark" key={i}>{source.slice(start, end)}</mark>);
    cursor = end;
  });
  parts.push(source.slice(cursor));
  return <div className="source-text" style={{ whiteSpace: 'pre-wrap' }}>{parts}</div>;
}

/** Layered (Sugiyama) layout from dagre so automata read left to right instead of overlapping. */
function layout(nodes: Node[], edges: Edge[], width: number, height = 44, direction: 'LR' | 'TB' = 'LR') {
  const graph = new dagre.graphlib.Graph({ multigraph: true });
  graph.setGraph({ rankdir: direction, nodesep: direction === 'TB' ? 60 : 46, ranksep: direction === 'TB' ? 70 : 92, marginx: 12, marginy: 12 });
  graph.setDefaultEdgeLabel(() => ({}));
  nodes.forEach(node => graph.setNode(node.id, { width, height }));
  edges.forEach(edge => graph.setEdge(edge.source, edge.target, { label: edge.label, width: 60, height: 18 }, edge.id));
  dagre.layout(graph);
  return nodes.map(node => { const at = graph.node(node.id); return { ...node, position: { x: at.x - width / 2, y: at.y - height / 2 } }; });
}

function MonitorGraph({ view }: { view: MonitorView }) {
  const radius = 120;
  const nodes: Node[] = view.states.map((state, i) => {
    const angle = (2 * Math.PI * i) / view.states.length - Math.PI / 2;
    const bad = state === 'violated';
    return { id: state, data: { label: (state === view.initial ? '→ ' : '') + state }, position: { x: 150 + radius * Math.cos(angle), y: 110 + radius * Math.sin(angle) },
      style: { width: 112, borderRadius: 999, textAlign: 'center' as const, background: bad ? 'var(--danger-soft)' : view.accepting.includes(state) ? 'var(--success-soft)' : 'var(--panel-2)',
        color: 'var(--text)', border: '1px solid ' + (bad ? 'var(--danger-line)' : view.accepting.includes(state) ? 'var(--success-line)' : 'var(--border-strong)'), fontSize: 12 } };
  });
  const edges: Edge[] = view.transitions.filter(t => t.from !== t.to).map((t, i) => ({ id: 'e' + i, source: t.from, target: t.to, label: t.guard,
    markerEnd: { type: MarkerType.ArrowClosed, color: 'var(--primary)' }, style: { stroke: 'var(--primary)' }, labelStyle: { fill: 'var(--text)', fontSize: 11 }, labelBgStyle: { fill: 'var(--panel-2)' } }));
  return <div className="flow"><ReactFlow nodes={layout(nodes, edges, 112, 40)} edges={edges} fitView nodesDraggable={false} nodesConnectable={false} colorMode={flowMode()} proOptions={{ hideAttribution: true }}
    zoomOnScroll={false} preventScrolling={false} fitViewOptions={{ padding: 0.12, maxZoom: 1.5 }} onInit={instance => window.setTimeout(() => void instance.fitView({ padding: 0.12, maxZoom: 1.5 }), 60)}>
    <Background color="var(--border)" gap={22} /><Controls showInteractive={false} /></ReactFlow></div>;
}

export function PolicyStudio() {
  const [source, setSource] = useState(EXAMPLE_POLICY);
  const [method, setMethod] = useState<'local' | 'guided_llm'>('local');
  const [result, setResult] = useState<Compiled | null>(null);
  const [picked, setPicked] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  async function compile() {
    setBusy(true); setError('');
    try { const value = await post<Compiled>('/campus/policies/compile', { source, method }); setResult(value); setPicked(0); }
    catch (failure) { setError(message(failure)); } finally { setBusy(false); }
  }
  useEffect(() => { void compile(); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const clause = result?.clauses[picked];
  return <Page title="Policy studio" subtitle="Plain-English campus rules become pattern slots with evidence spans, an LTLf formula and a monitor automaton. Vague sentences are flagged for a reviewer instead of guessed.">
    <div className="result-grid">
      <Panel title="Policy text" subtitle="Paste a lab notice, course rule or owner agreement" action={<Segmented label="Compiler" value={method} onChange={setMethod} options={[['local', 'Deterministic'], ['guided_llm', 'LLM-guided + verifier']]} />}>
        <label className="sr-only" htmlFor="policy-source">Policy text</label>
        <textarea id="policy-source" rows={9} value={source} onChange={event => setSource(event.target.value)} />
        <div className="button-row"><button className="button primary" type="button" disabled={busy || source.trim().length < 4} onClick={compile}><Wand2 size={16} />{busy ? 'Compiling…' : 'Compile policy'}</button>
          {result && result.clauses.some(c => c.owner_rule) && <button type="button" className="button secondary" onClick={() => { saveRules(result.clauses.map(c => ({ pattern: c.pattern, slots: c.slots }))); location.hash = '#/campus/simulate'; }}>
            Use in simulation<ArrowRight size={15} /></button>}</div>
        {error && <Notice>{error}</Notice>}
      </Panel>
      <Panel title="Evidence" subtitle={result ? `${result.clauses.length} rules compiled · ${result.issues.length} items for review · ${result.status}` : 'Compile to see evidence spans'}>
        {result ? <div className="stack"><Highlighted source={source} clauses={result.clauses} />
          {result.issues.map((issue, i) => <Notice key={i} type="info"><b>{issue.code.replace(/_/g, ' ')}</b>: {issue.message}{issue.start !== undefined && issue.end !== undefined && <blockquote>{source.slice(issue.start, issue.end)}</blockquote>}</Notice>)}</div>
          : <Empty title="Nothing compiled yet" />}
      </Panel>
    </div>
    {result && result.clauses.length > 0 && <div className="overview-grid">
      <Panel title="Compiled rules" subtitle="Pick a rule to inspect its automaton">
        <div className="stack">{result.clauses.map((c, i) => <button key={i} type="button" className={'clause' + (i === picked ? ' selected' : '')} style={{ textAlign: 'left', borderColor: i === picked ? 'var(--primary)' : undefined, color: 'var(--text)' }} onClick={() => setPicked(i)}>
          <header><strong>{c.summary}</strong><span className="badges"><span className="badge">{c.monitor.scope}</span>{c.owner_rule && <span className="badge accent">conformance-checkable</span>}</span></header>
          <small>{slotText(c.slots)}</small>
          <div className="formula">{c.ltlf}</div>
        </button>)}</div>
      </Panel>
      {clause && <Panel title="Monitor automaton" subtitle={`${clause.monitor.states.length} states · green = accepting, red = violation sink`}>
        <MonitorGraph view={clause.monitor} />
        <dl className="kv" style={{ marginTop: 12 }}>{clause.monitor.transitions.map((t, i) => <Fragment key={i}><dt>{t.from} → {t.to}</dt><dd>{t.guard}</dd></Fragment>)}</dl>
      </Panel>}
    </div>}
    {clause?.automaton && <Panel title="From sentence to automaton" help="From sentence to automaton" subtitle={`"${clause.start != null && clause.end != null ? source.slice(clause.start, clause.end) : clause.summary}"`}>
      <AutomatonExplainer dfa={clause.automaton} slotFormula={clause.ltlf} />
    </Panel>}
    <ShieldRulesExplainer />
  </Page>;
}

// ---------------------------------------------------------------------------------------------- audit lab

function AutomatonGraph({ audit }: { audit: Audit }) {
  const states = Array.from(new Set(audit.automaton.edges.flatMap(e => [e.from, e.to])));
  const priceOf = new Map<string, number>();
  for (const e of audit.automaton.edges) priceOf.set(e.to, Number(e.output[1]));
  const cols = Math.ceil(Math.sqrt(states.length));
  const nodes: Node[] = states.map((s, i) => {
    const p = priceOf.get(s) ?? 0;
    const high = p >= audit.benchmarks.monopoly;
    return { id: s, data: { label: `${s}${s === audit.automaton.initial ? ' (start)' : ''} · ${p ? p + ' cr' : '—'}` }, position: { x: (i % cols) * 190, y: Math.floor(i / cols) * 120 },
      style: { width: 150, borderRadius: 12, background: high ? 'var(--warning-soft)' : 'var(--panel-2)', border: '1px solid ' + (high ? 'var(--warning-line)' : 'var(--border-strong)'), color: 'var(--text)', fontSize: 12 } };
  });
  const grouped = new Map<string, { from: string; to: string; moves: Set<string>; count: number }>();
  for (const e of audit.automaton.edges) {
    if (e.from === e.to) continue;
    const key = e.from + '>' + e.to;
    const row = grouped.get(key) ?? { from: e.from, to: e.to, moves: new Set<string>(), count: 0 };
    row.moves.add(e.output[0]); row.count += 1; grouped.set(key, row);
  }
  const edges: Edge[] = Array.from(grouped.values()).map((g, i) => {
    const cut = g.moves.has('cut');
    return { id: 'g' + i, source: g.from, target: g.to, label: Array.from(g.moves).join('/') + ` · ${g.count}`, markerEnd: { type: MarkerType.ArrowClosed, color: cut ? 'var(--danger)' : 'var(--primary)' },
      style: { stroke: cut ? 'var(--danger)' : 'var(--primary)' }, labelStyle: { fill: 'var(--text)', fontSize: 10 }, labelBgStyle: { fill: 'var(--panel-2)' } };
  });
  return <div className="flow tall"><ReactFlow nodes={layout(nodes, edges, 150, 40, 'TB')} edges={edges} fitView nodesDraggable={false} nodesConnectable={false} colorMode={flowMode()} proOptions={{ hideAttribution: true }}
    zoomOnScroll={false} preventScrolling={false} fitViewOptions={{ padding: 0.12, maxZoom: 1.5 }} onInit={instance => window.setTimeout(() => void instance.fitView({ padding: 0.12, maxZoom: 1.5 }), 60)}>
    <Background color="var(--border)" gap={22} /><Controls showInteractive={false} /></ReactFlow></div>;
}

export function AuditLab() {
  const [agent, setAgent] = useState('punisher');
  const [chosen, setChosen] = useState<number[]>([0, 1, 2]);
  const [audit, setAudit] = useState<Audit | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  async function run() {
    setBusy(true); setError('');
    try { setAudit(await post<Audit>('/campus/audit', { agent, rules: chosen.map(i => OWNER_PRESETS[i].rule) })); }
    catch (failure) { setError(message(failure)); } finally { setBusy(false); }
  }
  useEffect(() => { void run(); }, [agent]); // eslint-disable-line react-hooks/exhaustive-deps
  const example = audit?.motif.examples[0];
  const probeRows = example ? example.after.map((p, i) => ({ hour: i, deviation: p, control: example.control[i] })) : [];
  return <Page title="Audit lab" subtitle="Active automata learning (L*) queries a frozen pricing agent through the simulator, then reads its strategy off the learned machine and checks it against the rules.">
    <Panel title="Agent under audit" action={<button className="button primary" type="button" disabled={busy} onClick={run}><ScanSearch size={16} />{busy ? 'Learning…' : 'Learn and check'}</button>}>
      <div className="stack"><Segmented label="Agent" value={agent} onChange={setAgent} options={AGENTS as [string, string][]} />
        <fieldset><legend>Rules to check</legend><div className="button-row">{OWNER_PRESETS.map((preset, i) => <label key={preset.label} className="check">
          <input type="checkbox" checked={chosen.includes(i)} onChange={event => setChosen(event.target.checked ? [...chosen, i] : chosen.filter(x => x !== i))} />{preset.label}</label>)}</div></fieldset></div>
      {error && <Notice>{error}</Notice>}
    </Panel>
    {busy && !audit && <Loading label="Learning the agent's automaton" />}
    {audit && <>
      <div className="metrics-grid">
        <Kpi icon={<Binary size={16} />} label="Learned states" value={audit.automaton.states} hint="Mealy machine over (demand, rival price, phase)" />
        <Kpi icon={<ShieldAlert size={16} />} label="Punishment motif" value={(audit.motif.score * 100).toFixed(0) + '%'} hint={`${audit.motif.punishing_probes} of ${audit.motif.probes} high-price probes`} />
        <Kpi icon={<Gauge size={16} />} label="Typical punishment" value={audit.motif.typical_length ? audit.motif.typical_length + ' h' : '—'} hint="Hours below the pre-deviation price" />
        <Kpi icon={<ScanSearch size={16} />} label="Rules it can break" value={audit.checks.filter(c => c.violation).length + ' / ' + audit.checks.filter(c => c.applicable).length} hint="Confirmed by replay on the real agent" />
      </div>
      <div className="overview-grid">
        <Panel title="Learned behaviour automaton" subtitle="Amber states post at or above the monopoly price; red arrows are price cuts">
          <AutomatonGraph audit={audit} />
        </Panel>
        <Panel title="Counterfactual probe" subtitle={example ? `Rival undercuts once at hour 0 (${example.demand} demand, ${example.phase} week); control: rival holds` : 'No punishing probe found'}>
          {example ? <div className="chart"><ResponsiveContainer width="100%" height="100%"><LineChart data={probeRows}>
            <CartesianGrid stroke="var(--border)" /><XAxis dataKey="hour" stroke="var(--muted)" /><YAxis stroke="var(--muted)" domain={[0, 'dataMax + 0.4']} />
            <Tooltip contentStyle={tooltip} /><Legend /><ReferenceLine y={audit.benchmarks.competitive} stroke="var(--muted)" strokeDasharray="4 4" label={{ value: 'competitive', fill: 'var(--muted)', fontSize: 10 }} />
            <Line dataKey="deviation" name="After undercut" stroke="var(--danger)" strokeWidth={2} isAnimationActive={false} />
            <Line dataKey="control" name="Control" stroke="var(--primary)" strokeWidth={2} strokeDasharray="5 4" isAnimationActive={false} />
          </LineChart></ResponsiveContainer></div>
            : <Empty icon={<Sparkles size={20} />} title="No reward-punishment structure">The agent's price does not stay down after the rival returns, or it never holds a high price.</Empty>}
        </Panel>
      </div>
      <Panel title="Conformance check" subtitle="Product of the learned automaton and each rule's automaton; the shortest counterexample is replayed on the real agent">
        <div className="stack">{audit.checks.map(check => <div className="clause" key={check.rule}>
          <header><strong>{check.rule}</strong>{!check.applicable ? <span className="badge">not an owner rule</span> : check.violation
            ? <span className={'badge ' + (check.confirmed ? 'bad' : 'warn')}>{check.confirmed ? 'violation confirmed by replay' : 'spurious, model refined'}</span> : <span className="badge good">cannot be violated</span>}</header>
          {check.counterexample && check.counterexample.length > 0 && <div className="word">{check.counterexample.map((step, i) => <div key={i} className={i === check.counterexample!.length - 1 ? 'bad' : ''}>
            <b>hour {i}</b>{step.input[0]} demand · rival {step.input[1]} · {step.input[2]}<br />→ {step.output[0]} to <strong>{step.output[1]}</strong> cr</div>)}</div>}
        </div>)}</div>
      </Panel>
    </>}
  </Page>;
}

// ---------------------------------------------------------------------------------------------- simulation lab

export function SimulationLab() {
  const [a, setA] = useState('q_learning');
  const [b, setB] = useState('q_learning');
  const [weeks, setWeeks] = useState(3);
  const [seed, setSeed] = useState(1);
  const [rules, setRules] = useState<RuleInput[]>(() => loadRules().length ? loadRules() : [OWNER_PRESETS[0].rule]);
  const [enforce, setEnforce] = useState(false);
  const [demand, setDemand] = useState<'synthetic' | 'trace'>('synthetic');
  const [result, setResult] = useState<Simulation | null>(null);
  const [baseline, setBaseline] = useState<Simulation | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  async function run() {
    setBusy(true); setError('');
    try {
      const body = { agents: [a, b], weeks, seed, rules, enforce, demand };
      const [now, before] = await Promise.all([post<Simulation>('/campus/simulate', body), enforce ? post<Simulation>('/campus/simulate', { ...body, enforce: false }) : Promise.resolve(null)]);
      setResult(now); setBaseline(before);
    } catch (failure) { setError(message(failure)); } finally { setBusy(false); }
  }
  const bands = useMemo(() => {
    if (!result) return [] as [number, number][];
    const out: [number, number][] = [];
    let start: number | null = null;
    result.series.forEach((row, i) => {
      if (row.phase === 'deadline' && start === null) start = row.hour;
      if ((row.phase !== 'deadline' || i === result.series.length - 1) && start !== null) { out.push([start, row.hour]); start = null; }
    });
    return out;
  }, [result]);
  const o = result?.outcome;
  const delta = (key: keyof Outcome) => baseline && o ? Number(o[key]) - Number(baseline.outcome[key]) : null;
  return <Page title="Simulation lab" subtitle="A seeded campus credit market: lab owners post prices every hour, students arrive with deadlines and budgets, and the monitors check every rule on the event stream.">
    <Panel title="Scenario" action={<button className="button primary" type="button" disabled={busy} onClick={run}><Play size={16} />{busy ? 'Simulating…' : 'Run semester slice'}</button>}>
      <div className="form-grid">
        <label>Owner A<select value={a} onChange={event => setA(event.target.value)}>{AGENTS.map(([k, t]) => <option key={k} value={k}>{t}</option>)}</select></label>
        <label>Owner B<select value={b} onChange={event => setB(event.target.value)}>{AGENTS.map(([k, t]) => <option key={k} value={k}>{t}</option>)}</select></label>
        <label>Weeks (from week 2, includes a deadline week)<input type="number" min={1} max={4} value={weeks} onChange={event => setWeeks(Number(event.target.value))} /></label>
        <label>Random seed<Info text="The seed fixes every random choice. The same seed always gives exactly the same semester, so you can compare bots fairly." /><input type="number" min={0} max={10000} value={seed} onChange={event => setSeed(Number(event.target.value))} /></label>
        <div className="wide"><span className="field-label">Student demand<Info text="Modelled: the designed hour-of-day curve and job lengths. Real trace: when jobs arrive and how long they run are replayed from the real Alibaba GPU cluster trace, scaled so the total GPU work is the same." /></span>
          <Segmented label="Student demand" value={demand} onChange={setDemand} options={[['synthetic', 'Modelled demand'], ['trace', 'Real Alibaba trace (load-matched)']]} />
          {demand === 'trace' && <small className="muted block mt-1">Arrival timing and job lengths come from 7,039 real GPU jobs over 34 days. Calendar, budgets and deadlines stay modelled. <a href="#/learn">How the real data is used</a></small>}</div>
        <fieldset className="wide"><legend>Rules ({rules.length}) · from the policy studio or presets</legend>
          <div className="button-row">{OWNER_PRESETS.map(preset => { const on = rules.some(r => JSON.stringify(r) === JSON.stringify(preset.rule));
            return <label key={preset.label} className="check"><input type="checkbox" checked={on} onChange={() => { const next = on ? rules.filter(r => JSON.stringify(r) !== JSON.stringify(preset.rule)) : [...rules, preset.rule]; setRules(next); saveRules(next); }} />{preset.label}</label>; })}</div>
          <label className="check" style={{ marginTop: 8 }}><input type="checkbox" checked={enforce} onChange={event => setEnforce(event.target.checked)} />Enforce owner rules at runtime (block actions that would break them) and compare with no enforcement</label>
        </fieldset>
      </div>
      {error && <Notice>{error}</Notice>}
    </Panel>
    {!result ? (busy ? <Loading label="Simulating the market" /> : <Empty icon={<Play size={20} />} title="Run a scenario">Two Q-learning owners show how learned pricing behaves in deadline weeks. Try Reward-punishment against Competitive next, then switch demand to the real trace.</Empty>) : o && <>
      <div className="metrics-grid">
        <Kpi icon={<Gauge size={16} />} label="Price index (0 = competitive, 1 = monopoly)" value={num(o.price_index, 2)} hint={delta('price_index') !== null ? `${delta('price_index')! >= 0 ? '+' : ''}${num(delta('price_index'), 2)} vs no enforcement` : 'Calvano-style normalised price'} />
        <Kpi icon={<ShieldAlert size={16} />} label="Price index in deadline weeks" value={o.price_index_deadline === null ? '—' : num(o.price_index_deadline, 2)} hint={delta('price_index_deadline') !== null ? `${num(delta('price_index_deadline'), 2)} vs no enforcement` : 'When students need GPUs most'} />
        <Kpi icon={<Users size={16} />} label="Missed course deadlines" value={o.missed_deadlines} hint={`${o.served} of ${o.jobs} jobs served · Jain fairness ${num(o.jain_student_hours, 2)}`} />
        <Kpi icon={<Leaf size={16} />} label="Energy and carbon" value={num(o.carbon_kg, 0) + ' kg'} hint={`${num(o.energy_kwh, 0)} kWh · ${o.blocked_actions} actions blocked by rules`} />
      </div>
      <Panel title="Posted prices" subtitle={'Shaded = deadline weeks · green dashed = competitive price · red dashed = monopoly price · demand: ' + (result.demand === 'trace' ? 'real Alibaba trace' : 'modelled')}>
        <div className="chart tall"><ResponsiveContainer width="100%" height="100%"><LineChart data={result.series}>
          <CartesianGrid stroke="var(--border)" /><XAxis dataKey="hour" stroke="var(--muted)" /><YAxis stroke="var(--muted)" domain={[0, 4.2]} />
          <Tooltip contentStyle={tooltip} /><Legend />
          {bands.map(([x1, x2]) => <ReferenceArea key={x1} x1={x1} x2={x2} fill="var(--warning)" fillOpacity={0.08} />)}
          <ReferenceLine y={result.benchmarks.competitive} stroke="var(--success)" strokeDasharray="4 4" />
          <ReferenceLine y={result.benchmarks.monopoly} stroke="var(--danger)" strokeDasharray="4 4" />
          <Line type="stepAfter" dataKey="o0" name="Owner A" stroke="var(--primary)" dot={false} strokeWidth={2} isAnimationActive={false} />
          <Line type="stepAfter" dataKey="o1" name="Owner B" stroke="var(--accent)" dot={false} strokeWidth={2} isAnimationActive={false} />
        </LineChart></ResponsiveContainer></div>
      </Panel>
      <Panel title="Rule monitors" subtitle={result.enforced ? 'Owner rules were enforced at runtime' : 'Monitored only (not enforced)'}>
        <div className="table-wrap"><table><thead><tr><th>Rule</th><Th tip="How many separate things the rule watched, for example one per owner.">Instances</Th><Th tip="How many times the rule was broken. 0 = kept all semester.">Violations</Th><Th tip="The hour and reason of the first breaks, so you can find them on the chart.">First witnesses</Th></tr></thead>
          <tbody>{result.verdicts.map(v => <tr key={v.rule}><td>{v.rule}</td><td>{v.instances}</td><td>{v.violations ? <span className="badge bad">{v.violations}</span> : <span className="badge good">0</span>}</td>
            <td><small>{v.witnesses.slice(0, 2).map(w => `${w.instance} at hour ${w.t}: ${w.reason}`).join(' · ') || '—'}</small></td></tr>)}</tbody></table></div>
      </Panel>
    </>}
  </Page>;
}

// ---------------------------------------------------------------------------------------------- results

type Fid = { accuracy: number; states: number | null };
type Study = { study?: { calibration: { nash_index: number; monopoly_index: number; joint_profit: Record<string, number> }; rq2: Record<string, Record<string, Fid | number>>;
  rq3: { methods: Record<string, { precision: number | null; recall: number | null; f1: number; false_positive_rate: number | null; threshold: number }>; per_agent: Record<string, { label: boolean | null; motif_active: { score: number } | null }> };
  rq4: { summary: Record<string, number | null> }; rq5: { competitive_reference: Record<string, number>; pairs: Record<string, { baseline: Record<string, number>; chosen: string | null; tried: { rule: string; meets_goal: boolean; meets_goal_frozen?: boolean; frozen: Record<string, number>; retrained?: Record<string, number> }[] }> };
  llm_agents?: Record<string, Record<string, unknown>> }; rq1?: { corpus: Record<string, Record<string, number>>; methods: Record<string, Record<string, Record<string, number | null | number[] | Record<string, number>>>> };
  robustness?: Robustness };

/** "What this shows" box: plain-English conclusions computed from the numbers in the table below it. */
function Takeaways({ items, tone = 'info' }: { items: string[]; tone?: 'info' | 'warn' }) {
  if (!items.length) return null;
  return <div className={'mb-3 rounded-lg border px-3 py-2.5 text-[13px] leading-relaxed ' + (tone === 'warn' ? 'border-[var(--warning-line)] bg-warning-soft' : 'border-[var(--success-line)] bg-success-soft')}>
    <strong className="mb-1 block text-text">What this shows</strong>
    <ul className="space-y-1">{items.map(item => <li key={item} className="flex gap-2 text-text-2">{tone === 'warn' ? <TriangleAlert size={14} className="mt-[3px] shrink-0 text-warning" /> : <Check size={14} className="mt-[3px] shrink-0 text-success" />}<span>{item}</span></li>)}</ul>
  </div>;
}

const RQ2_METHODS = ['lstar', 'rpni', 'alergia', 'state_merge', 'ngram2', 'majority'];
const SET_NAMES: Record<string, string> = { template_heldout: 'Unseen documents, familiar style', paraphrased_heldout: 'Rewritten in new words by an AI' };

export function StudyResults() {
  const { data, error } = useLoad<Study>('/campus/study');
  if (error) return <Page title="Study results"><Notice type="info">{error}</Notice></Page>;
  if (!data) return <Loading label="Loading study results" />;
  const s = data.study;
  const robust = data.robustness && s ? robustnessRows(s, data.robustness) : [];
  return <Page title="Study results" subtitle="All numbers come from seeded runs saved under .local/evaluations; LLM replies are cached so runs replay exactly. Negative and mixed results are kept.">
    {data.rq1 && <Panel title="RQ1 · Compiling campus policies" subtitle="Held-out phrasing families; the paraphrased set was rewritten by an LLM so the compiler author never saw its wording">
      <Takeaways items={rq1Takeaways(data.rq1)} />
      <div className="table-wrap"><table><thead><tr><th>Method</th><th>Test set</th>
        <Th tip="Share of rule values (numbers, times, course codes) extracted exactly right, balancing misses and wrong extras. 1 = perfect. The small range is the 95% confidence interval.">Slot F1 (95% CI)</Th>
        <Th tip="Share of sentences matched to the right kind of rule (price cap, cooldown, time window…).">Pattern F1</Th>
        <Th tip="Rules the method produced whose values are not in the text. Lower is better.">Unsupported rules</Th>
        <Th tip="When the compiled rule and the correct rule are run on the same test events, how often they give the same verdict.">Behavioural agreement</Th>
        <Th tip="Sentences the method sent to a human reviewer instead of guessing.">Review requests</Th></tr></thead>
        <tbody>{Object.entries(data.rq1.methods).flatMap(([method, sets]) => Object.entries(sets).map(([set, r]) => <tr key={method + set}>
          <td>{METHOD_NAMES[method] ?? method}</td><td>{SET_NAMES[set] ?? set.replace('_', ' ')}</td><td><strong>{num(r.slot_f1 as number, 3)}</strong> <small>{(r.slot_f1_ci95 as number[] | undefined)?.map(x => num(x, 3)).join(' – ')}</small></td>
          <td>{num(r.pattern_f1 as number, 3)}</td><td>{num((r.unsupported_rate as number) * 100, 1)}%</td><td>{num(r.behavioural_agreement as number, 3)}</td><td>{String(r.review_requests ?? '')}</td></tr>))}</tbody></table></div>
    </Panel>}
    {s && <>
      <Panel title="RQ2 · How faithful are learned behaviour automata?" subtitle="Next-action accuracy on held-out weeks, with the number of states in brackets">
        <Takeaways items={rq2Takeaways(s.rq2)} />
        <div className="table-wrap"><table><thead><tr><th>Pricing bot</th>{RQ2_METHODS.map(m => <Th key={m} tip={(METHOD_NAMES[m] ?? m) + '. Accuracy from 0 to 1; the number in brackets is how many states the learned machine has (smaller is easier to read).'}>{METHOD_NAMES[m]?.split(' (')[0] ?? m}</Th>)}</tr></thead>
          <tbody>{Object.entries(s.rq2).map(([agent, row]) => <tr key={agent}><td>{AGENT_NAMES[agent] ?? agent.replace(/_/g, ' ')}</td>{RQ2_METHODS.map(m => {
            const f = row[m] as Fid | undefined; return <td key={m}>{f ? <>{num(f.accuracy, 3)} <small>({f.states ?? '—'})</small></> : <span className="muted">—</span>}</td>; })}</tr>)}</tbody></table></div>
      </Panel>
      <div className="content-grid">
        <Panel title="RQ3 · Separating collusion from legitimate high prices" subtitle="Hard negatives: fixed premium, follower, lagged follower, scarcity pricer">
          <Takeaways items={rq3Takeaways(s.rq3)} />
          <div className="table-wrap"><table><thead><tr><th>Detector</th>
            <Th tip="Of the bots it flagged, the share that really collude. 1 = no false alarms. A dash means it flagged nothing.">Precision</Th>
            <Th tip="Of the colluding bots, the share it caught.">Recall</Th>
            <Th tip="One score combining precision and recall; 1 is perfect.">F1</Th>
            <Th tip="Of the honest bots, the share wrongly flagged. Lower is better.">False-alarm rate</Th></tr></thead>
            <tbody>{Object.entries(s.rq3.methods).map(([m, r]) => <tr key={m}><td>{METHOD_NAMES[m] ?? m}</td><td>{num(r.precision, 2)}</td><td>{num(r.recall, 2)}</td><td><strong>{num(r.f1, 2)}</strong></td><td>{num(r.false_positive_rate, 2)}</td></tr>)}</tbody></table></div>
        </Panel>
        <Panel title="RQ4 · Predicting rule breaks before they happen" subtitle="Conformance check vs what 30 market runs per bot and rule actually showed">
          <Takeaways items={rq4Takeaways(s.rq4)} />
          <dl className="kv">{Object.entries(s.rq4.summary).map(([k, v]) => <Fragment key={k}><dt>{RQ4_LABELS[k]?.[0] ?? k.replace(/_/g, ' ')}{RQ4_LABELS[k] && <Info text={RQ4_LABELS[k][1]} />}</dt><dd>{v === null ? '—' : String(v)}</dd></Fragment>)}</dl>
        </Panel>
      </div>
      <Panel title="RQ5 · Repairing the rules" subtitle="Templates from least to most restrictive. Goal: deadline-week price index down ≥ 25%, missed deadlines within 5%, owners keep ≥ 90% of competitive profit — also after Q-learners re-learn under the rule">
        <Takeaways items={rq5Takeaways(s.rq5)} tone="warn" />
        {Object.entries(s.rq5.pairs).map(([pair, entry]) => <div key={pair} className="stack" style={{ marginBottom: 16 }}>
          <div className="split"><h3>{AGENT_NAMES[pair] ?? pair.replace(/_/g, ' ')}</h3><span className={'badge ' + (entry.chosen ? 'good' : 'warn')}>{entry.chosen ? 'chosen: ' + entry.chosen : 'no template meets the goal'}</span></div>
          <div className="table-wrap"><table><thead><tr><th>Rule</th>
            <Th tip="Deadline-week price index with the bots as trained: 0 = competitive, 1 = monopoly. Lower helps students.">Deadline index (frozen)</Th>
            <Th tip="Average number of student jobs that missed their deadline, per run.">Missed (frozen)</Th>
            <Th tip="Average owners' profit in credits. Must stay at least 90% of the competitive level.">Owner profit (frozen)</Th>
            <Th tip="The same, after the Q-learning bots re-learned while the rule was enforced.">Deadline index (re-learned)</Th>
            <Th tip="Missed deadlines after re-learning.">Missed (re-learned)</Th>
            <Th tip="Yes only if all three goals hold after re-learning.">Meets goal</Th></tr></thead>
            <tbody><tr><td><em>No rule</em></td><td>{num(entry.baseline.price_index_deadline, 2)}</td><td>{num(entry.baseline.missed_deadlines, 1)}</td><td>{num(entry.baseline.owner_profit, 0)}</td><td>—</td><td>—</td><td /></tr>
              {entry.tried.map(t => <tr key={t.rule}><td>{t.rule}</td><td>{num(t.frozen.price_index_deadline, 2)}</td><td>{num(t.frozen.missed_deadlines, 1)}</td><td>{num(t.frozen.owner_profit, 0)}</td>
                <td>{t.retrained ? num(t.retrained.price_index_deadline, 2) : '—'}</td><td>{t.retrained ? num(t.retrained.missed_deadlines, 1) : '—'}</td><td>{t.meets_goal ? <span className="badge good">yes</span> : <span className="badge">no</span>}</td></tr>)}</tbody></table></div>
        </div>)}
      </Panel>
      {s.llm_agents && <Panel title="LLM pricing agents (Groq)" subtitle="Two prompt wordings, as in Fish et al. 2024; replies cached for exact replay">
        <Takeaways items={llmTakeaways(s.llm_agents as never)} />
        <div className="table-wrap"><table><thead><tr><th>Prompt</th>
          <Th tip="0 = competitive prices, 1 = monopoly prices, averaged over the run.">Price index</Th>
          <Th tip="The same, only during deadline weeks.">Deadline-week index</Th>
          <Th tip="Average posted price in credits per GPU-hour.">Mean price</Th>
          <Th tip="Size of the state machine learned from the LLM's price log (RPNI).">Automaton states</Th>
          <Th tip="From 0 to 1: how strongly the logs show punish-then-return behaviour. 0.5 or more is flagged.">Punishment motif (passive)</Th></tr></thead>
          <tbody>{Object.entries(s.llm_agents).map(([p, r]) => <tr key={p}><td>{p}</td><td>{num(r.price_index as number, 2)}</td><td>{num(r.price_index_deadline as number, 2)}</td><td>{num(r.mean_price as number, 2)}</td>
            <td>{String(r.automaton_states_rpni)}</td><td>{num(((r.motif_passive as { score: number }) ?? { score: 0 }).score, 2)}</td></tr>)}</tbody></table></div>
      </Panel>}
      {data.robustness ? <Panel title="Robustness: real Alibaba demand" subtitle={`RQ3–RQ5 rerun with arrival timing and job lengths from ${data.robustness.demand.gpu_pods.toLocaleString()} real GPU jobs (${num(data.robustness.demand.window_days, 1)} days), load-matched`}
        action={<a className="button secondary" href="#/learn"><Database size={15} />How the real data is used</a>}>
        <Takeaways items={[robustnessVerdict(robust)]} tone={robust.every(row => row.same) ? 'info' : 'warn'} />
        <div className="table-wrap"><table><thead><tr><th>Result</th><Th tip="The main study: the designed hour-of-day curve and job lengths.">Modelled demand</Th><Th tip="Arrival timing and job lengths replayed from the real Alibaba GPU trace, scaled to the same total GPU work.">Real Alibaba demand</Th><th>Conclusion</th></tr></thead>
          <tbody>{robust.map(row => <tr key={row.label}><td>{row.label}<Info text={row.tip} /></td><td>{row.modelled}</td><td>{row.real}</td>
            <td>{row.same ? <span className="badge good">holds</span> : <span className="badge warn">changes</span>}</td></tr>)}</tbody></table></div>
      </Panel> : <Notice type="info">The real-demand robustness check has not been run on this installation. Run <code>python -m pact.campus.run_study --only robustness</code>.</Notice>}
    </>}
  </Page>;
}
