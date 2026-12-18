// Contract-grounded agreements (/api/v2/offers, /api/v2/agreements): GPU owners publish offers, projects write a
// plain-English service agreement, every sentence is compiled into a clause tied to its words (or rejected, never
// guessed), the producer accepts it into a grant, and a clause-by-clause audit explains what was kept or broken.
import { useEffect, useState, type FormEvent, type ReactNode } from 'react';
import { date, Empty, Notice, num, Page, Panel, Status } from './shared';
import { Button, Card } from './ui';
import { Badge } from './ui/kit';
import { cn } from './lib/cn';
import { act, READ_ALL, send, useV2, type Me } from './v2';

type Offer = { id: string; producer: string | null; producer_member_id: string; pool: string; profile: string; max_count: number; rate_credits_hour: number;
  available_from: number; available_until: number; terms: string; status: string; gpus: number; price_changes: number;
  rules?: { max_hours: number | null; max_gpus: number | null; understood: string[] }; booked?: { project: string | null; count: number; starts_at: number; ends_at: number }[] };
type Clause = { id: string; engine: string; kind: string; text: string; start: number; end: number; enforced_by: string; value?: unknown;
  params?: Record<string, unknown>; ltlf?: string };
type Rejected = { text: string; start: number | null; end: number | null; reason: string };
type Check = { clause: string | null; ok: boolean; warning: boolean; message: string };
type Terms = { pool: string; profile: string; count: number; rate_cents_hour: number; starts_at: number; ends_at: number; hours: number; budget_cents: number | null; expected_cents: number };
type Preview = { clauses: Clause[]; rejected: Rejected[]; checks: Check[]; terms: Terms; ok: boolean };
type Row = { id: string; offer_id: string; project: string | null; consumer: string | null; producer: string | null; state: string; state_label: string;
  grant_id: string | null; terms: Terms; terms_digest: string; clauses: number | Clause[]; verdict: string | null; protocol_ok: boolean; created_at: number };
type Finding = { clause: string; text: string; kind: string; enforced_by: string; status: string; observed: unknown; expected: unknown; note: string; evidence: string[] };
type Audit = { verdict: string; findings: Finding[]; explanation: string[]; verified_share: number | null; workloads: number };
type Detail = Row & { source: string; clauses: Clause[]; trace: { kind: string; at: number; details: Record<string, unknown> }[];
  protocol: { ok: boolean; errors: string[]; state: string; stored_state: string; steps: { event: string; from: string; to: string; errors: string[] }[] }; findings: Audit | null };
type Pricing = { pool: string; producer: string | null; status: string; states: string[]; transitions: { from: string; to: string; action: string; count: number }[];
  heldout_accuracy: number | null; motifs: unknown[]; exposures: number; matched_controls: number; summary: string; price_changes: number };

const EXAMPLE = 'Jobs must use 1 GPU. Jobs require at least 4 GiB VRAM. Maximum rate is 3 credits per GPU-hour. Total charge must not exceed 5 compute credits. '
  + 'Jobs must finish within 2 hours. No training workloads may start between 9am and 11am.';
const ENFORCED: Record<string, string> = { grant: 'grant size', offer: 'checked against the offer', budget: 'admission budget cap', shield: 'shield monitor',
  audit: 'compliance audit', recorded: 'recorded only' };
const STATUS_TONE: Record<string, 'green' | 'red' | 'gold' | 'slate'> = { kept: 'green', broken: 'red', not_yet: 'gold', not_evaluable: 'slate' };
const PRODUCERS = ['admin', 'producer'];

function Field({ label, children, hint }: { label: string; children: ReactNode; hint?: string }) {
  return <label>{label}{children}{hint && <small className="muted">{hint}</small>}</label>;
}

