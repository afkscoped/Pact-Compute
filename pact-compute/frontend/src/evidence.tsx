// Four objectives and results: for each of PACT's four objectives (fair scheduling, rules checked, billing verified,
// misuse detected) plus energy, scale and real GPUs, the live demo that shows it, the numbers that back it (read from
// the results registry, each with its source file, hash, provenance and interval), the tests that prove it, and its
// honest limits. Live cards use the registry. The dated field report is an independent snapshot. See /api/v2/results/registry.
import { ArchiveReplay } from './archive-replay';
import { CheckCircle2, ExternalLink, FileCheck2 } from 'lucide-react';
import { Page, Panel, message } from './shared';
import { Card } from './ui';
import { Info } from './help/kit';
import { Cite, NextStep, ProvenanceChip, Repro, Verdict, type Provenance } from './help/xai';
import { useV2 } from './v2';

type Entry = {
  id: string; objective: string; objective_title: string; claim: string; value: number; unit: string; ci95: [number, number] | null;
  n: number | null; provenance: Provenance; source: string; sha256: string; command: string; note: string | null;
};
export type Slices = {
  sha256: string;
  snapshots: {strategy: string; quantum: number; placed: number; requested: number; reserved: number; excess: number}[];
  chronological: {strategy: string; submitted: number; excluded: number; finished: number; running: number; waiting: number;
    large_ever_blocked: number; queues: Record<string, { starts: number; p95_s: number | null }> }[];
};
export function SliceStudy({study}: {study: Slices}) {
  return <details className="rounded-lg border border-border p-4">
    <summary>GPU slicing · simulated OpenB admission</summary>
    <p>Three virtual A100s reset after every eight requests. Smaller increments can reduce rounding waste. These snapshots measure admission only.</p>
    <div className="overflow-x-auto"><table><caption>First 800 eligible requests · units in milli-GPU</caption>
      <thead><tr><th>Strategy</th><th>Increment</th><th>Placed</th><th>Requested</th><th>Reserved</th><th>Excess</th></tr></thead>
      <tbody>{study.snapshots.map(s => <tr key={s.strategy+s.quantum}><td>{s.strategy}</td><td>{s.quantum}</td>
        <td><meter min={0} max={800} value={s.placed} aria-label="Jobs placed" /> {s.placed}</td>
        <td>{s.requested}</td><td>{s.reserved}</td><td>{s.excess}</td></tr>)}</tbody></table></div>
    <h4>Next 80 rows · chronological replay</h4>
    <p>Alternating synthetic queues, first-fit arrival order with backfill. Duration uses deletion minus creation. Nonpositive spans are excluded.
      Each card reserves 4096 MiB. Assumed working memory is 4096 MiB plus 64 MiB per requested milli-GPU. Cutoff is the last arrival.</p>
    {study.chronological.map(s => <div key={s.strategy} className="my-2"><strong>{s.strategy}</strong> · {s.submitted} submitted, {s.excluded} excluded,
      {' '}{s.finished} finished, {s.running} running, {s.waiting} waiting. {s.large_ever_blocked} requests of at least 75% blocked at least once.
      {Object.entries(s.queues).map(([q,v]) => <p key={q}>Queue {q} · {v.starts} starts · p95 wait {v.p95_s == null ? 'unavailable' : v.p95_s + ' s'}</p>)}</div>)}
    <code className="break-all">python -m pact.platform.slice_study · SHA-256 {study.sha256}</code>
  </details>;
}

type Registry = { slicing?: Slices; tariff_example?: { accepted: number; refunded: number; held_mc: number; released_mc: number; net_mc: number;
  journal: {kind: string; project: number; producer: number; platform: number}[] }; entries: Entry[]; missing: { source: string; reason: string }[]; objectives: Record<string, string> };

