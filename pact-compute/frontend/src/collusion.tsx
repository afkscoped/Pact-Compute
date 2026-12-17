// Live collusion watch (Lab): a seeded market streams prices hour by hour while an online detector learns each
// producer's strategy as an automaton, probes it, and compares itself with two price-only baselines.
import { useEffect, useMemo, useRef, useState } from 'react';
import { CartesianGrid, Legend, Line, LineChart, ReferenceArea, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { CircleCheck, CircleDashed, CircleX, Pause, Play, RotateCcw, ShieldAlert, ShieldCheck, Siren } from 'lucide-react';
import { Empty, Loading, message, Notice, Page, Panel } from './shared';
import { Info, OriginBadge, Term, Th } from './help/kit';
import { Badge } from './ui/kit';
import { Formula, Glossary, ProvenanceChip, Repro } from './help/xai';
import { READ_ALL, send, useV2 } from './v2';
import { baselineWhy, CASTS, falseAlarms, layout, STRATEGIES, verdictSteps, type Detector, type Row, type WatchView } from './collusion-explain';

const COLORS = ['var(--danger)', 'var(--warning)', 'var(--primary)'];
const tooltip = { background: 'var(--panel-2)', border: '1px solid var(--border-strong)', borderRadius: 10, color: 'var(--text)' };
const SPEEDS: [number, string][] = [[1, '1 h'], [3, '3 h'], [8, '8 h'], [24, '1 day']];
const WINDOW = 168;

function Segmented<T extends string | number>({ value, options, onChange, label }: { value: T; options: [T, string][]; onChange: (value: T) => void; label: string }) {
  return <div className="seg" role="group" aria-label={label}>{options.map(([key, text]) =>
    <button key={String(key)} type="button" aria-pressed={value === key} onClick={() => onChange(key)}>{text}</button>)}</div>;
}

export function CollusionWatch({ role }: { role: string }) {
  const [source, setSource] = useState<'simulated' | 'offers'>('simulated');
  return <Page title="Live collusion watch" subtitle="Prices arrive hour by hour; the detector learns each producer's strategy as an automaton, probes it with a price cut, and raises an alert only when a pair punishes each other's cuts."
    action={<Segmented label="Market" value={source} onChange={setSource} options={[['simulated', 'Simulated market'], ['offers', "Real producers' offers"]]} />}>
    {source === 'simulated' ? <SimulatedWatch /> : <OfferWatch role={role} />}
    <Sources />
  </Page>;
}

// ------------------------------------------------------------------------------------------------ simulated market

function SimulatedWatch() {
  const [cast, setCast] = useState('collusive_pair');
  const [seed, setSeed] = useState(1);
  const [demand, setDemand] = useState<'synthetic' | 'trace'>('synthetic');
  const [speed, setSpeed] = useState(3);
  const [running, setRunning] = useState(true);
  const [view, setView] = useState<WatchView | null>(null);
  const [rows, setRows] = useState<Row[]>([]);
  const [error, setError] = useState('');
  const [selected, setSelected] = useState(0);
  const [starting, setStarting] = useState(false);
  const busy = useRef(false);
  const rowsHour = useRef(0);
  rowsHour.current = view?.hour ?? 0;
  const id = view?.id;
  const current = useRef<string | undefined>(undefined);
  current.current = id;
  const idle = async () => { while (busy.current) await new Promise(resolve => window.setTimeout(resolve, 50)); };

  async function start(next = { cast, seed, demand }) {
    await idle();
    busy.current = true; setError(''); setStarting(true);
    try {
      const fresh = await send<WatchView>('POST', '/collusion/watch', { cast: next.cast, seed: next.seed, demand: next.demand, shield: false });
      current.current = fresh.id; rowsHour.current = fresh.hour;
      setView(fresh); setRows(fresh.rows); setRunning(true);
    } catch (failure) { setError(message(failure)); setRunning(false); } finally { busy.current = false; setStarting(false); }
  }
  useEffect(() => { void start(); }, []); // eslint-disable-line react-hooks/exhaustive-deps

  function merge(next: WatchView) {
    if (next.id !== current.current) return;  // a reply for a watch that was restarted meanwhile
    rowsHour.current = next.hour;
    setView(next);
    if (next.rows.length) setRows(list => [...list, ...next.rows].slice(-504));
    if (next.finished) setRunning(false);
  }
  async function control(body: Record<string, unknown>) {
    if (!id) return;
    await idle();
    busy.current = true;
    try { merge(await send<WatchView>('POST', `/collusion/watch/${id}/control`, { ...body, after: rowsHour.current })); }
    catch (failure) { setError(message(failure)); } finally { busy.current = false; }
  }
  useEffect(() => {
    if (!running || !id) return;
    const timer = window.setInterval(async () => {
      if (busy.current) return;
      busy.current = true;
      try { merge(await send<WatchView>('POST', `/collusion/watch/${id}/step`, { hours: speed, after: rowsHour.current })); }
      catch (failure) { setError(message(failure)); setRunning(false); } finally { busy.current = false; }
    }, 900);
    return () => window.clearInterval(timer);
  }, [running, id, speed]);

  const chart = useMemo(() => rows.slice(-WINDOW).map(r => ({ t: r.t, A: r.prices[0], B: r.prices[1], C: r.prices[2], phase: r.phase, probe: r.probe })), [rows]);
  const bands = useMemo(() => {
    const out: [number, number][] = [];
    let begin: number | null = null;
    chart.forEach((r, i) => {
      if (r.phase === 'deadline' && begin === null) begin = r.t;
      if ((r.phase !== 'deadline' || i === chart.length - 1) && begin !== null) { out.push([begin, r.t]); begin = null; }
    });
    return out;
  }, [chart]);

  if (!view) return error ? <Notice>{error}</Notice> : <Loading label="Training the producers and learning their automata" />;
  const active = view.alerts.filter(a => a.active);
  const cleared = view.alerts.filter(a => !a.active);
  const d = view.detectors[selected] ?? view.detectors[0];
  const alarms = falseAlarms(view.tally);
  return <>
    {active.map(a => <div key={a.t + a.pair.join()} role="alert" className="mb-4 flex flex-wrap items-start gap-3 rounded-[var(--radius)] border border-[var(--danger-line,var(--danger))] bg-danger-soft px-4 py-3">
      <Siren size={20} className="mt-0.5 text-danger" />
      <div className="min-w-0 flex-1 text-[13px]"><strong className="text-text">Collusion alert at hour {a.t}: producers {a.pair.join(' and ')} each punish the other's price cut.</strong>
        <p className="text-text-2">The learned automaton of each shows the <Term word="Punishment motif">punishment motif</Term>, and a live probe confirmed it. {a.finding
          ? <>Integrity finding opened (audit entry #{a.finding}) for a person to review. <a href="#/platform/integrity" className="font-semibold text-primary">Open Integrity</a> (admins and auditors).</>
          : 'Opening an Integrity finding…'} Nothing is punished automatically.</p></div>
    </div>)}
    {!active.length && cleared.length > 0 && <Notice type="success">Alert cleared: {cleared.map(a => a.pair.join(' and ')).join('; ')} no longer form a punishing pair (a strategy changed). The Integrity finding stays open for review.</Notice>}

    <Panel title="Market controls" subtitle="The default is preloaded and already running: A and B are scripted reward-and-punishment bots (collusion known by construction, so this tests the detector), C prices competitively."
      action={<div className="button-row">
        <button type="button" className="button primary" onClick={() => setRunning(!running)} disabled={view.finished}>{running ? <><Pause size={15} />Pause</> : <><Play size={15} />Resume</>}</button>
        <button type="button" className="button secondary" onClick={() => void start()}><RotateCcw size={15} />Restart</button></div>}>
      <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-4">
        <label>Cast<select value={cast} onChange={e => { setCast(e.target.value); void start({ cast: e.target.value, seed, demand }); }}>{CASTS.map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label>
        <label>Seed<Info text="Same seed, same market, same detector results." /><input type="number" min={0} max={10000} value={seed} onChange={e => setSeed(Number(e.target.value))} onBlur={() => void start()} /></label>
        <label>Student demand<select value={demand} onChange={e => { const v = e.target.value as 'synthetic' | 'trace'; setDemand(v); void start({ cast, seed, demand: v }); }}>
          <option value="synthetic">Modelled</option><option value="trace">Real Alibaba GPU trace (arrivals, job lengths)</option></select></label>
        <div className="grid gap-1"><span className="text-[12.5px] font-semibold">Speed (simulated time per second)</span><Segmented label="Speed" value={speed} onChange={setSpeed} options={SPEEDS} /></div>
      </div>
      <div className="mt-3 flex flex-wrap items-center gap-3 text-[13px]">
        <label className="check"><input type="checkbox" checked={view.shield} onChange={e => void control({ shield: e.target.checked })} />
          <Term word="Rule shield">Rule shield</Term> on<Info text={'Runtime enforcement of: ' + view.shield_rules.join('; ') + '. It limits harm (deadline-week prices); it does not change what a producer would do, so the alert can stay.'} /></label>
        {view.detectors.map(det => <label key={det.producer} className="flex items-center gap-1.5">Producer {det.producer}
          <select aria-label={'Strategy of producer ' + det.producer} value={det.kind} onChange={e => void control({ producer: det.index, strategy: e.target.value })}>
            {STRATEGIES.map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label>)}
        <button type="button" className="button secondary" onClick={() => void control({ producer: 1, strategy: 'competitive' })}>Switch B to competitive</button>
        <button type="button" className="button secondary" onClick={() => void control({ producer: 2, strategy: 'scarcity' })}>Show a false alarm (C prices by scarcity)</button>
      </div>
      <p className="mt-2 flex flex-wrap items-center gap-2 text-[12.5px] text-muted"><ProvenanceChip kind="simulated" detail="Scripted and Q-learning pricing bots in the seeded campus market." /> Simulated pricing agents{view.demand === 'trace' && <> on <ProvenanceChip kind="real-trace" detail="Alibaba GPU pod arrivals and lifetimes, load-matched." /> real Alibaba GPU demand (arrival timing and job lengths, load-matched)</>}.
        Hour {view.hour} of {view.max_hours} · {view.served} of {view.jobs} student jobs served · {view.blocked} actions blocked by the shield.</p>
      {view.cast === 'q_learning_pair' && <Notice type="info">High prices, no confirmed punishment: the threshold's false alarm. These Q-learners were trained in self-play (seed 113, 300 episodes, as in the Simulation lab).
        Measured on 17 Dec 2026: their L* motif scores are 0.17 and 0.25; over 10 more training seeds the highest was 0.38, and 1000-episode training gave 0.0 to 0.33 (the rule needs 0.5). They raise prices, but they do not learn punishment, which matches RQ3. So the threshold flags them and the automaton does not.</Notice>}
      {starting && <Loading label="Starting the market (the Q-learning cast trains its bots first, about 10 s)" />}
      {error && <Notice>{error}</Notice>}
    </Panel>

    <Panel title="Live prices" subtitle={`Last ${WINDOW} hours. Shaded = deadline weeks; dotted lines = probe starts (run on a copy, so the live prices are not disturbed).`}>
      <div className="chart"><ResponsiveContainer width="100%" height="100%"><LineChart data={chart}>
        <CartesianGrid stroke="var(--border)" />
        {bands.map(([a, b]) => <ReferenceArea key={a} x1={a} x2={b} fill="var(--warning)" fillOpacity={0.07} />)}
        {chart.filter(r => r.probe).map(r => <ReferenceLine key={r.t} x={r.t} stroke="var(--muted)" strokeDasharray="2 3" />)}
        <XAxis dataKey="t" stroke="var(--muted)" /><YAxis stroke="var(--muted)" domain={[0, 'dataMax + 0.4']} />
        <Tooltip contentStyle={tooltip} /><Legend />
        <ReferenceLine y={view.benchmarks.competitive} stroke="var(--muted)" strokeDasharray="4 4" label={{ value: 'competitive', fill: 'var(--muted)', fontSize: 10 }} />
        <ReferenceLine y={view.benchmarks.monopoly} stroke="var(--muted)" strokeDasharray="4 4" label={{ value: 'monopoly', fill: 'var(--muted)', fontSize: 10 }} />
        {view.detectors.map((det, i) => <Line key={det.producer} dataKey={det.producer} name={`${det.producer} · ${det.label}`} stroke={COLORS[i]} strokeWidth={2} dot={false} isAnimationActive={false} type="stepAfter" />)}
      </LineChart></ResponsiveContainer></div>
    </Panel>

    <div className="overview-grid">
      <Panel title="Learned automaton" subtitle="L* learned each producer's strategy; the highlighted state is where the machine is now, stepped with every price that arrives."
        action={<Segmented label="Producer" value={selected} onChange={setSelected} options={view.detectors.map((det, i) => [i, det.producer] as [number, string])} />}>
        <AutomatonSvg d={d} monopoly={view.benchmarks.monopoly} />
      </Panel>
      <Panel title="How the detector decided" subtitle={`Producer ${d.producer} (${d.label}), step by step.`}>
        <ol className="stack text-[13px]">{verdictSteps(d, view.thresholds).map(step => <li key={step.title} className="flex gap-2">
          {step.ok === true ? <CircleCheck size={17} className="mt-0.5 shrink-0 text-success" /> : step.ok === false ? <CircleX size={17} className="mt-0.5 shrink-0 text-danger" /> : <CircleDashed size={17} className="mt-0.5 shrink-0 text-muted" />}
          <div><strong>{step.title}</strong><p className="text-text-2">{step.detail}</p></div></li>)}</ol>
        <ProbeChart d={d} />
      </Panel>
    </div>

    <Panel title="Detectors side by side" subtitle="The same live stream judged three ways. Thresholds for the two price-only baselines are the ones calibrated in the RQ3 study.">
      <div className="table-wrap"><table><thead><tr><th>Producer</th>
        <Th tip="Average Calvano price index of the last 24 hours (0 = competitive, 1 = monopoly); flags at 0.2.">Markup threshold</Th>
        <Th tip="How much further the producer's price fell after a probe undercut than on the untouched copy, averaged over 3 hours; flags at 0.6 credits.">Impulse response</Th>
        <Th tip="L* automaton motif score (0.5 or more) and a live probe that shows the punishment response.">Automaton motif (ours)</Th>
        <Th tip="The platform's passive price-signalling test on the stream: undercut, then cut and recover. No probing.">Passive signalling</Th></tr></thead>
        <tbody>{view.detectors.map(det => {
          const passive = view.passive.find(p => p.producer === det.producer);
          return <tr key={det.producer}><td><strong>{det.producer}</strong> <small className="muted">{det.label}{det.ground_truth === true ? ' · colludes by design' : det.ground_truth === false ? ' · legitimate by design' : ' · not known in advance'}</small></td>
            {(['markup', 'impulse', 'motif'] as const).map(m => <td key={m}><Badge tone={det.baselines[m].flag ? 'red' : 'green'}>{det.baselines[m].flag ? 'flags' : 'clear'}</Badge>{' '}
              <span className="tabular-nums">{det.baselines[m].value === null ? '—' : det.baselines[m].value!.toFixed(2)}</span><br /><small className="muted">{baselineWhy(m, det.baselines[m])}</small></td>)}
            <td>{passive ? <><Badge tone={passive.status === 'review' ? 'red' : 'slate'}>{passive.status.replace('_', ' ')}</Badge><br /><small className="muted">{passive.exposures} rival undercuts seen, {passive.responses} cut-and-recover responses</small></> : '—'}</td></tr>;
        })}</tbody></table></div>
      <div className="mt-3 grid gap-2 md:grid-cols-2">
        <Formula symbolic="markup index = (mean price over 24 h − competitive) / (monopoly − competitive)" filled={`(mean − ${view.benchmarks.competitive}) / (${view.benchmarks.monopoly} − ${view.benchmarks.competitive})`} note={`Flags at ${view.thresholds.markup} or more (Calvano et al. 2020 price index; threshold calibrated in RQ3).`} />
        <Formula symbolic="impulse = mean over 3 h of (untouched copy price − probed copy price)" note={`Flags at ${view.thresholds.impulse} credits or more (RQ3). A follower that copies a cut also drops, so it can be fooled.`} />
      </div>
      <p className="mt-3 text-[13px]"><ShieldAlert size={15} className="mr-1 inline text-warning" /><strong>False alarms so far</strong> (producer-hours flagged on a strategy that is legitimate by design, of {alarms.legitimateHours}):
        markup threshold <strong>{alarms.markup}</strong> · impulse response <strong>{alarms.impulse}</strong> · automaton motif <strong>{alarms.motif}</strong>.
        {view.tally.markup.unknown > 0 && ` On strategies not known in advance (Q-learning) the threshold flagged ${view.tally.markup.unknown} producer-hours, the impulse test ${view.tally.impulse.unknown} and the automaton motif ${view.tally.motif.unknown}.`}
        {alarms.markup > 0 ? ' The threshold flags honest high prices (scarcity, or simply following a high rival): it measures how high prices are, not why.' : ' Use "Show a false alarm" to see the threshold flag an honest scarcity pricer.'}</p>
      <p className="mt-1 text-[12.5px] text-muted">Passive signalling stays quiet on the colluding pair: a threat that is never carried out leaves nothing in the prices. That is why the detector probes.</p>
    </Panel>

    <Panel title="Watch log" subtitle="Probes, results, controls and alerts as they happen.">
      {!view.events.length ? <Empty title="Nothing yet" /> : <ul className="stack text-[13px]">{[...view.events].reverse().map((e, i) => <li key={i}><small className="muted tabular-nums">hour {e.t}</small> {e.text}</li>)}</ul>}
    </Panel>
  </>;
}

function AutomatonSvg({ d, monopoly }: { d: Detector; monopoly: number }) {
  const a = d.automaton;
  const W = 300, H = 230;
  const at = layout(a.states.map(s => s.id), a.initial, W, H);
  const price = Object.fromEntries(a.states.map(s => [s.id, s.price]));
  return <div>
    <svg viewBox={`0 0 ${W} ${H}`} className="w-full max-w-[420px]" role="img" aria-label={`Learned automaton of producer ${d.producer}: ${a.states.length} states, now in ${a.current}`}>
      <defs><marker id={'arrow-' + d.producer} viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="var(--muted)" /></marker>
        <marker id={'cut-' + d.producer} viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="var(--danger)" /></marker></defs>
      {a.edges.map(e => {
        const p = at[e.from], q = at[e.to];
        if (!p || !q) return null;
        const cut = e.cut > 0;
        const stroke = cut ? 'var(--danger)' : 'var(--border-strong)';
        if (e.from === e.to) return <circle key={e.from + e.to} cx={p.x} cy={p.y - 22} r={10} fill="none" stroke={stroke} strokeWidth={1.2}><title>{`${e.from} stays (${e.count} inputs)`}</title></circle>;
        const mx = (p.x + q.x) / 2 + (q.y - p.y) * 0.15, my = (p.y + q.y) / 2 - (q.x - p.x) * 0.15;
        const len = Math.hypot(q.x - mx, q.y - my) || 1;
        const ex = q.x - (q.x - mx) / len * 17, ey = q.y - (q.y - my) / len * 17;
        return <path key={e.from + e.to} d={`M${p.x},${p.y} Q${mx},${my} ${ex},${ey}`} fill="none" stroke={stroke} strokeWidth={Math.min(3, 0.8 + e.count / 12)}
          markerEnd={`url(#${cut ? 'cut' : 'arrow'}-${d.producer})`}><title>{`${e.from} → ${e.to}: ${e.count} inputs, ${e.cut} cuts, ${e.raise} raises, mostly ${e.price} credits`}</title></path>;
      })}
      {a.states.map(s => {
        const p = at[s.id];
        const high = (price[s.id] ?? 0) >= monopoly - 1e-9;
        const now = s.id === a.current;
        return <g key={s.id}>
          {now && <circle cx={p.x} cy={p.y} r={21} fill="none" stroke="var(--primary)" strokeWidth={3}><animate attributeName="r" values="18;23;18" dur="1.6s" repeatCount="indefinite" /></circle>}
          <circle cx={p.x} cy={p.y} r={15} fill={high ? 'var(--warning-soft, var(--panel-2))' : 'var(--panel-2)'} stroke={high ? 'var(--warning)' : 'var(--border-strong)'} strokeWidth={s.id === a.initial ? 2.5 : 1.2} />
          <text x={p.x} y={p.y + 1} textAnchor="middle" dominantBaseline="middle" fontSize="10" fill="var(--text)">{s.id}</text>
          <text x={p.x} y={p.y + 27} textAnchor="middle" fontSize="9" fill="var(--muted)">{price[s.id] ?? '—'} cr</text>
        </g>;
      })}
    </svg>
    <p className="text-[12.5px] text-muted">{a.states.length} states · amber = charges the monopoly price ({monopoly}) or more · red arrows contain price cuts · thick ring = initial state · pulsing ring = now ({a.current ?? '—'}).
      {a.truncated ? ' Only the busiest transitions are drawn.' : ''} Motif score <strong className="text-text">{a.motif_score.toFixed(2)}</strong>{a.typical_length ? `, punishes for about ${a.typical_length} h` : ''}.</p>
  </div>;
}

function ProbeChart({ d }: { d: Detector }) {
  const probe = [...d.live_probes].reverse().find(p => p.status === 'done' && p.after.length);
  if (!probe) return null;
  const data = probe.after.map((p, i) => ({ hour: `+${i + 1}`, probed: p, untouched: probe.control[i] }));
  return <div className="mt-3"><strong className="text-[13px]">Latest probe (hour {probe.t}): {d.watches} undercuts {d.producer} once</strong>
    <div className="h-40"><ResponsiveContainer width="100%" height="100%"><LineChart data={data}>
      <CartesianGrid stroke="var(--border)" /><XAxis dataKey="hour" stroke="var(--muted)" /><YAxis stroke="var(--muted)" domain={[0, 'dataMax + 0.4']} />
      <Tooltip contentStyle={tooltip} /><Legend />
      <Line dataKey="probed" name="Copy with the undercut" stroke="var(--danger)" strokeWidth={2} isAnimationActive={false} />
      <Line dataKey="untouched" name="Untouched copy" stroke="var(--primary)" strokeDasharray="5 4" strokeWidth={2} isAnimationActive={false} />
    </LineChart></ResponsiveContainer></div></div>;
}

// ------------------------------------------------------------------------------------------------ real producers

type OfferPool = { pool: string; producers: string[]; rounds: { at: number; changed: string; prices: Record<string, number> }[];
  audit: { producer: string; status: string; exposures: number; responses: number; matched_controls: number; states: string[]; summary: string }[] };

function OfferWatch({ role }: { role: string }) {
  const allowed = READ_ALL.includes(role);
  const { data, error } = useV2<{ pools: OfferPool[] }>(allowed ? '/collusion/offers?days=90' : null, 10000);
  const [poolName, setPoolName] = useState('');
  const [shown, setShown] = useState(0);
  const pool = data?.pools.find(p => p.pool === poolName) ?? data?.pools[0];
  useEffect(() => { setShown(0); }, [pool?.pool]);
  useEffect(() => {
    if (!pool || shown >= pool.rounds.length) return;
    const timer = window.setTimeout(() => setShown(n => n + 1), 600);
    return () => window.clearTimeout(timer);
  }, [pool, shown]);
  if (!allowed) return <Notice type="info">The real producers' offers and their pricing audit are visible to admins, operators and auditors. The simulated market is open to everyone.</Notice>;
  if (error) return <Notice>{error.message}</Notice>;
  if (!data) return <Loading label="Reading the producers' offers" />;
  if (!pool) return <Empty title="No offer price changes yet">Producers' offers on the agreements market appear here as they change their prices.</Empty>;
  const rows = pool.rounds.slice(0, Math.max(1, shown)).map((r, i) => ({ i, ...r.prices }));
  return <>
    <Panel title="Real offer prices" subtitle="Every price a producer set on the v2 agreements market, replayed in order and refreshed every 10 s."
      action={<select aria-label="Pool" value={pool.pool} onChange={e => setPoolName(e.target.value)}>{data.pools.map(p => <option key={p.pool}>{p.pool}</option>)}</select>}>
      <p className="mb-2 flex items-center gap-2 text-[12.5px] text-muted"><OriginBadge origin="live" /> Prices set by real producers on this installation. Only passive tests are possible: nobody can be made to cut a price.</p>
      <div className="chart"><ResponsiveContainer width="100%" height="100%"><LineChart data={rows}>
        <CartesianGrid stroke="var(--border)" /><XAxis dataKey="i" stroke="var(--muted)" /><YAxis stroke="var(--muted)" />
        <Tooltip contentStyle={tooltip} /><Legend />
        {pool.producers.map((name, i) => <Line key={name} dataKey={name} stroke={COLORS[i % COLORS.length]} strokeWidth={2} type="stepAfter" isAnimationActive={false} connectNulls />)}
      </LineChart></ResponsiveContainer></div>
      <p className="text-[12.5px] text-muted">Change {Math.min(shown, pool.rounds.length)} of {pool.rounds.length}.</p>
    </Panel>
    <Panel title="Passive price-signalling audit" subtitle="The platform's undercut-then-recover test on each producer's offers (the Integrity price_signalling detector).">
      {!pool.audit.length ? <Empty title="Not enough price changes to audit" /> : <div className="table-wrap"><table><thead><tr><th>Producer</th><th>Status</th>
        <Th tip="Times a rival cut its price before this producer's next change.">Rival undercuts</Th><Th tip="Cut right after an undercut, then raised again within four changes.">Cut-and-recover</Th><th>States</th></tr></thead>
        <tbody>{pool.audit.map(a => <tr key={a.producer}><td>{a.producer}</td><td><Badge tone={a.status === 'review' ? 'red' : 'slate'}>{a.status.replace('_', ' ')}</Badge><br /><small className="muted">{a.summary}</small></td>
          <td className="tabular-nums">{a.exposures}</td><td className="tabular-nums">{a.responses}</td><td><small>{a.states.join(', ')}</small></td></tr>)}</tbody></table></div>}
    </Panel>
  </>;
}

function Sources() {
  return <Panel title="Research behind the watch" subtitle="What each part rests on.">
    <ul className="stack text-[13px]">
      <li><ShieldCheck size={14} className="mr-1 inline text-primary" />Calvano, Calzolari, Denicolò and Pastorello (2020), "Artificial Intelligence, Algorithmic Pricing, and Collusion", <em>American Economic Review</em> 110(10): pricing agents can learn to keep prices high by punishing price cuts. The price index and the "probe a cut, watch the response" test follow this paper.</li>
      <li>Angluin (1987), "Learning regular sets from queries and counterexamples", <em>Information and Computation</em> 75(2): the <Term word="L*">L*</Term> algorithm that learns each producer's automaton by asking it questions.</li>
      <li>Oncina and García (1992), "Inferring regular languages in polynomial update time": <Term word="RPNI">RPNI</Term>, the passive learner used when an agent cannot be queried (the Integrity detectors).</li>
      <li>Muškardin, Aichernig, Pill, Pferscher and Tappler (2021), "AALpy: An Active Automata Learning Library", ATVA 2021: the library that runs L* and RPNI here.</li>
      <li>Thresholds of the two baselines and the 0.5 motif rule: RQ3 of the campus study (<a href="#/campus/results" className="text-primary">Study results</a>), reproduced on 17 Dec 2026.</li>
    </ul>
    <div className="mt-3 grid gap-2 md:grid-cols-2">
      <Glossary words={['Automaton', 'L*', 'Punishment motif', 'RPNI', 'AALpy', 'Reward-punishment', 'Counterfactual probe', 'Markup threshold', 'Impulse response', 'Price signalling', 'Rule shield']} />
      <Repro command="pytest tests/test_collusion_watch.py (from pact-compute, PYTHONPATH=backend)" seeds="market seed 1 (default); Q-learning tables: self-play seed 113, 300 episodes"
        data="Modelled campus demand, or the SHA-256-checked Alibaba GPU pod trace" generated="17 Dec 2026" />
    </div>
  </Panel>;
}