/** The agreement text with each compiled clause and each rejected sentence marked where it occurs. */
export function marks(source: string, clauses: Clause[], rejected: Rejected[]) {
  const spans = [...clauses.map(c => ({ start: c.start, end: c.end, label: c.id, ok: true })),
    ...rejected.filter(r => r.start != null && r.end != null).map(r => ({ start: r.start as number, end: r.end as number, label: '✕', ok: false }))]
    .sort((a, b) => a.start - b.start);
  const out: { text: string; label?: string; ok?: boolean }[] = [];
  let at = 0;
  for (const s of spans) {
    if (s.start < at) continue;
    if (s.start > at) out.push({ text: source.slice(at, s.start) });
    out.push({ text: source.slice(s.start, s.end), label: s.label, ok: s.ok });
    at = s.end;
  }
  if (at < source.length) out.push({ text: source.slice(at) });
  return out;
}

function Marked({ source, clauses, rejected }: { source: string; clauses: Clause[]; rejected: Rejected[] }) {
  return <p className="rounded-xl border border-border bg-panel-2 p-3 text-[13px] leading-7">{marks(source, clauses, rejected).map((m, i) => m.label
    ? <mark key={i} className={cn('rounded px-1', m.ok ? 'bg-success-soft text-text' : 'bg-danger-soft text-text')}><sup className="mr-0.5 font-semibold">{m.label}</sup>{m.text}</mark>
    : <span key={i}>{m.text}</span>)}</p>;
}

function compiled(c: Clause) {
  if (c.ltlf) return <code className="text-[11.5px]">{c.ltlf}</code>;
  return <span>{c.kind} = {String(c.value)}</span>;
}