type Objective = {
  key: string; question: string; how: string; demo: { to: string; label: string }[]; tests: string[]; limit: string; cites: string[];
};
const OBJECTIVES: Objective[] = [
  { key: 'fair', question: 'Who gets which GPU, and for how long?',
    how: 'Queues follow the college (organisation → department → project). Each has a guaranteed quota; idle GPUs are lent to busy queues by weight and taken back (reclaimed) when their owner needs them. Grants expire on their own.',
    demo: [{ to: '/control', label: 'Control room: queues and the fleet' }, { to: '/platform/allocations', label: 'Grants and allocations' }],
    tests: ['tests/test_platform_scheduler.py', 'tests/test_platform_allocation.py', 'tests/test_scheduler_baselines.py'],
    limit: 'Fairness here is measured on simulated GPUs; the KAI replays used simulated nodes (KWOK) with the real KAI scheduler.',
    cites: ['NVIDIA KAI Scheduler', 'Jain, Chiu & Hawe 1984 (fairness index)', 'Weng et al., USENIX ATC 2023 (openb trace)'] },
  { key: 'rules', question: 'Are the lab\'s rules followed?',
    how: 'A plain-English rule is matched to a known rule pattern, turned into a temporal-logic formula and then into a small state machine (automaton). Every request steps the machine; a request that would break a rule is refused before it runs, with the rule and the reason.',
    demo: [{ to: '/campus/policies', label: 'Policy studio: sentence → formula → automaton' }, { to: '/platform/agreements', label: 'Contract agreements' }],
    tests: ['tests/test_campus.py', 'tests/test_platform_agreements.py'],
    limit: 'The waiting cost of refusals (RQ2) is still being measured. Sentences that fit no pattern are rejected, never guessed.',
    cites: ['Dwyer et al., ICSE 1999', 'De Giacomo & Vardi, IJCAI 2013', 'Alshiekh et al., AAAI 2018 (shielding)'] },
  { key: 'billing', question: 'Was the work real, and is only real work paid for?',
    how: 'Every 10 seconds of GPU work is graded by six layers (passport, timed GPU challenge, physics, fingerprint, signed receipts, spot re-runs). Only intervals that pass are charged; the rest are held for review.',
    demo: [{ to: '/platform/workloads', label: 'Workloads: open one for its verification report' }],
    tests: ['tests/test_verifier_eval.py', 'tests/test_platform_reexecution.py'],
    limit: 'Verifier rates use modelled telemetry. Hot (throttled) honest GPUs trip L1 57 % of the time; a near-identical weaker GPU is not caught yet. The two-GPU L6 check on real hardware is pending.',
    cites: ['Freivalds 1977', 'Zhang et al. 2024 (Proof of Sampling)', 'Jøsang & Ismail 2002 (Beta reputation)'] },
  { key: 'misuse', question: 'Is anyone misusing the credits?',
    how: 'The integrity scan looks for hoarding, self-dealing, credit rings, duplicate GPUs and price collusion. Collusion is found from behaviour (a learned automaton with a reward-and-punishment pattern), not from high prices alone. A person reviews every finding.',
    demo: [{ to: '/platform/integrity', label: 'Integrity findings' }, { to: '/campus/audit', label: 'Audit lab: learned automata' }],
    tests: ['tests/test_platform_integrity.py', 'tests/test_campus.py'],
    limit: 'The study has 16 simulated pricing agents; the pattern needs active probing and finds nothing from passive logs alone.',
    cites: ['Calvano et al., AER 2020', 'Angluin 1987 (L*)', 'Muškardin et al., ATVA 2021 (AALpy)'] },
];
const EXTRA = [
  { key: 'carbon', title: 'Energy and carbon', to: '/lab/carbon', label: 'Energy and carbon' },
  { key: 'scale', title: 'KAI and the embedded twin on simulated GPUs', to: '/platform/twin', label: 'Digital twin' },
  { key: 'real', title: 'Real GPU runs (Teammate A\'s GTX 1650)', to: '/platform/fleet', label: 'Whole fleet' },
  { key: 'calibration', title: 'Simulated GPUs calibrated to real ones', to: '/lab/calibration', label: 'Why these simulated numbers' },
];

function fmt(e: Entry) {
  const pct = e.unit === 'share' || e.unit.startsWith('share') || e.unit === 'relative change';
  const show = (v: number) => pct ? (v * 100).toFixed(Math.abs(v) < 0.01 ? 2 : 1) + ' %' : v.toLocaleString(undefined, { maximumFractionDigits: 4 });
  return { value: show(e.value), ci: e.ci95 ? show(e.ci95[0]) + ' to ' + show(e.ci95[1]) : null, pct };
}

