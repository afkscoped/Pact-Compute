// Checks and studies: rule traces, what each verification layer adds, the five questions and the sharing tests (/api/v2/lab).
import { useState, type ReactNode } from 'react';
import { Notice, Page, Panel, Status, TableScroll } from './shared';
import { act, send, useV2 } from './v2';

type Rate = { count?: number; of?: number; value?: number; ci95?: number[] | null };
type Question = { id: string; question: string; status: string; provenance: string; answer: string; pending: string; metrics: ({ name: string } & Rate)[] };
type Judged = { detected: Required<Pick<Rate, 'count' | 'of'>>; false_flags: Required<Pick<Rate, 'count' | 'of'>> };
type LayerStudy = { all: Judged; single: Record<string, Judged>; without: Record<string, Judged>; provenance: string; limits: string[]; appeal: { steps: { step: string; detail: string }[]; reputation_ledger: { entry: number; event: string; before: number[]; after: number[]; reputation: number }[] } };
type Decision = { verdict: string; message: string; consistent: boolean | null; repair: { field: string; to: string | number; works: boolean; by: string } | null };
type Edge = { from: string; event: string; to: string; guard: string; evidence: string; kind: string };
type RuleCase = { title: string; source: string; ltlf: string; automaton: { rows: Edge[]; abstraction: string | null }; cases: (Decision & { name: string })[] };
type Trace = { segments: { text: string; supported: boolean; reason?: string; slots?: { name: string; text: string }[] }[]; conflicts: { message: string }[] };
type Sharing = { modes: { modes: { mode: string; finished: number; mean_wait_s: number; mean_time_to_result_s: number; switch_s: number }[]; assumed: string; lesson: string }; limits: string[];
  hybrid: { passed: boolean; frozen_at: number; predicted_during_outage: number; rule: string }; stream: { matches_server: boolean; before: { missing: number[]; repeated: number }; live_route: string };
  bill: { passed: boolean; board_energy_j: number; charged_mc: number; energy_note: string }; admission: { cases: { name: string; allowed: boolean; decided_by: { message: string } | null; alternative: { text: string } | null }[] } };
type Misuse = { correct: number; of: number; cases: { name: string; opened: boolean; should_open_review: boolean; reason: string; counterevidence: string | null }[] };
export type Cards = { cards: { layer: string; name: string; status: string; status_text: string; observed: string; threshold: string; samples: number | null; evidence_age_s: number | null; next_action: string; cannot_show: string }[]; overall: { text: string }; note: string };

const figure = (m: Rate) => (m.of != null ? `${m.count} of ${m.of}` : String(m.value)) + (m.ci95 ? ` (95% interval ${m.ci95[0]} to ${m.ci95[1]})` : '');
function Table({ label, head, rows }: { label: string; head: string[]; rows: ReactNode[][] }) {
  return <TableScroll label={label}><table><caption>{label}</caption><thead><tr>{head.map(h => <th key={h}>{h}</th>)}</tr></thead>
    <tbody>{rows.map((r, i) => <tr key={i}>{r.map((c, k) => <td key={k}>{c}</td>)}</tr>)}</tbody></table></TableScroll>;
}

export function LayerCards({ id }: { id: string }) {
  const { data, error } = useV2<Cards>('/lab/layers/' + id, 10000, ['workload', 'meter']);
  if (error) return <Notice>{error.message}</Notice>;
  if (!data) return <p className="muted">Loading…</p>;
  return <Panel title="Six checks, one by one" subtitle={data.overall.text}>
    <Table label="Verification layers of this job" head={['Check', 'Result', 'What was seen', 'Limit', 'Samples', 'Age', 'Next step']} rows={data.cards.map(c => [`${c.layer} ${c.name}`, c.status_text, <>{c.observed}<br /><small>Cannot show {c.cannot_show}.</small></>, c.threshold, c.samples ?? 'Unknown',
      c.evidence_age_s == null ? 'Unknown' : Math.round(c.evidence_age_s / 60) + ' min', c.next_action])} />
    <p className="muted">{data.note}</p>
  </Panel>;
}