export function AgreementsPage({ role }: { role: string }) {
  const { data: me } = useV2<Me>('/me');
  const { data: offers, refresh: refreshOffers } = useV2<Offer[]>('/offers', 15000);
  const { data: rows, refresh: refreshRows } = useV2<Row[]>('/agreements', 10000);
  const [selected, setSelected] = useState<string | null>(null);
  const reload = () => { void refreshOffers(); void refreshRows(); };
  const producer = PRODUCERS.includes(role);
  return <Page title="Contract agreements" subtitle="GPU owners offer capacity at a price; projects write what they need in plain English. Every sentence becomes a checkable clause tied to its words, the owner accepts it into a grant, and an audit explains what was kept.">
    <div className="content-grid">
      <Panel title="GPU offers" subtitle="Open offers from GPU owners. A price change applies to new agreements only; accepted ones keep the price they pinned.">
        {!offers ? <p className="muted">Loading…</p> : !offers.length ? <Empty title="No offers yet">{producer ? 'Offer one of your pools with the form.' : 'None in your organisation. Offers are shared inside the organisation that owns the GPUs (GPU Operations Lab: sign in as priya, asha or ravi to use them). A buyer from another organisation, such as demo-consumer, books GPU time on Lab → GPU exchange.'}</Empty> :
          <div className="stack">{offers.map(o => <Card key={o.id} className="p-3">
            <div className="flex flex-wrap items-center justify-between gap-2"><div><strong className="text-[13px]">{o.max_count} × {o.profile} in {o.pool}</strong>
              <span className="muted"> · {num(o.rate_credits_hour, 2)} credits per GPU-hour · by {o.producer ?? 'unknown'}</span></div><Status value={o.status} /></div>
            <small className="muted">{o.gpus} GPU(s) · until {date(o.available_until)} · {o.price_changes} price(s) set{o.terms ? ` · ${o.terms}` : ''}</small>
            {(o.rules?.max_hours != null || o.rules?.max_gpus != null) && <small>Owner's rules: {[o.rules?.max_hours != null && `at most ${o.rules.max_hours} h per booking`, o.rules?.max_gpus != null && `at most ${o.rules.max_gpus} GPU(s) per booking`].filter(Boolean).join(', ')}</small>}
            <small>{o.booked?.length ? `Booked: ${o.booked.map(b => `${b.count} GPU(s) by ${b.project ?? 'a project'} until ${date(b.ends_at)}`).join('; ')}. ${Math.max(0, o.max_count - o.booked.reduce((s, b) => s + b.count, 0))} of ${o.max_count} free now.` : `Free: all ${o.max_count} GPU(s). One booking at a time per GPU.`}</small>
            {o.status === 'open' && (role === 'admin' || o.producer_member_id === me?.id) && <div className="button-row mt-2">
              <Button size="sm" variant="outline" onClick={() => { const v = window.prompt('New price in credits per GPU-hour?', String(o.rate_credits_hour)); if (v) void act('Price changed', () => send('POST', `/offers/${o.id}/price`, { rate_credits_hour: Number(v) }), reload); }}>Change price</Button>
              <Button size="sm" variant="danger" onClick={() => void act('Offer withdrawn', () => send('POST', `/offers/${o.id}/withdraw`), reload)}>Withdraw</Button></div>}
          </Card>)}</div>}
      </Panel>
      {producer ? <OfferForm onDone={reload} me={me ?? null} /> : <Composer offers={(offers ?? []).filter(o => o.status === 'open')} me={me ?? null} onDone={id => { reload(); setSelected(id); }} />}
    </div>
    {producer && <Composer offers={(offers ?? []).filter(o => o.status === 'open')} me={me ?? null} onDone={id => { reload(); setSelected(id); }} />}
    <Panel title="Your agreements" subtitle="Each follows the agreement protocol: drafted, compiled, accepted, active, then completed or breached.">
      {!rows ? <p className="muted">Loading…</p> : !rows.length ? <Empty title="No agreements yet" /> :
        <div className="table-wrap"><table><thead><tr><th>Project</th><th>Offer</th><th>State</th><th>Window</th><th className="!text-right">Price</th><th>Protocol</th><th /></tr></thead>
          <tbody>{rows.map(r => <tr key={r.id} className={cn(selected === r.id && 'bg-panel-2')}>
            <td><strong className="text-[13px]">{r.project}</strong><small>{r.consumer} → {r.producer}</small></td>
            <td><small>{r.terms.count} × {r.terms.profile} in {r.terms.pool}</small></td>
            <td><Status value={r.state} />{r.verdict && <small>{r.verdict}</small>}</td>
            <td><small>{date(r.terms.starts_at)} → {date(r.terms.ends_at)}</small></td>
            <td className="text-right tabular-nums">{num(r.terms.rate_cents_hour / 100, 2)}</td>
            <td>{r.protocol_ok ? <Badge tone="green">trace ok</Badge> : <Badge tone="red">trace error</Badge>}</td>
            <td><Button size="sm" variant="outline" onClick={() => setSelected(r.id)}>Open</Button></td></tr>)}</tbody></table></div>}
    </Panel>
    {selected && <AgreementDetail key={selected} id={selected} role={role} me={me ?? null} onChange={reload} />}
    {READ_ALL.includes(role) && <PricingPanel />}
  </Page>;
}

function OfferForm({ onDone, me }: { onDone: () => void; me: Me | null }) {
  const pools = [...new Set((me?.nodes ?? []).map(n => n.pool).filter(Boolean))] as string[];
  const [form, setForm] = useState({ pool: '', profile: 'whole', max_count: 1, rate_credits_hour: 1.5, hours: 72,
    terms: 'Spare time on a lab GPU; the owner can take it back when needed. All workloads must finish within 4 hours. Jobs must use 1 GPU.' });
  useEffect(() => { if (pools.length && !form.pool) setForm(f => ({ ...f, pool: pools[0] })); }, [pools.join(), form.pool]);
  async function submit(event: FormEvent) {
    event.preventDefault();
    await act('Offer published', () => send('POST', '/offers', form), onDone);
  }
  return <Panel title="Offer GPUs" subtitle="Offer a pool whose machines are all yours, at a price per GPU-hour, for a time window.">
    <form className="stack" onSubmit={submit}>
      <div className="grid grid-cols-3 gap-2">
        <Field label="Pool" hint="The pool your own machines are in.">{pools.length
          ? <select required value={form.pool} onChange={e => setForm({ ...form, pool: e.target.value })}>{pools.map(p => <option key={p}>{p}</option>)}</select>
          : <input required value={form.pool} placeholder="campus" onChange={e => setForm({ ...form, pool: e.target.value })} />}</Field>
        <Field label="Share"><select value={form.profile} onChange={e => setForm({ ...form, profile: e.target.value })}>{['whole', 'fraction-0.5', 'fraction-0.25'].map(p => <option key={p}>{p}</option>)}</select></Field>
        <Field label="Up to"><input type="number" min={1} max={64} value={form.max_count} onChange={e => setForm({ ...form, max_count: Number(e.target.value) })} /></Field>
      </div>
      <div className="grid grid-cols-2 gap-2">
        <Field label="Credits per GPU-hour"><input type="number" min={0.01} step={0.01} value={form.rate_credits_hour} onChange={e => setForm({ ...form, rate_credits_hour: Number(e.target.value) })} /></Field>
        <Field label="Available for (hours)"><input type="number" min={1} max={4320} value={form.hours} onChange={e => setForm({ ...form, hours: Number(e.target.value) })} /></Field>
      </div>
      <Field label="Terms and rules" hint='Shown with the offer. "All workloads must finish within N hours." and "Jobs must use N GPU." become limits on every booking.'><input value={form.terms} maxLength={400} onChange={e => setForm({ ...form, terms: e.target.value })} /></Field>
      {!pools.length && <Notice>You have no machines yet: connect a GPU on My GPUs first. Admins can type an existing pool name such as campus.</Notice>}
      <Button type="submit" variant="primary" disabled={!form.pool}>Publish offer</Button>
    </form>
  </Panel>;
}

function Composer({ offers, me, onDone }: { offers: Offer[]; me: Me | null; onDone: (id: string) => void }) {
  const projects = (me?.projects ?? []).filter(p => p.role === 'lead' || p.role === 'member' || me?.role === 'admin');
  const [form, setForm] = useState({ offer_id: '', project_id: '', hours: 4, text: EXAMPLE });
  const [preview, setPreview] = useState<Preview | null>(null);
  const [sending, setSending] = useState(false);
  const edit = (change: Partial<typeof form>) => { setForm(f => ({ ...f, ...change })); setPreview(null); };  // a new check is needed
  useEffect(() => { if (offers.length && !form.offer_id) setForm(f => ({ ...f, offer_id: offers[0].id })); }, [offers, form.offer_id]);
  useEffect(() => { if (projects.length && !form.project_id) setForm(f => ({ ...f, project_id: projects[0].id })); }, [projects, form.project_id]);
  async function check() {
    await act('Agreement compiled', async () => setPreview(await send<Preview>('POST', '/agreements/compile', form)));
  }
  async function propose(event: FormEvent) {
    event.preventDefault();
    if (sending) return;  // one proposal per click: a second click while sending would propose twice
    setSending(true);
    try { await act('Agreement sent to the GPU owner', async () => { onDone((await send<Row>('POST', '/agreements', form)).id); setPreview(null); }); }
    finally { setSending(false); }
  }
  return <Panel title="Write an agreement" subtitle="Write what your project needs, one requirement per sentence. Check it first: each sentence is compiled or rejected with a reason.">
    {!offers.length ? <Empty title="No open offers">An agreement is written against a GPU owner's offer in your organisation. Offers are shared inside the organisation that owns the GPUs (GPU Operations Lab: priya, asha, ravi). A buyer from another organisation, such as demo-consumer, books on Lab → GPU exchange.</Empty> :
      !projects.length ? <Empty title="You are not in a project">Agreements are written by a project's members. Sign in as a researcher (for example asha or sashank), or ask an administrator to add you to a project on People and access.</Empty> :
      <form className="stack" onSubmit={propose}>
        <div className="grid grid-cols-3 gap-2">
          <Field label="Offer"><select value={form.offer_id} onChange={e => edit({ offer_id: e.target.value })}>{offers.map(o => <option key={o.id} value={o.id}>{o.pool} · {num(o.rate_credits_hour, 2)}/GPU-h · {o.producer}</option>)}</select></Field>
          <Field label="Project"><select required value={form.project_id} onChange={e => edit({ project_id: e.target.value })}>{projects.map(p => <option key={p.id} value={p.id}>{p.name}</option>)}</select></Field>
          <Field label="Hours"><input type="number" min={0.25} step={0.25} max={4320} value={form.hours} onChange={e => edit({ hours: Number(e.target.value) })} /></Field>
        </div>
        <Field label="Agreement text"><textarea rows={4} value={form.text} onChange={e => edit({ text: e.target.value })} /></Field>
        <div className="button-row"><Button variant="outline" onClick={() => void check()}>Check clauses</Button><Button type="submit" variant="primary" disabled={!preview?.ok || sending}>{sending ? 'Sending…' : 'Propose to the owner'}</Button></div>
        {preview && <ClausePreview source={form.text} preview={preview} />}
      </form>}
  </Panel>;
}

function ClausePreview({ source, preview }: { source: string; preview: Preview }) {
  return <div className="stack">
    <Marked source={source} clauses={preview.clauses} rejected={preview.rejected} />
    {preview.rejected.length > 0 && <Notice>{preview.rejected.length} sentence(s) did not compile and nothing was guessed: {preview.rejected.map(r => `"${r.text}" (${r.reason})`).join(' ')}</Notice>}
    <ClauseTable clauses={preview.clauses} />
    <ul className="text-[12.5px]">{preview.checks.map((c, i) => <li key={i} className={c.ok ? (c.warning ? 'text-warning' : 'text-success') : 'text-danger'}>{c.ok ? (c.warning ? '!' : '✓') : '✕'} {c.clause ? `${c.clause}: ` : ''}{c.message}</li>)}</ul>
  </div>;
}

function ClauseTable({ clauses }: { clauses: Clause[] }) {
  return <div className="table-wrap"><table><thead><tr><th>Clause</th><th>Sentence</th><th>Compiles to</th><th>Enforced by</th></tr></thead>
    <tbody>{clauses.map(c => <tr key={c.id}><td><strong>{c.id}</strong><small>{c.engine === 'shield' ? 'shield grammar' : 'contract grammar'}</small></td><td>{c.text}</td>
      <td>{compiled(c)}</td><td><small>{ENFORCED[c.enforced_by] ?? c.enforced_by}</small></td></tr>)}</tbody></table></div>;
}

function AgreementDetail({ id, role, me, onChange }: { id: string; role: string; me: Me | null; onChange: () => void }) {
  const { data, refresh } = useV2<Detail>(`/agreements/${id}`, 10000);
  const { data: audit, refresh: refreshAudit } = useV2<Audit>(`/agreements/${id}/audit`, 15000);
  if (!data) return <Panel title="Agreement protocol"><p className="muted">Loading…</p></Panel>;
  const after = () => { void refresh(); void refreshAudit(); onChange(); };
  const producerSide = role === 'admin' || data.producer === me?.username;
  return <div className="content-grid">
    <Panel title="Agreement protocol" subtitle={`${data.state_label}. The trace below is replayed by an independent checker against the protocol automaton and the pinned terms.`}>
      <Marked source={data.source} clauses={data.clauses} rejected={[]} />
      <ClauseTable clauses={data.clauses} />
      <ol className="mt-2 text-[12.5px]">{data.protocol.steps.map((s, i) => <li key={i}><strong>{s.event}</strong> <span className="muted">{s.from} → {s.to}</span>
        {s.errors.length > 0 && <span className="text-danger"> {s.errors.join(', ')}</span>}</li>)}</ol>
      <small className="muted">Terms digest {data.terms_digest.slice(0, 16)}… · {data.protocol.ok && data.protocol.state === data.state ? 'trace replays to the stored state' : 'TRACE DOES NOT MATCH: ' + data.protocol.errors.join('; ')}</small>
      <div className="button-row mt-2">
        {data.state === 'compiled' && producerSide && <>
          <Button size="sm" variant="primary" onClick={() => void act('Agreement accepted: grant created', () => send('POST', `/agreements/${id}/accept`), after)}>Accept</Button>
          <Button size="sm" variant="outline" onClick={() => { const r = window.prompt('Reason for declining?', ''); if (r !== null) void act('Agreement declined', () => send('POST', `/agreements/${id}/decline`, { reason: r }), after); }}>Decline</Button></>}
        {['compiled', 'accepted', 'active'].includes(data.state) && <Button size="sm" variant="danger" onClick={() => { const r = window.prompt('Reason for cancelling?', ''); if (r !== null) void act('Agreement cancelled', () => send('POST', `/agreements/${id}/cancel`, { reason: r }), after); }}>Cancel</Button>}
      </div>
    </Panel>
    <Panel title="Clause compliance" subtitle="Each clause checked against what actually ran on the agreement's grant, explained in the agreement's own words.">
      {!audit ? <p className="muted">Loading…</p> : <div className="stack">
        <p><Badge tone={audit.verdict === 'breached' ? 'red' : audit.verdict === 'compliant' ? 'green' : 'gold'}>{audit.verdict}</Badge>
          <span className="muted"> · {audit.workloads} workload(s){audit.verified_share != null ? ` · ${num(audit.verified_share * 100, 1)}% of metered time verified` : ''}</span></p>
        <div className="table-wrap"><table><thead><tr><th>Clause</th><th>Status</th><th>Observed</th><th>Agreed</th></tr></thead>
          <tbody>{audit.findings.map(f => <tr key={f.clause}><td><strong>{f.clause}</strong><small>{f.text}</small></td><td><Badge tone={STATUS_TONE[f.status] ?? 'slate'}>{f.status.replace('_', ' ')}</Badge></td>
            <td><small>{f.observed == null ? '—' : JSON.stringify(f.observed)}</small></td><td><small>{JSON.stringify(f.expected)}</small></td></tr>)}</tbody></table></div>
        <ul className="text-[12.5px] text-muted">{audit.explanation.map((line, i) => <li key={i}>{line}</li>)}</ul>
      </div>}
    </Panel>
  </div>;
}

function PricingPanel() {
  const { data } = useV2<{ producers: Pricing[] }>('/offers/pricing-audit', 60000);
  return <Panel title="Pricing automata" subtitle="Each GPU owner's pricing behaviour learned as a small state machine from their price changes. 'review' means repeated cuts right after a rival's undercut, followed by a raise: a tacit price-signalling pattern.">
    {!data ? <p className="muted">Loading…</p> : !data.producers.length ? <Empty title="No price history yet" /> :
      <div className="table-wrap"><table><thead><tr><th>Owner</th><th>Pool</th><th>Status</th><th>Learned states</th><th className="!text-right">Held-out accuracy</th><th>Summary</th></tr></thead>
        <tbody>{data.producers.map(p => <tr key={p.pool + p.producer}><td>{p.producer}</td><td>{p.pool}</td><td><Status value={p.status} /></td>
          <td><small>{p.states.join(', ')}</small></td><td className="text-right tabular-nums">{p.heldout_accuracy == null ? '—' : num(p.heldout_accuracy * 100, 0) + '%'}</td>
          <td><small>{p.summary} ({p.exposures} undercuts seen, {p.price_changes} price changes)</small></td></tr>)}</tbody></table></div>}
  </Panel>;
}
