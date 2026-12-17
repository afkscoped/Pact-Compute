// Explainable governance pages: scheduler internals (KAI semantics), policy -> automaton, GPU reputation.
// Every number shown comes from /api/v2 (live installation or a seeded simulation, labelled as such); every decision
// has a "Why?" that names the numbers it rests on.
import { useEffect, useMemo, useState, type ReactNode } from 'react';
import { CartesianGrid, Legend, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { ChevronLeft, ChevronRight, FastForward, RotateCcw, Wand2 } from 'lucide-react';
import { Empty, Notice, Page, Panel, TableScroll } from './shared';
import { Badge, Stat, type Tone } from './ui/kit';
import { Info, Term, Th } from './help/kit';
import { Cite, Formula, Glossary, ProvenanceChip, Repro } from './help/xai';
import { ApiError, send, useV2 } from './v2';
import { applyAction, boardFrom, caughtCurve, groupEdges, jobsToCatch, runTrace, verdictOf, type Board, type Dfa, type SchedAction, type Verdict } from './explain-calc';

const tooltip = { background: 'var(--panel-2)', border: '1px solid var(--border-strong)', borderRadius: 10, color: 'var(--text)' };
const g3 = (x: number | null | undefined) => x == null ? '—' : Number(x.toFixed(3)).toString();

function Problem({ error }: { error: ApiError | null }) {
  if (!error) return null;
  return <Notice>{error.status === 403 ? 'Your role cannot open this view. ' + error.message : error.message}</Notice>;
}

/** "Why?" for one decision: the reason and the numbers it rests on, folded until asked for. */
export function Why({ children, label = 'Why?' }: { children: ReactNode; label?: string }) {
  return <details className="mt-1 text-[12.5px]">
    <summary className="cursor-pointer select-none text-xs font-semibold text-primary">{label}</summary>
    <div className="mt-1 space-y-1 rounded-lg border border-border bg-panel-2 px-3 py-2 leading-relaxed text-text-2">{children}</div>
  </details>;
}

/** Plain-words caption under a chart or table. */
export function Caption({ children }: { children: ReactNode }) {
  return <p className="mt-2 text-[12.5px] leading-relaxed text-text-2"><strong className="text-text">In plain words: </strong>{children}</p>;
}

export function SimulatedBadge() {
  return <ProvenanceChip kind="simulated" detail="Seeded: the same seed gives the same numbers." />;
}

function LiveChip() {
  return <ProvenanceChip kind="measured" detail="Read live from this installation's database and scheduler." />;
}

// ================================================================================================ policy automata

const VERDICT: Record<Verdict, { tone: Tone; title: string; text: string }> = {
  accepting: { tone: 'green', title: 'Accepting', text: 'If the trace ended here, the rule holds.' },
  open: { tone: 'gold', title: 'Open', text: 'Something is still owed. LTLf reads the end of a trace as final, so stopping here would break the rule.' },
  violated: { tone: 'red', title: 'Violated', text: 'This is a sink: no later event can repair it.' },
};

/** The DFA drawn as SVG: states left to right, forward moves above, backward moves below, self-loops on top. */
export function DfaDiagram({ dfa, current, last }: { dfa: Dfa; current?: string; last?: { from: string; to: string } }) {
  const R = 30, GAP = 190, PAD = 80, Y = 170;
  const pos = new Map(dfa.states.map((s, i) => [s.id, { x: PAD + i * GAP, i }]));
  const width = PAD * 2 + (dfa.states.length - 1) * GAP;
  const height = 330;
  const edges = groupEdges(dfa);
  const lines = (g: { letters: string[]; all: boolean }) => g.all ? ['any event'] : g.letters;
  return <div className="overflow-x-auto rounded-xl border border-border bg-deep">
    <svg viewBox={`0 0 ${width} ${height}`} style={{ minWidth: Math.min(width, 560), width: '100%' }} role="img"
      aria-label={`Automaton with ${dfa.states.length} states: ${dfa.states.map(s => s.id + (s.accepting ? ' (accepting)' : s.violation ? ' (violation)' : '')).join(', ')}`}>
      <defs>{['muted', 'primary'].map(c => <marker key={c} id={'arrow-' + c} viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
        <path d="M0,0 L10,5 L0,10 z" fill={`var(--${c === 'muted' ? 'muted' : 'primary'})`} /></marker>)}</defs>
      {edges.map((g, k) => {
        const a = pos.get(g.from)!, b = pos.get(g.to)!;
        const hot = !!last && last.from === g.from && last.to === g.to;
        const stroke = hot ? 'var(--primary)' : 'var(--muted)';
        const marker = `url(#arrow-${hot ? 'primary' : 'muted'})`;
        const text = lines(g);
        if (g.from === g.to) {
          const top = Y - R - 52;
          return <g key={k}><path d={`M ${a.x - 12} ${Y - R + 3} C ${a.x - 44} ${top}, ${a.x + 44} ${top}, ${a.x + 12} ${Y - R + 3}`} fill="none" stroke={stroke} strokeWidth={hot ? 2.4 : 1.3} markerEnd={marker} />
            <text x={a.x} y={top + 4 - (text.length - 1) * 12} textAnchor="middle" fontSize="10.5" fill={hot ? 'var(--primary)' : 'var(--text-2)'}>
              {text.map((t, j) => <tspan key={t} x={a.x} dy={j ? 12 : 0}>{t}</tspan>)}</text></g>;
        }
        const forward = b.i > a.i;
        const span = Math.abs(b.i - a.i);
        const lift = (62 + 34 * (span - 1)) * (forward ? -1 : 1);
        const x1 = a.x + (forward ? R - 4 : -(R - 4)) * 0.6, x2 = b.x + (forward ? -(R - 4) : R - 4) * 0.6;
        const y1 = Y + (forward ? -R * 0.8 : R * 0.8), mx = (a.x + b.x) / 2, cy = Y + lift * 2;
        const peak = Y + lift;
        return <g key={k}><path d={`M ${x1} ${y1} Q ${mx} ${cy} ${x2} ${y1}`} fill="none" stroke={stroke} strokeWidth={hot ? 2.4 : 1.3} markerEnd={marker} />
          <text x={mx} y={forward ? peak - 6 - (text.length - 1) * 12 : peak + 14} textAnchor="middle" fontSize="10.5" fill={hot ? 'var(--primary)' : 'var(--text-2)'}>
            {text.map((t, j) => <tspan key={t} x={mx} dy={j ? 12 : 0}>{t}</tspan>)}</text></g>;
      })}
      {dfa.states.map(s => {
        const { x } = pos.get(s.id)!;
        const on = s.id === current;
        const fill = s.violation ? 'var(--danger-soft)' : s.accepting ? 'var(--success-soft)' : 'var(--warning-soft)';
        const line = on ? 'var(--primary)' : s.violation ? 'var(--danger)' : s.accepting ? 'var(--success)' : 'var(--warning)';
        return <g key={s.id}><title>{`${s.id}: ${s.label}${s.accepting ? ' (accepting)' : ''}${s.violation ? ' (violation, sink)' : ''}`}</title>
          {s.id === dfa.initial && <path d={`M ${x - R - 38} ${Y} L ${x - R - 3} ${Y}`} stroke="var(--text-2)" strokeWidth={1.5} markerEnd="url(#arrow-muted)" />}
          <circle cx={x} cy={Y} r={R} fill={fill} stroke={line} strokeWidth={on ? 3.5 : 1.5} />
          {s.accepting && <circle cx={x} cy={Y} r={R - 5} fill="none" stroke={line} strokeWidth={1} />}
          <text x={x} y={Y + 4} textAnchor="middle" fontSize="11" fontWeight={600} fill="var(--text)">{s.id.length > 10 ? s.id.slice(0, 9) + '…' : s.id}</text></g>;
      })}
    </svg>
  </div>;
}

function StepThrough({ dfa }: { dfa: Dfa }) {
  const [trace, setTrace] = useState<string[]>(dfa.examples.violated ?? []);
  useEffect(() => setTrace(dfa.examples.violated ?? []), [dfa]);
  const steps = runTrace(dfa, trace);
  const last = steps[steps.length - 1];
  const state = last?.state ?? dfa.initial;
  const verdict = last ? last.verdict : verdictOf(dfa, dfa.initial);
  const meaning = (letter: string) => dfa.alphabet.find(a => a.letter === letter)?.meaning ?? letter;
  const label = (id: string) => dfa.states.find(s => s.id === id)?.label ?? id;
  return <div className="stack">
    <DfaDiagram dfa={dfa} current={state} last={last ? { from: last.from, to: last.state } : undefined} />
    <div>
      <p className="mb-1 text-[12.5px] font-semibold text-text">Step a trace: add events and watch the state move<Info text="Each button is one event of the rule's alphabet. The highlighted circle is the current state; the highlighted arrow is the move just taken." /></p>
      <div className="button-row">{dfa.alphabet.map(a => <button key={a.letter} type="button" className="button secondary" title={a.meaning} onClick={() => setTrace([...trace, a.letter])}>+ {a.letter}</button>)}</div>
      <div className="button-row mt-2">
        <button type="button" className="button secondary" disabled={!trace.length} onClick={() => setTrace(trace.slice(0, -1))}><ChevronLeft size={14} />Undo</button>
        <button type="button" className="button secondary" onClick={() => setTrace([])}><RotateCcw size={14} />Reset</button>
        {Object.entries(dfa.examples).map(([name, t]) => <button key={name} type="button" className="button secondary" onClick={() => setTrace(t)}>Example: {name}</button>)}
      </div>
    </div>
    <div className="flex flex-wrap items-center gap-1.5 text-[12px]" aria-live="polite">
      <span className="rounded-md border border-border bg-panel px-1.5 py-0.5 font-mono">{dfa.initial}</span>
      {steps.map((s, i) => <span key={i} className="inline-flex items-center gap-1.5"><span className="text-muted">— {s.letter} →</span>
        <span className={'rounded-md border px-1.5 py-0.5 font-mono ' + (s.verdict === 'violated' ? 'border-[var(--danger-line)] bg-danger-soft' : s.verdict === 'open' ? 'border-[var(--warning-line)] bg-warning-soft' : 'border-[var(--success-line)] bg-success-soft')}>{s.state}</span></span>)}
    </div>
    <div><Badge tone={VERDICT[verdict].tone}>{VERDICT[verdict].title}</Badge> <span className="text-[12.5px]">{VERDICT[verdict].text}</span>
      {last && <Why>
        <p>From <b>{last.from}</b> ({label(last.from)}), the event <b>{last.letter}</b> ({meaning(last.letter)}) leads to <b>{last.state}</b> ({label(last.state)}).</p>
        <p>{last.verdict === 'violated' ? 'That state is the violation sink of this rule.' : last.verdict === 'open' ? 'In that state the rule is waiting for a response event.' : 'That state is accepting.'}</p>
      </Why>}</div>
  </div>;
}

/** Sentence -> Dwyer pattern -> LTLf -> drawn DFA -> step a trace. */
export function AutomatonExplainer({ dfa, slotFormula }: { dfa: Dfa; slotFormula?: string }) {
  const d = dfa.dwyer;
  return <div className="stack">
    <div className="grid gap-3 md:grid-cols-2">
      <div className="clause"><header><strong>1. Specification pattern</strong><span className="badges"><Badge tone="blue">{d.pattern}</Badge><Badge>scope: {d.scope}</Badge></span></header>
        <div className="formula">{d.template}</div>
        <small className="flex flex-wrap gap-1.5">{Object.entries(d.binding).map(([k, v]) => <span key={k} className="rounded-md border border-border bg-panel px-1.5 py-0.5"><b>{k}</b> = {v}</span>)}</small>
        <Why><p>The sentence was matched to one of Dwyer, Avrunin and Corbett's property patterns (<Term word="Specification pattern" />). The pattern fixes the shape of the formula; the sentence only fills in what P, Q, R and S are. A sentence that fits no supported pattern is rejected instead of guessed.</p></Why></div>
      <div className="clause"><header><strong>2. <Term word="LTLf" /> formula</strong><Badge>finite traces</Badge></header>
        {dfa.ltlf ? <div className="formula">{dfa.ltlf}</div> : <p className="text-[12.5px]">Counter invariant: the number held never goes above the limit.</p>}
        {slotFormula && <><small className="text-muted">With the rule's own values:</small><div className="formula">{slotFormula}</div></>}
        <Why><p>G = always, F = eventually, X = next, WX = weak next (true at the last step), U = until, W = weak until (the left side may hold forever). Formulas are read on finite traces, as De Giacomo and Vardi define LTLf, because a job, a week or a booking ends.</p></Why></div>
    </div>
    <div className="clause"><header><strong>3. <Term word="DFA" /> and 4. step a trace</strong><span className="badges"><Badge tone="green">double circle = accepting</Badge><Badge tone="red">red = violation sink</Badge><Badge tone="gold">amber = open</Badge></span></header>
      <StepThrough dfa={dfa} />
      <TableScroll label="Events of this automaton"><table><thead><tr><th>Event</th><th>Meaning</th></tr></thead>
        <tbody>{dfa.alphabet.map(a => <tr key={a.letter}><td className="font-mono">{a.letter}</td><td>{a.meaning}</td></tr>)}</tbody></table></TableScroll>
      <Caption>Each step of a trace is one event. The automaton reads the events left to right; the rule holds for a trace that ends in an accepting state (double circle). Timer events such as limit_reached stand for "the time bound has passed".</Caption>
      {dfa.notes.map(n => <p key={n} className="text-[12px] text-muted">{n}</p>)}
    </div>
    {dfa.citations && <p className="text-[11.5px] text-muted">Sources: {dfa.citations.dwyer} {dfa.citations.ltlf} {dfa.citations.realtime}</p>}
  </div>;
}

type ShieldResult = { source: string; ok: boolean; error?: string; pattern?: string; label?: string; text?: string; ltlf_rule?: string; automaton?: Dfa | null; no_dfa?: string | null };
const SHIELD_DEFAULTS = `No new work on GPUs hotter than 85 C
Batch workloads must finish within 4 hours
No batch workloads start between 22:00 and 6:00
No project may borrow more than 50% above its quota for longer than 2 hours
Students may hold at most 2 GPUs between 9:00 and 17:00
GPUs should be used fairly`;

/** Platform shield rules (the ones the scheduler checks before every placement), compiled to automata. */
export function ShieldRulesExplainer() {
  const [source, setSource] = useState(SHIELD_DEFAULTS);
  const [results, setResults] = useState<ShieldResult[] | null>(null);
  const [picked, setPicked] = useState(0);
  const [error, setError] = useState('');
  async function run() {
    setError('');
    try { const r = await send<{ results: ShieldResult[] }>('POST', '/rules/explain', { sources: source.split('\n').map(s => s.trim()).filter(Boolean).slice(0, 12) }); setResults(r.results); setPicked(Math.max(0, r.results.findIndex(x => x.automaton))); }
    catch (failure) { setError(failure instanceof Error ? failure.message : String(failure)); }
  }
  useEffect(() => { void run(); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const chosen = results?.[picked];
  return <Panel title="Platform shield rules as automata" help="Platform shield rules as automata" subtitle="The rules the GPU platform checks before every admission and placement (policy shield). One sentence per line.">
    <label className="sr-only" htmlFor="shield-source">Shield rules, one per line</label>
    <textarea id="shield-source" rows={6} value={source} onChange={e => setSource(e.target.value)} />
    <div className="button-row"><button type="button" className="button primary" onClick={run}><Wand2 size={15} />Compile shield rules</button></div>
    {error && <Notice>{error}</Notice>}
    {results && <div className="stack mt-3">
      <TableScroll label="Compiled shield rules"><table><thead><tr><th>Sentence</th><th>Result</th><th>Pattern</th></tr></thead>
        <tbody>{results.map((r, i) => <tr key={i} className={i === picked ? 'bg-primary-soft' : ''}>
          <td>{r.automaton ? <button type="button" className="text-left font-semibold text-primary" onClick={() => setPicked(i)}>{r.source}</button> : r.source}</td>
          <td>{r.ok ? (r.automaton ? <Badge tone="green">compiled</Badge> : <Badge tone="gold">no finite DFA</Badge>) : <Badge tone="red">rejected</Badge>}
            <Why>{r.ok ? <p>{r.no_dfa ?? `Matched the "${r.label}" pattern: ${r.text}. Monitor formula: ${r.ltlf_rule}.`}</p> : <p>{r.error} Unsupported sentences are rejected, never guessed.</p>}</Why></td>
          <td>{r.label ?? '—'}</td></tr>)}</tbody></table></TableScroll>
      <Caption>Each line is matched against a fixed grammar of rule patterns. A line that matches becomes an automaton; a line that does not is rejected with the reason, so nothing is enforced that nobody wrote.</Caption>
      {chosen?.automaton && <AutomatonExplainer dfa={chosen.automaton} slotFormula={chosen.ltlf_rule} />}
    </div>}
  </Panel>;
}

// ================================================================================================ scheduler internals

type FsLine = { queue: string; [key: string]: number | string | boolean };
type FsStep = { step: string; text: string; lines?: FsLine[] };
type QNode = { name: string; kind: string; quota?: number; limit?: number; weight?: number; priority?: number; allocated: number; borrowed?: number; pending: number;
  demand?: number; deserved?: number; fair_share?: number; capacity?: number; children: QNode[]; steps: FsStep[] };
type Cycle = { cycle: number; at: number; last_at: number; repeats: number; counts: Record<string, number>; summary: Record<string, unknown>; actions: (SchedAction & { name?: string; deferred?: boolean })[] };
type DemoCycle = { at: number; title: string; story: string; submitted: string[]; order: string[]; actions: SchedAction[]; before: QNode; after: QNode;
  gpus: { gpu: string; node: string; jobs: { workload: string; queue: string; profile: string; over_quota: boolean }[] }[]; waiting: string[] };
type Demo = { title: string; provenance: string; setup: { gpus: { gpu: string; node: string }[]; queues: { name: string; parent: string | null; quota: number; limit: number; weight: number }[]; min_runtime_s: number; strategy: string }; cycles: DemoCycle[] };

const ACTIONS: Record<string, { tone: Tone; word: string; meaning: string }> = {
  allocate: { tone: 'green', word: 'Allocate', meaning: 'placed within the queue\'s guaranteed quota' },
  backfill: { tone: 'gold', word: 'Backfill', meaning: 'placed on idle GPUs beyond the guaranteed quota (borrowed); can be reclaimed later' },
  consolidate: { tone: 'blue', word: 'Consolidate', meaning: 'bin-packed onto a GPU or node already in use so whole GPUs or nodes stay free (at placement; running work is never moved)' },
  reclaim: { tone: 'red', word: 'Reclaim', meaning: 'borrowed GPUs taken back for a queue that is within its guarantee' },
  preempt: { tone: 'red', word: 'Preempt', meaning: 'stopped for higher-priority work in the same queue (it checkpoints and goes back to the queue)' },
  wait: { tone: 'slate', word: 'Wait', meaning: 'not placed this cycle; the reason says what it waits for' },
};

function ActionChip({ kind }: { kind: string }) {
  const a = ACTIONS[kind] ?? { tone: 'slate' as Tone, word: kind, meaning: '' };
  return <Badge tone={a.tone}>{a.word}</Badge>;
}

function ActionRow({ action, active = false }: { action: SchedAction & { name?: string; deferred?: boolean }; active?: boolean }) {
  const a = ACTIONS[action.kind];
  const numbers = Object.entries(action).filter(([k, v]) => !['kind', 'workload', 'queue', 'message', 'name', 'order', 'quota', 'gpus'].includes(k) && v !== null && typeof v !== 'object');
  const quota = (action.quota as { queue: string; used: number; need: number; after: number; quota: number; within: boolean }[] | undefined) ?? [];
  const order = action.order as { position: number; in_quota_first: boolean; over_quota_share: number | null } | undefined;
  return <div className={'rounded-lg border px-3 py-2 ' + (active ? 'border-primary bg-primary-soft' : 'border-border bg-panel')}>
    <div className="flex flex-wrap items-center gap-2"><ActionChip kind={action.kind} /><strong className="text-[13px]">{action.name ?? action.workload}</strong>
      <span className="text-[12px] text-muted">queue {action.queue}{action.gpus && action.gpus.length ? ' · ' + action.gpus.join(', ') : ''}</span>{action.deferred && <Badge>binds after reclaim</Badge>}</div>
    <p className="mt-1 text-[12.5px]">{action.message}</p>
    <Why>
      {a && <p><b>{a.word}</b> means: {a.meaning}.</p>}
      {quota.length > 0 && <p>Quota check: {quota.map(q => `${q.queue}: ${g3(q.used)} used + ${g3(q.need)} asked = ${g3(q.after)} ${q.within ? '≤' : '>'} quota ${g3(q.quota)}`).join('; ')}.</p>}
      {order && <p>Order in this cycle: request {order.position}. {order.in_quota_first ? 'It was within quota when the cycle began, so it went before over-quota requests.' : 'It was over quota when the cycle began, so in-quota requests went first.'}
        {order.over_quota_share != null && ` Its queue's over-quota share (allocated − quota) / weight was ${g3(order.over_quota_share)}; lower goes first.`}</p>}
      {numbers.length > 0 && <p className="font-mono text-[11.5px]">{numbers.map(([k, v]) => `${k}=${typeof v === 'number' ? g3(v) : String(v)}`).join(' · ')}</p>}
    </Why>
  </div>;
}

function flatten(node: QNode, depth = 0): { node: QNode; depth: number }[] {
  return [{ node, depth }, ...node.children.flatMap(c => flatten(c, depth + 1))];
}

function ShareBar({ node, scale }: { node: QNode; scale: number }) {
  const w = 130, x = (v: number) => Math.max(0, Math.min(w, (v / Math.max(scale, 1e-9)) * w));
  const own = Math.min(node.allocated, node.quota != null && node.quota >= 0 ? node.quota : node.allocated);
  return <svg width={w} height={16} role="img" aria-label={`allocated ${g3(node.allocated)}, fair share ${g3(node.fair_share)}, quota ${node.quota != null && node.quota >= 0 ? g3(node.quota) : 'none'}`}>
    <rect x={0} y={4} width={w} height={8} rx={4} fill="var(--raised)" />
    <rect x={0} y={4} width={x(own)} height={8} rx={4} fill="var(--primary)" />
    {node.allocated > own && <rect x={x(own)} y={4} width={x(node.allocated) - x(own)} height={8} fill="var(--warning)" />}
    {node.fair_share != null && <rect x={x(node.fair_share) - 1} y={0} width={2.5} height={16} fill="var(--accent)" />}
    {node.quota != null && node.quota >= 0 && <rect x={x(node.quota) - 1} y={2} width={1.5} height={12} fill="var(--text-2)" />}
  </svg>;
}

function QueueTree({ root }: { root: QNode }) {
  const rows = flatten(root);
  const scale = root.capacity ?? Math.max(...rows.map(r => Math.max(r.node.allocated, r.node.fair_share ?? 0, r.node.quota ?? 0)), 1);
  const parents = rows.filter(r => r.node.steps.length > 0);
  const lim = (v?: number) => v == null ? '—' : v < 0 ? 'none' : g3(v);
  return <div className="stack">
    <TableScroll label="Queue tree"><table><thead><tr><Th tip="Organisation → department → project. Only projects (leaf queues) hold workloads.">Queue</Th>
      <Th tip="Deserved quota: GPUs guaranteed to this queue. -1 (none) means no fixed guarantee.">Quota</Th>
      <Th tip="Over-quota weight: how spare GPUs are split between queues that want more.">Weight</Th>
      <Th tip="Hard limit: never more than this, even when GPUs are idle.">Limit</Th>
      <Th tip="GPUs its running workloads hold now (fractions count as parts of a GPU).">Allocated</Th>
      <Th tip="Allocated above the guaranteed quota: these GPUs can be reclaimed.">Borrowed</Th>
      <Th tip="GPUs asked for by workloads still waiting.">Pending</Th>
      <Th tip="What this queue should get if everyone's demand were served fairly: guarantees first, spare GPUs by weight.">Fair share</Th>
      <Th tip="Blue = allocated within quota, amber = borrowed, thin dark tick = quota, teal tick = fair share.">Picture</Th></tr></thead>
      <tbody>{rows.map(({ node, depth }) => <tr key={node.name}>
        <td style={{ paddingLeft: 10 + depth * 18 }}><span className="font-semibold">{node.name}</span> <span className="text-[11px] text-muted">{node.kind}{node.kind === 'organisation' ? ` · ${g3(node.capacity)} GPUs` : ''}</span></td>
        <td>{node.kind === 'organisation' ? '—' : lim(node.quota)}</td><td>{node.weight ?? '—'}</td><td>{node.kind === 'organisation' ? '—' : lim(node.limit)}</td>
        <td>{g3(node.allocated)}</td><td>{node.borrowed ? <Badge tone="gold">{g3(node.borrowed)}</Badge> : '0'}</td><td>{g3(node.pending)}</td>
        <td>{node.fair_share != null ? <strong>{g3(node.fair_share)}</strong> : '—'}</td><td><ShareBar node={node} scale={scale} /></td></tr>)}</tbody></table></TableScroll>
    <Caption>Each row is a queue. A project may use more than its quota when GPUs are idle (borrowed, amber), but borrowed GPUs are the first taken back when another project needs its guarantee. The fair share is worked out below: guarantees first, then spare GPUs split by weight.</Caption>
    {parents.map(({ node }) => <Why key={node.name} label={`Why this fair share? How ${node.name}'s ${g3(node.fair_share ?? node.capacity)} GPUs were split`}>
      {node.steps.map((s, i) => <div key={i}><p><b>{s.step}:</b> {s.text}</p>
        {s.lines && s.lines.length > 0 && <p className="font-mono text-[11.5px]">{s.lines.map(l => Object.entries(l).map(([k, v]) => `${k}=${typeof v === 'number' ? g3(v) : String(v)}`).join(' ')).join('  |  ')}</p>}</div>)}
    </Why>)}
  </div>;
}

function GpuBoard({ board, gpus }: { board: Board; gpus: { gpu: string; node: string }[] }) {
  const colour = (queue: string) => queue.includes('vision') ? 'var(--primary)' : queue.includes('nlp') ? 'var(--accent)' : 'var(--warning)';
  const nodes = [...new Set(gpus.map(g => g.node))];
  return <div className="grid gap-3 sm:grid-cols-2">{nodes.map(n => <div key={n} className="rounded-xl border border-border bg-deep p-2.5">
    <p className="mb-1.5 text-[11.5px] font-semibold text-muted">node {n}</p>
    <div className="grid grid-cols-2 gap-2">{gpus.filter(g => g.node === n).map(g => {
      const jobs = board[g.gpu] ?? [];
      const used = jobs.reduce((s, j) => s + j.units, 0);
      return <div key={g.gpu} className="rounded-lg border border-border bg-panel p-2" aria-label={`GPU ${g.gpu}: ${jobs.length ? jobs.map(j => j.workload + ' ' + j.units + ' GPU' + (j.borrowed ? ' borrowed' : '')).join(', ') : 'idle'}`}>
        <div className="flex justify-between text-[11.5px]"><b>{g.gpu}</b><span className="text-muted">{used ? g3(used) + ' used' : 'idle'}</span></div>
        <div className="mt-1 flex h-5 overflow-hidden rounded bg-raised">{jobs.map(j => <span key={j.workload} title={`${j.workload} (${j.queue})${j.borrowed ? ', borrowed' : ''}`} className="grid place-items-center text-[10px] font-bold text-primary-ink"
          style={{ width: j.units * 100 + '%', background: colour(j.queue), backgroundImage: j.borrowed ? 'repeating-linear-gradient(45deg, transparent 0 4px, rgba(0,0,0,.22) 4px 7px)' : undefined }}>{j.workload}</span>)}</div>
      </div>;
    })}</div></div>)}</div>;
}

function DemoStepper() {
  const [demo, setDemo] = useState<Demo | null>(null);
  const [error, setError] = useState('');
  const [cycle, setCycle] = useState(0);
  const [step, setStep] = useState(0);
  async function load() {
    setError('');
    try { setDemo(await send<Demo>('GET', '/scheduler/demo')); setCycle(0); setStep(0); }
    catch (failure) { setError(failure instanceof Error ? failure.message : String(failure)); }
  }
  useEffect(() => { void load(); }, []);
  const c = demo?.cycles[cycle];
  const start = useMemo<Board>(() => {
    if (!demo) return {};
    const empty: Board = Object.fromEntries(demo.setup.gpus.map(g => [g.gpu, []]));
    return cycle === 0 ? empty : { ...empty, ...boardFrom(demo.cycles[cycle - 1].gpus) };
  }, [demo, cycle]);
  const board = useMemo(() => (c?.actions ?? []).slice(0, step).reduce(applyAction, start), [c, step, start]);
  const done = !!c && step >= c.actions.length;
  return <Panel title="Step through a scheduling cycle" help="Step through a scheduling cycle" subtitle="Three cycles of the real scheduler function on four simulated GPUs: borrow, reclaim, then priority preemption."
    action={<span className="flex flex-wrap items-center gap-2"><SimulatedBadge /><button type="button" className="button primary" onClick={load}><RotateCcw size={15} />Load demo scenario</button></span>}>
    {error && <Notice>{error}</Notice>}
    {!demo || !c ? <p className="muted">Loading the scenario…</p> : <div className="stack">
      <div className="seg" role="group" aria-label="Cycle">{demo.cycles.map((x, i) => <button key={i} type="button" aria-pressed={i === cycle} onClick={() => { setCycle(i); setStep(0); }}>Cycle {i + 1}: {x.title.split(':')[0]}</button>)}</div>
      <p className="text-[13px]"><b>{c.title}.</b> {c.story} <span className="text-muted">(t = {c.at} s; submitted: {c.submitted.join(', ')})</span></p>
      <div className="button-row">
        <button type="button" className="button secondary" disabled={step === 0} onClick={() => setStep(step - 1)}><ChevronLeft size={14} />Back</button>
        <button type="button" className="button primary" disabled={done} onClick={() => setStep(step + 1)}>Next action<ChevronRight size={14} /></button>
        <button type="button" className="button secondary" disabled={done} onClick={() => setStep(c.actions.length)}><FastForward size={14} />Run the whole cycle</button>
        {done && cycle < demo.cycles.length - 1 && <button type="button" className="button secondary" onClick={() => { setCycle(cycle + 1); setStep(0); }}>Next cycle<ChevronRight size={14} /></button>}
        <span className="text-[12px] text-muted">action {step} of {c.actions.length} · order the scheduler took the requests: {c.order.join(' → ')}</span>
      </div>
      <div className="grid gap-4 lg:grid-cols-[1.1fr_1fr]">
        <div><p className="mb-1.5 text-[12.5px] font-semibold">GPUs {step === 0 ? 'when the cycle starts' : done ? 'after the cycle' : `after action ${step}`}</p>
          <GpuBoard board={board} gpus={demo.setup.gpus} />
          <Caption>Each box is one GPU; a coloured block is a workload (blue = vision, teal = nlp), its width the share of the GPU it holds. Striped blocks run on borrowed GPUs, beyond the project's guarantee.</Caption></div>
        <div className="stack">{c.actions.map((a, i) => i < step ? <ActionRow key={i} action={a} active={i === step - 1} /> : null)}
          {step === 0 && <p className="text-[12.5px] text-muted">Press Next action to see what the scheduler decides first, and why.</p>}
          {done && c.waiting.length > 0 && <p className="text-[12.5px]">Still waiting after this cycle: {c.waiting.join(', ')} (preempted or reclaimed work goes back to the queue).</p>}</div>
      </div>
      <p className="text-[12.5px] font-semibold">Queues {done ? 'after' : 'at the start of'} cycle {cycle + 1}</p>
      <QueueTree root={done ? c.after : c.before} />
    </div>}
  </Panel>;
}

export function SchedulerPage() {
  const { data: live, error } = useV2<{ tree: QNode; gpus_by_provenance: Record<string, number>; strategy: string; min_runtime_s: number; backend: string }>('/scheduler/queues', 10000);
  const { data: log } = useV2<{ cycles: Cycle[]; kept: number }>('/scheduler/cycles', 5000);
  const kinds = live ? Object.entries(live.gpus_by_provenance) : [];
  return <Page title="Scheduler internals" subtitle="How the GPU scheduler (KAI Scheduler semantics) shares GPUs between projects: guaranteed quotas, borrowing idle GPUs, taking them back, and priority, with the arithmetic shown.">
    <Problem error={error} />
    <DemoStepper />
    <Panel title="Queue tree and fair share" help="Queue tree and fair share" subtitle={live ? `Live: ${g3(live.tree.capacity)} schedulable GPUs (${kinds.map(([k, n]) => `${n} ${k}`).join(', ') || 'none'}); placement strategy ${live.strategy}; new work protected for ${live.min_runtime_s} s.` : 'Loading the live queues…'}
      action={<span className="flex gap-1.5"><LiveChip />{live && (live.gpus_by_provenance.simulated ?? 0) > 0 && <Badge tone="gold">includes simulated GPUs</Badge>}</span>}>
      {live ? (live.tree.children.length ? <QueueTree root={live.tree} /> : <Empty title="No queues yet">Create a department and a project (Quotas and grants) to see their queues here.</Empty>) : <p className="muted">Loading…</p>}
    </Panel>
    <Panel title="Scheduling-cycle log" help="Scheduling-cycle log" subtitle={`What the embedded scheduler did in its recent cycles (kept in memory, last ${log?.kept ?? 80}). A cycle that only repeats the same waits is folded into one line.`} action={<LiveChip />}>
      {!log ? <p className="muted">Loading…</p> : !log.cycles.length ? <Empty title="No cycles recorded since the server started">A cycle is recorded when there is pending work. Submit a workload, or step through the demo scenario above.</Empty> :
        <div className="stack">{log.cycles.map(cy => <details key={cy.cycle} className="rounded-xl border border-border bg-deep px-3 py-2" open={cy === log.cycles[0]}>
          <summary className="flex cursor-pointer flex-wrap items-center gap-2 text-[13px]"><b>Cycle {cy.cycle}</b><span className="text-muted">{new Date(cy.at * 1000).toLocaleTimeString()}{cy.repeats > 1 ? ` · same result ${cy.repeats}× until ${new Date(cy.last_at * 1000).toLocaleTimeString()}` : ''}</span>
            {Object.entries(cy.counts).map(([k, n]) => <span key={k} className="inline-flex items-center gap-1"><ActionChip kind={k} />×{n}</span>)}</summary>
          <div className="stack mt-2">{cy.actions.map((a, i) => <ActionRow key={i} action={a} />)}</div></details>)}</div>}
      <Caption>Every line is one decision the scheduler took, in the order it took it. Open "Why?" for the quota sum, the order it used and the raw numbers.</Caption>
    </Panel>
    <Repro command="pytest tests/test_platform_kai_explain.py" seeds="none needed: the demo is deterministic" data="kai_demo.py (4 simulated GPUs, 2 projects)" />
    <Glossary words={['Scheduling cycle', 'Deserved quota', 'Over-quota weight', 'Fair share', 'Borrowing', 'Backfill', 'Reclaim', 'Preempt', 'Consolidate']} />
  </Page>;
}

// ================================================================================================ GPU reputation

type Formula = { alpha: number; beta: number; evidence: number; rep: number; distrust: number; novelty: number; raw: number; base: number; ceiling: number; p: number; binds: string; rep_text: string; p_text: string; binds_text: string };
type SimRow = { job: number; alpha_before: number; beta_before: number; rep_before: number; p: number; roll: number; sampled: boolean; cheated: boolean; result: string; alpha: number; beta: number; rep: number };
type SimGpu = { id: string; label: string; cheat_rate: number; rows: SimRow[]; checks: number; caught_at: number | null; final: Formula };
type Sim = { provenance: string; jobs: number; cheat_rate: number; seed: number; base: number; trials: number; start: { alpha: number; beta: number }; gpus: SimGpu[];
  comparison: { budget_per_job: number; honest_checks_mean: number; curve: { m: number; adaptive: number; fixed_same_budget: number; fixed_same_budget_formula: number; fixed_base: number }[]; text: string; weakness: string } };
type LiveCheck = { kind: string; at: number | null; status: string; detail?: string; effect: string; p?: number | null; roll?: number | null; sampled?: boolean; workload?: string; name?: string };
type LiveGpu = { gpu: string; model: string; node: string; provenance: string; health: string; formula: Formula; checks: LiveCheck[]; history: { at: number | null; alpha: number; beta: number; rep: number | null; event: string }[]; history_note: string };
type GpuRow = { gpu: string; model: string; node: string; provenance: string; health: string; alpha: number; beta: number; rep: number; p: number };

function FormulaCard({ f, origin }: { f: Formula; origin: ReactNode }) {
  return <div className="stack">
    <div className="metrics-grid">
      <Stat label="α (good evidence)" value={g3(f.alpha)} hint="+1 per passed check" />
      <Stat label="β (bad evidence)" value={g3(f.beta)} hint="+3 per failed challenge, +9 per failed re-run" tone={f.beta > 3 ? 'red' : undefined} />
      <Stat label="Reputation (rep)" value={f.rep.toFixed(3)} hint="expected chance the next result is honest" tone={f.rep >= 0.9 ? 'green' : f.rep < 0.6 ? 'red' : 'gold'} />
      <Stat label="Check rate (p)" value={f.p.toFixed(3)} hint={`share of jobs re-run elsewhere (floor ${f.base}, ceiling ${f.ceiling})`} tone="blue" />
    </div>
    <Formula symbolic="rep = α / (α + β)" filled={`${g3(f.alpha)} / (${g3(f.alpha)} + ${g3(f.beta)})`} result={f.rep.toFixed(3)} />
    <Formula symbolic="p = min(ceiling, max(floor, (1 − rep) × 1.5 + 1/√(α + β)))" filled={`min(${f.ceiling}, max(${f.base}, ${f.distrust.toFixed(3)} + ${f.novelty.toFixed(3)}))`}
      result={f.p.toFixed(3)} note="verification.sampling_rate; the same function decides real re-checks." />
    <p className="text-[12.5px]">{f.binds_text} {origin}</p>
    <Why label="Why is p this value?"><p>p grows with doubt about the record (1 − rep, weighted 1.5) and with how short the record is (1/√(α+β)). A new GPU therefore starts near the ceiling and earns fewer checks as clean results pile up; one failed check adds 3 to β and sends p back up.</p>
      <p>Here: doubt term {f.distrust.toFixed(3)} + short-record term {f.novelty.toFixed(3)} = {f.raw.toFixed(3)}, then clipped to [{f.base}, {f.ceiling}] → p = {f.p.toFixed(3)}.</p></Why>
  </div>;
}

function SimRows({ gpu }: { gpu: SimGpu }) {
  const [all, setAll] = useState(false);
  const rows = all ? gpu.rows : gpu.rows.slice(0, 25);
  return <>
    <TableScroll label={'Re-checks for ' + gpu.label}><table><thead><tr><Th tip="Job number on this GPU.">Job</Th><Th tip="Check rate p before this job.">p</Th>
      <Th tip="The seeded dice roll. The job is re-run on another node when roll < p.">Dice roll</Th><Th tip="Was this job re-run on another node?">Checked?</Th>
      <Th tip="Did this simulated GPU return a wrong result for this job?">Cheated?</Th><Th tip="What happened, and what it did to α and β.">Result</Th><Th tip="Reputation after the job.">rep after</Th></tr></thead>
      <tbody>{rows.map(r => <tr key={r.job}><td>{r.job}</td><td>{r.p.toFixed(3)}</td><td>{r.roll.toFixed(3)}</td><td>{r.sampled ? 'yes' : 'no'}</td><td>{r.cheated ? <Badge tone="red">yes</Badge> : 'no'}</td>
        <td><Badge tone={r.result === 'caught' ? 'red' : r.result === 'passed' ? 'green' : r.cheated ? 'gold' : 'slate'}>{r.result}</Badge>
          <Why><p>Roll {r.roll.toFixed(4)} {r.sampled ? '<' : '≥'} p {r.p.toFixed(4)}, so this job was {r.sampled ? 're-run on another node' : 'not re-run'}.
            {r.sampled ? (r.cheated ? ` The results differed: β ${r.beta_before} → ${r.beta} (+3 × weight 3).` : ` The results matched: α ${r.alpha_before} → ${r.alpha}.`) : r.cheated ? ' The wrong result went unnoticed this time; α and β do not change.' : ' α and β do not change.'}</p></Why></td>
        <td>{r.rep.toFixed(3)}</td></tr>)}</tbody></table></TableScroll>
    {gpu.rows.length > 25 && <button type="button" className="button secondary mt-2" onClick={() => setAll(!all)}>{all ? 'Show the first 25 jobs' : `Show all ${gpu.rows.length} jobs`}</button>}
  </>;
}

export function ReputationPage() {
  const { data: list, error } = useV2<{ gpus: GpuRow[]; base: number }>('/reputation', 15000);
  const { data: sim } = useV2<Sim>('/reputation/simulated');
  const [selected, setSelected] = useState('sim-cheater');
  const isSim = selected.startsWith('sim-');
  const { data: live, error: liveError } = useV2<LiveGpu>(isSim ? null : '/reputation/' + encodeURIComponent(selected), 15000);
  const [cheat, setCheat] = useState(1);
  const simGpu = sim?.gpus.find(g => g.id === selected);
  const formula = isSim ? simGpu?.final : live?.formula;
  const p = formula?.p ?? 0;
  const curve = useMemo(() => caughtCurve(p, 60, cheat).map(x => ({ ...x, probability: Number(x.probability.toFixed(4)) })), [p, cheat]);
  const need = jobsToCatch(p, 0.95, cheat);
  type HistoryPoint = { x: number; alpha: number; beta: number; rep: number | null; p: number | null };
  const history: HistoryPoint[] = isSim ? (simGpu?.rows ?? []).map(r => ({ x: r.job, alpha: r.alpha, beta: r.beta, rep: r.rep, p: r.p }))
    : (live?.history ?? []).map((h, i) => ({ x: i, alpha: h.alpha, beta: h.beta, rep: h.rep, p: null }));
  const origin = isSim ? <SimulatedBadge /> : live ? (live.provenance === 'simulated' ? <SimulatedBadge /> : <LiveChip />) : null;
  return <Page title="GPU reputation" subtitle="How much the platform trusts each GPU's results, how often it re-checks them, and how fast a cheating GPU gets caught. Beta reputation (Jøsang and Ismail 2002) with Proof-of-Sampling style spot checks (Zhang et al. 2024).">
    <Problem error={error} />
    <Panel title="GPUs" help="Reputation GPUs" subtitle="Pick a GPU. The two simulated GPUs are preloaded: one honest, one that returns wrong results on some jobs.">
      <TableScroll label="GPUs and their reputation"><table><thead><tr><Th tip="Simulated GPUs are computed with seeded dice; the others are this installation's GPUs.">GPU</Th><Th tip="Where the numbers come from.">Kind</Th>
        <Th tip="Weighted count of passed checks.">α</Th><Th tip="Weighted count of failed checks.">β</Th><Th tip="α / (α + β)">rep</Th><Th tip="Chance a job on this GPU is re-run elsewhere.">p</Th></tr></thead>
        <tbody>{(sim?.gpus ?? []).map(g => <tr key={g.id} className={selected === g.id ? 'bg-primary-soft' : ''}><td><button type="button" className="text-left font-semibold text-primary" onClick={() => setSelected(g.id)}>{g.label}</button></td>
          <td><SimulatedBadge /></td><td>{g3(g.final.alpha)}</td><td>{g3(g.final.beta)}</td><td>{g.final.rep.toFixed(3)}</td><td>{g.final.p.toFixed(3)}</td></tr>)}
          {(list?.gpus ?? []).map(g => <tr key={g.gpu} className={selected === g.gpu ? 'bg-primary-soft' : ''}><td><button type="button" className="text-left font-semibold text-primary" onClick={() => setSelected(g.gpu)}>{g.gpu}</button> <span className="text-[11px] text-muted">{g.model}</span></td>
            <td>{g.provenance === 'simulated' ? <SimulatedBadge /> : <LiveChip />}</td><td>{g3(g.alpha)}</td><td>{g3(g.beta)}</td><td>{g.rep.toFixed(3)}</td><td>{g.p.toFixed(3)}</td></tr>)}</tbody></table></TableScroll>
      <Caption>Every GPU starts with a little trust and earns more with each passed check. The fewer checks it has passed, or the more it has failed, the more of its jobs are re-run on another machine.</Caption>
    </Panel>
    <Problem error={liveError} />
    {formula && <Panel title="Reputation and check rate, with the numbers" help="Reputation and check rate" subtitle={isSim ? simGpu?.label : `${live?.gpu} · ${live?.model} · node ${live?.node}`}>
      <FormulaCard f={formula} origin={origin} />
      {isSim && simGpu && <p className="mt-2 text-[12.5px]">{simGpu.checks} of {simGpu.rows.length} jobs were re-checked{simGpu.caught_at ? `; first caught at job ${simGpu.caught_at}` : '; never caught (it never cheated)'}.</p>}
    </Panel>}
    {history.length > 1 && <Panel title="α and β over time" help="Reputation history" subtitle={isSim ? 'After each job of the simulated GPU' : 'Reconstructed from recorded challenges'} action={origin}>
      <div className="chart"><ResponsiveContainer width="100%" height="100%"><LineChart data={history}>
        <CartesianGrid stroke="var(--border)" /><XAxis dataKey="x" stroke="var(--muted)" label={{ value: isSim ? 'job' : 'check', position: 'insideBottomRight', offset: -4, fill: 'var(--muted)', fontSize: 11 }} /><YAxis yAxisId="ev" stroke="var(--muted)" />
        <YAxis yAxisId="pr" orientation="right" domain={[0, 1]} stroke="var(--muted)" /><Tooltip contentStyle={tooltip} /><Legend />
        <Line yAxisId="ev" dataKey="alpha" name="α (good)" stroke="var(--success)" strokeWidth={2} dot={false} isAnimationActive={false} />
        <Line yAxisId="ev" dataKey="beta" name="β (bad)" stroke="var(--danger)" strokeWidth={2} dot={false} isAnimationActive={false} />
        <Line yAxisId="pr" dataKey="rep" name="rep" stroke="var(--primary)" strokeWidth={2} dot={false} isAnimationActive={false} />
        {isSim && <Line yAxisId="pr" dataKey="p" name="p (check rate)" stroke="var(--warning)" strokeDasharray="5 4" dot={false} isAnimationActive={false} />}
      </LineChart></ResponsiveContainer></div>
      <Caption>Green climbs with each passed check, red jumps by 3 or 9 with each failed one. The blue line (rep, right axis) follows; {isSim ? 'the dashed amber line is how often the next job will be checked.' : 'this history is rebuilt backwards from the current numbers.'}</Caption>
      {!isSim && live && <p className="text-[11.5px] text-muted">{live.history_note}</p>}
    </Panel>}
    <Panel title="Each re-check, with its dice roll" help="Reputation re-checks" subtitle={isSim ? 'Seeded dice: the same rolls for both simulated GPUs, so the only difference is honesty.' : 'Timed challenges and spot re-executions recorded for this GPU'} action={origin}>
      {isSim ? (simGpu ? <SimRows gpu={simGpu} /> : <p className="muted">Loading…</p>) : !live ? <p className="muted">Loading…</p> : !live.checks.length ? <Empty title="No checks recorded for this GPU yet" /> :
        <TableScroll label="Recorded checks"><table><thead><tr><Th tip="When the check ran.">When</Th><Th tip="Timed challenge or re-execution on another node.">Kind</Th><Th tip="Check rate when the job finished (re-executions only).">p</Th>
          <Th tip="The dice the platform rolled for this job: random.Random(workload id).">Dice roll</Th><Th tip="Outcome.">Result</Th><Th tip="Change to α or β.">Effect</Th></tr></thead>
          <tbody>{live.checks.map((c, i) => <tr key={i}><td>{c.at ? new Date(c.at * 1000).toLocaleString() : '—'}</td><td>{c.kind}{c.name ? ` · ${c.name}` : ''}</td><td>{c.p != null ? c.p.toFixed(3) : '—'}</td><td>{c.roll != null ? c.roll.toFixed(3) : '—'}</td>
            <td><Badge tone={['passed', 'identical', 'equivalent'].includes(c.status) ? 'green' : ['failed', 'mismatch'].includes(c.status) ? 'red' : 'slate'}>{c.status}</Badge>
              <Why><p>{c.kind === 'challenge' ? 'A timed GEMM challenge: the GPU commits to a Merkle root of a matrix product before a deadline, then reveals rows the platform recomputes. ' + (c.detail ?? '')
                : `Roll ${c.roll?.toFixed(4)} ${c.sampled ? '<' : '≥'} p ${c.p?.toFixed(4)}: ${c.sampled ? 'the job was re-run on another node.' : 'not re-run.'} ${c.detail ?? ''}`}</p></Why></td><td>{c.effect}</td></tr>)}</tbody></table></TableScroll>}
      <Caption>A check is either a timed challenge or a re-run of a finished job on another machine. Each passed check adds to α; each failed one adds three times as much to β, so cheating costs more trust than honesty earns.</Caption>
    </Panel>
    <Panel title="Chance of catching a cheater" help="Chance of catching a cheater" subtitle={`P(caught within m jobs) = 1 − (1 − p·c)^m, with this GPU's p = ${p.toFixed(3)}`}
      action={<label className="flex items-center gap-2 text-[12.5px]">cheats on<select aria-label="Cheat rate" value={cheat} onChange={e => setCheat(Number(e.target.value))}>{[1, 0.5, 0.3, 0.1].map(c => <option key={c} value={c}>{c * 100}% of jobs</option>)}</select></label>}>
      <div className="chart"><ResponsiveContainer width="100%" height="100%"><LineChart data={curve}>
        <CartesianGrid stroke="var(--border)" /><XAxis dataKey="m" stroke="var(--muted)" /><YAxis domain={[0, 1]} stroke="var(--muted)" /><Tooltip contentStyle={tooltip} />
        <ReferenceLine y={0.95} stroke="var(--muted)" strokeDasharray="4 4" label={{ value: '95%', fill: 'var(--muted)', fontSize: 10 }} />
        <Line dataKey="probability" name="P(caught within m jobs)" stroke="var(--primary)" strokeWidth={2} dot={false} isAnimationActive={false} />
      </LineChart></ResponsiveContainer></div>
      <Caption>If this GPU cheated on {cheat * 100}% of its jobs and kept today's check rate, this is the chance it has been caught after m jobs. {need ? `It reaches 95% after ${need} jobs.` : 'With p = 0 it would never be caught.'} The formula assumes p stays fixed; in the platform one failure raises p at once.</Caption>
      {sim && <>
        <p className="mt-3 text-[13px] font-semibold">Adaptive versus fixed-rate sampling <SimulatedBadge /></p>
        <div className="chart"><ResponsiveContainer width="100%" height="100%"><LineChart data={sim.comparison.curve.slice(0, 60)}>
          <CartesianGrid stroke="var(--border)" /><XAxis dataKey="m" stroke="var(--muted)" /><YAxis domain={[0, 1]} stroke="var(--muted)" /><Tooltip contentStyle={tooltip} /><Legend />
          <Line dataKey="adaptive" name="adaptive p (this platform)" stroke="var(--primary)" strokeWidth={2} dot={false} isAnimationActive={false} />
          <Line dataKey="fixed_same_budget" name={`fixed p = ${(sim.comparison.budget_per_job * 100).toFixed(1)}% (same checks on honest GPUs)`} stroke="var(--accent)" strokeWidth={2} dot={false} isAnimationActive={false} />
          <Line dataKey="fixed_base" name={`fixed p = ${sim.base * 100}% (the floor)`} stroke="var(--muted)" strokeDasharray="5 4" dot={false} isAnimationActive={false} />
        </LineChart></ResponsiveContainer></div>
        <Caption>{sim.comparison.text} Same budget means the fixed rate spends as many checks on an honest GPU as adaptive sampling does, so the comparison is fair on cost.</Caption>
        <Why label="Where adaptive sampling is weak"><p>{sim.comparison.weakness}</p></Why>
      </>}
    </Panel>
    <Panel title="Sources and how they map here" help="Reputation sources">
      <ul className="list-disc space-y-1 pl-5 text-[12.5px]">
        <li><Cite>Jøsang &amp; Ismail 2002</Cite> A. Jøsang and R. Ismail. The Beta reputation system. 15th Bled Electronic Commerce Conference, 2002. Here: α counts passed checks, β failed ones, rep = α/(α+β) is the Beta mean (verification.reputation).</li>
        <li><Cite>Zhang et al. 2024</Cite> Y. Zhang et al. Proof of Sampling: a Nash equilibrium-based verification protocol for decentralized systems. arXiv:2405.00295, 2024. Here: a random share p of finished jobs is re-run on another node, with p set from the GPU's record (verification.sampling_rate, reexecution.completed).</li>
        <li>Penalties: a failed timed challenge adds 3 to β, a failed re-execution 9 (weight 3), a hardware passport mismatch 6. A mismatch opens a dispute; a third node breaks the tie before anyone is blamed.</li>
      </ul>
    </Panel>
    <Repro command="pytest tests/test_platform_reputation_explain.py" seeds="dice seed 7, cheat seed 8; comparison trials use seeds 10000+t, 20000+t, 30000+t, 40000+t (t < 1000)"
      data="reputation_explain.simulate(): 120 jobs, cheat rate 30%, floor 5%" />
    <Glossary words={['Beta reputation', 'Proof of Sampling', 'Check rate', 'Monte Carlo']} />
  </Page>;
}