function EntryRow({ e }: { e: Entry }) {
  const f = fmt(e);
  return <li className="rounded-lg border border-border bg-panel px-3 py-2">
    <div className="flex flex-wrap items-baseline gap-x-2 gap-y-1">
      <span className="min-w-0 flex-1 text-[13px] text-text-2">{e.claim}</span>
      <strong className="tabular-nums text-[15px] text-text">{f.value}</strong>
      {!f.pct && <span className="text-xs text-muted">{e.unit}</span>}
      <ProvenanceChip kind={e.provenance} />
    </div>
    <div className="mt-1 flex flex-wrap gap-x-3 text-xs text-muted">
      {f.ci && <span>95 % interval {f.ci}<Info text="The range the true value most likely lies in, from repeating the experiment with different random seeds (bootstrap). A wide range means the result depends a lot on chance." /></span>}
      {e.n !== null && <span>n = {e.n.toLocaleString()}</span>}
      <span className="break-all">source <code>{e.source}</code></span>
    </div>
    {e.note && <p className="mt-1 text-xs text-text-2">{e.note}</p>}
    <div className="mt-1"><Repro command={e.command} data={e.source + ' · sha256 ' + e.sha256.slice(0, 16) + '…'} /></div>
  </li>;
}

function verdictFor(key: string, entries: Entry[]) {
  const get = (id: string) => entries.find(e => e.id === id)?.value;
  if (key === 'billing') {
    const off = get('twin-fake-billing-unverified'), on = get('twin-fake-billing-verified'), cpu = get('verifier-cpu_only-adaptive-caught');
    if (off !== undefined && on !== undefined) return { tone: 'good' as const, text: `With verification, fake work took ${(on * 100).toFixed(2)} % of the billing instead of ${(off * 100).toFixed(1)} % (simulated cheaters, 5 seeds)${cpu !== undefined ? `; every CPU posing as a GPU was caught (${(cpu * 100).toFixed(0)} %)` : ''}. Open: throttled GPUs and near-identical GPU models.` };
  }
  if (key === 'misuse') {
    const ours = get('rq3-automaton_motif_active-f1'), base = get('rq3-markup_threshold-f1');
    if (ours !== undefined && base !== undefined) return { tone: 'good' as const, text: `The behaviour-pattern detector reached F1 ${ours.toFixed(3)} against ${base.toFixed(3)} for a simple price threshold, on the same simulated agents.` };
  }
  if (key === 'fair') {
    const change = get('twin-reclaim-inference-p95'), jain = get('twin-jain');
    if (change !== undefined) return { tone: 'mixed' as const, text: `Reclaiming lent GPUs changed the 95th-percentile inference wait by ${(change * 100).toFixed(0)} % on average across seeds (simulated GPUs, real trace); fairness stayed at ${jain?.toFixed(3) ?? 'n/a'}. Seeds vary a lot, so read the interval.` };
  }
  if (key === 'rules') return { tone: 'mixed' as const, text: 'Rule monitors are exact by construction and are tested clause by clause; the cost in waiting time is not measured yet.' };
  return null;
}