export default function Checks() {
  const { data: q, error } = useV2<{ questions: Question[] }>('/lab/studies/questions');
  const { data: layers } = useV2<LayerStudy>('/lab/layers/study');
  const { data: rules } = useV2<{ decisions: RuleCase[] }>('/lab/rules/scenarios');
  const { data: share } = useV2<Sharing>('/lab/studies/sharing');
  const { data: misuse } = useV2<Misuse>('/lab/studies/misuse');
  return <Page title="Checks and studies" subtitle="Simulated or replayed data. Nothing here runs on a GPU or changes a balance.">
    <div className="space-y-4">
      {error && <Notice>{error.message}</Notice>}
      <Panel title="Five research questions">{!q ? <p className="muted">Calculating…</p> : q.questions.map(x => <details key={x.id} className="rounded-lg border border-border p-3"><summary><strong>{x.id}</strong> {x.question} <Status value={x.status} /></summary>
        <p>{x.answer}</p><ul>{x.metrics.map(m => <li key={m.name}>{m.name}: {figure(m)}</li>)}</ul><p><strong>Still missing:</strong> {x.pending}</p><p className="muted">Data: {x.provenance}</p></details>)}</Panel>
      <Panel title="Try a rule"><TryRule /></Panel>
      <Panel title="Rules, step by step">{rules?.decisions.map(d => <details key={d.source} className="rounded-lg border border-border p-3"><summary>{d.title}: {d.source}</summary><p><code>{d.ltlf}</code></p>
        <Table label="Decisions" head={['Case', 'Result', 'Why', 'What would change it']} rows={d.cases.map(c => [c.name, c.verdict, c.message, c.repair ? `${c.repair.field} = ${c.repair.to}. Decided by: ${c.repair.by}.` : ''])} />
        <Table label="State machine" head={['From', 'Event', 'To', 'Condition', 'Evidence']} rows={d.automaton.rows.map(r => [r.from, r.event, `${r.to} (${r.kind})`, r.guard, r.evidence])} />{d.automaton.abstraction && <p className="muted">{d.automaton.abstraction}</p>}</details>)}</Panel>
      <Panel title="What each check adds">{layers && <>
        <Table label="Modelled cheating cases and honest GPUs" head={['Layer', 'Caught alone', 'Caught without it', 'False flags alone']} rows={[...Object.keys(layers.single).map(l => [l, `${layers.single[l].detected.count} of ${layers.single[l].detected.of}`, `${layers.without[l].detected.count} of ${layers.without[l].detected.of}`, `${layers.single[l].false_flags.count} of ${layers.single[l].false_flags.of}`]),
          ['All six', `${layers.all.detected.count} of ${layers.all.detected.of}`, '', `${layers.all.false_flags.count} of ${layers.all.false_flags.of}`]]} />
        <ul>{layers.limits.map(l => <li key={l}>{l}</li>)}</ul>
        <h3>Example of an appeal</h3><ol>{layers.appeal.steps.map(s => <li key={s.step}><strong>{s.step}.</strong> {s.detail}</li>)}</ol>
        <Table label="Reputation entries" head={['Entry', 'Event', 'Before', 'After', 'Reputation']} rows={layers.appeal.reputation_ledger.map(e => [e.entry, e.event, e.before.join(' / '), e.after.join(' / '), e.reputation])} /></>}</Panel>
      <Panel title="Misuse and its innocent twin" subtitle={misuse ? `${misuse.correct} of ${misuse.of} labelled examples judged correctly.` : undefined}>{misuse && <Table label="Labelled examples" head={['Example', 'Review opened', 'Reason', 'Evidence against']} rows={misuse.cases.map(c => [c.name, c.opened ? 'Yes' : 'No', c.reason, c.counterevidence ?? ''])} />}</Panel>
      <Panel title="Sharing one GPU">{share && <>
        <Table label="Ways to share one simulated card" head={['Mode', 'Jobs finished', 'Mean wait (s)', 'Mean time to result (s)', 'Switching (s)']} rows={share.modes.modes.map(m => [m.mode, m.finished, m.mean_wait_s, m.mean_time_to_result_s, m.switch_s])} />
        <p>{share.modes.lesson} <span className="muted">{share.modes.assumed}</span></p>
        <Table label="Requests next to a running half-card job" head={['Request', 'Result', 'Why', 'What would fit']} rows={share.admission.cases.map(c => [c.name, c.allowed ? 'Fits' : 'Refused', c.decided_by?.message ?? '', c.alternative?.text ?? ''])} />
        <ul><li>Worker lost mid-batch: accepted rows stayed at {share.hybrid.frozen_at} while the prediction grew by {share.hybrid.predicted_during_outage}. {share.hybrid.rule}</li>
          <li>Damaged stream: {share.stream.before.missing.length} missing and {share.stream.before.repeated} repeated samples were found. {share.stream.live_route}</li>
          <li>Shared bill: {share.bill.charged_mc} millicents charged once, {share.bill.board_energy_j} J in total. {share.bill.energy_note}</li>{share.limits.map(l => <li key={l}>{l}</li>)}</ul></>}</Panel>
    </div>
  </Page>;
}

function TryRule() {
  const [source, setSource] = useState('no new work on GPUs hotter than 80 C. Students should be nice');
  const [trace, setTrace] = useState<Trace | null>(null);
  return <>
    <label>Rule text<textarea rows={2} maxLength={2000} value={source} onChange={e => { setSource(e.target.value); setTrace(null); }} /></label>
    <button className="button" disabled={!source.trim()} onClick={() => void act('Rule read.', async () => setTrace(await send<Trace>('POST', '/lab/rules/trace', { source })))}>Read the rule</button>
    {trace && <ul aria-live="polite">{trace.segments.map((s, i) => <li key={i}><strong>{s.text}</strong>: {s.supported ? (s.slots ?? []).map(x => `${x.name} = ${x.text}`).join(', ') : `not supported. ${s.reason}`}</li>)}{trace.conflicts.map(c => <li key={c.message}>{c.message}</li>)}</ul>}
  </>;
}