export function EvidencePage() {
  const { data, error } = useV2<Registry>('/results/registry');
  const entries = data?.entries ?? [];
  return <Page title="Four objectives and results" subtitle="Each objective: the question it answers, how PACT does it, a live demo, the numbers that back it and their limits.">
    <ArchiveReplay />
    {data?.slicing && <SliceStudy study={data.slicing} />}
    {data?.tariff_example && <details className="rounded-lg border border-border p-4">
      <summary>Work billing example · simulated, no wallet postings</summary>
      <p>120 requested rows at 0.10 credits each. Ten rejected and twenty missing. The provider receives 80% and the platform keeps the remainder.</p>
      <p>Reserved {data.tariff_example.held_mc/100000} credits · accepted {data.tariff_example.accepted} · released {data.tariff_example.released_mc/100000} credits.</p>
      <table><caption>Signed changes in credits</caption><thead><tr><th>Event</th><th>Buyer</th><th>Owner</th><th>Platform</th></tr></thead>
        <tbody>{data.tariff_example.journal.map(r => <tr key={r.kind}><td>{r.kind}</td><td>{r.project/100000}</td><td>{r.producer/100000}</td><td>{r.platform/100000}</td></tr>)}</tbody></table>
      <p>Refunded {data.tariff_example.refunded} rows. A repeated refund adds zero. Net cost {data.tariff_example.net_mc/100000} credits.</p>
    </details>}
    <Card className="p-4">
      <a className="font-semibold text-primary underline" href="/assets/physical-study.html" target="_blank" rel="noopener noreferrer">Open the GPU field report and billing tables (new tab)</a>
      <p className="text-sm text-muted">17 December 2026 snapshot · Physical jobs, scheduler replays and simulated studies are shown separately. Compare execution, signed evidence and credits.</p>
    </Card>
    {error && <p className="error" role="alert">{message(error)}</p>}
    {data?.missing.length ? <Verdict tone="bad">Some result files could not be read: {data.missing.map(m => m.source).join(', ')}. Their numbers are left out rather than shown stale.</Verdict> : null}
    <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-4">{OBJECTIVES.map((o, i) =>
      <Card key={o.key} className="p-4">
        <span className="text-[11px] font-semibold uppercase tracking-[.07em] text-primary">Objective {i + 1}</span>
        <strong className="mt-1 block text-[14px]">{data?.objectives[o.key] ?? o.key}</strong>
        <p className="mt-1 text-[12.5px] text-muted">{o.question}</p>
        <p className="mt-2 flex items-center gap-1 text-xs text-text-2"><CheckCircle2 size={13} className="text-success" />{entries.filter(e => e.objective === o.key).length} numbers · {o.tests.length} test files</p>
      </Card>)}</div>

    {OBJECTIVES.map((o, i) => {
      const mine = entries.filter(e => e.objective === o.key);
      const verdict = verdictFor(o.key, entries);
      return <Panel key={o.key} title={`${i + 1}. ${data?.objectives[o.key] ?? o.key}`} subtitle={o.question} help="Objective evidence">
        <div className="grid gap-4 lg:grid-cols-[1fr_1.3fr]">
          <div className="space-y-3 text-[13px]">
            <p><strong className="text-text">How PACT does it: </strong>{o.how}</p>
            {verdict && <Verdict tone={verdict.tone}>{verdict.text}</Verdict>}
            <div className="space-y-2">{o.demo.map(d => <NextStep key={d.to} to={d.to} label={d.label} why="See it working live, with the preloaded demo data." />)}</div>
            <p className="flex flex-wrap items-center gap-1.5 text-xs text-muted"><FileCheck2 size={13} />Proved by {o.tests.map(t => <code key={t}>{t}</code>)}</p>
            <p className="rounded-lg border border-[var(--warning-line)] bg-warning-soft px-3 py-2 text-[12.5px] text-text"><strong>Honest limit: </strong>{o.limit}</p>
            <p className="flex flex-wrap gap-2">{o.cites.map(c => <Cite key={c}>{c}</Cite>)}</p>
          </div>
          <ul className="space-y-2">{mine.length ? mine.map(e => <EntryRow key={e.id} e={e} />) : <li className="text-[13px] text-muted">No registered numbers yet; this objective is shown by the live demo and its tests.</li>}</ul>
        </div>
      </Panel>;
    })}

    {EXTRA.map(x => {
      const mine = entries.filter(e => e.objective === x.key);
      return <Panel key={x.key} title={x.title} help="Supporting evidence"
        action={<a className="button secondary" href={'#' + x.to}>{x.label}<ExternalLink size={14} /></a>}>
        {x.key === 'scale' && <details className="mb-3 text-sm"><summary>How to read the matched replay</summary>
          <p>The two KAI runs and the twin use the same OpenB demand and topology. The twin releases evicted capacity immediately.
          KAI includes controller and cleanup delays. Wait percentiles exclude jobs without a start. Compare completion counts alongside waits.</p>
          <p>Allocation tracks reserved capacity. These jobs ran on simulated GPUs. Per-device placement agreement needs new binding logs.</p>
        </details>}
        <ul className="grid gap-2 lg:grid-cols-2">{mine.map(e => <EntryRow key={e.id} e={e} />)}</ul>
      </Panel>;
    })}
  </Page>;
}
