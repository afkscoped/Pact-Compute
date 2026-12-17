// Control room (administrators, operators, auditors): is anything broken, who is waiting, who is over budget, and
// where is every job running. Plus the allocation timeline: who has which GPUs when.
import { useMemo, useState } from 'react';
import { AlertTriangle, Clock3, Cpu, HeartPulse, Server } from 'lucide-react';
import { date, Empty, Notice, num, pct, Page, Panel } from './shared';
import { Card } from './ui';
import { Badge, QuotaBar, SectionTitle, Stat, StatusDot, type Tone } from './ui/kit';
import { cn } from './lib/cn';
import { ago, credits, hoursText, useLiveStatus, useV2, type Budget, type Dept, type Fleet, type Grant, type Gpu, type Health, type Workload } from './v2';
import { nodeTone } from './machines';
import { gpuAlert } from './fleet';

const stateTone = (s: string): Tone => s === 'CRITICAL' ? 'red' : s === 'WARNING' ? 'gold' : s === 'OK' ? 'green' : 'slate';

export function ControlRoom({ role }: { role: string }) {
  const { data: fleet, error } = useV2<Fleet>('/fleet', 5000, ['telemetry', 'workload', 'alert']);
  const { data: health } = useV2<Health>('/monitoring', 10000, ['alert']);
  const { data: waiting } = useV2<Workload[]>('/workloads?status=pending', 5000, ['workload']);
  const { data: org } = useV2<Dept[]>('/org', 10000, ['workload']);
  const { data: budgets } = useV2<Budget[]>('/budgets', 30000, ['meter', 'alert']);
  const live = useLiveStatus();
  const problems = health?.problems ?? [];
  const critical = problems.filter(p => p.state === 'CRITICAL').length;
  const atRisk = (budgets ?? []).filter(b => b.limit_cents && (b.spent_cents / b.limit_cents >= 0.8 || b.before_period_end));
  const s = fleet?.summary;
  return <Page title="Control room" subtitle="The whole platform on one screen: every GPU and who is on it, what is waiting and why, the quota tree, alerts and budgets at risk. It updates live.">
    {error && <Notice>{error.message}</Notice>}
    <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">
      <Stat label="Nodes ready" value={s ? `${s.online} / ${s.nodes}` : '—'} hint={s ? `${s.real_gpus} real · ${s.simulated_gpus} simulated GPUs` : undefined} tone={s && s.online < s.nodes ? 'gold' : 'green'} icon={<Server size={15} />} />
      <Stat label="GPU allocated" value={s ? pct(s.gpus ? s.allocated_units / s.gpus : 0) : '—'} hint={s ? `${num(s.allocated_units, 2)} of ${s.gpus} GPU units` : undefined} icon={<Cpu size={15} />} />
      <Stat label="Waiting" value={waiting ? waiting.length : '—'} hint={waiting?.[0]?.pending_reason?.code ?? 'queue empty'} tone={waiting?.length ? 'gold' : undefined} icon={<Clock3 size={15} />} />
      <Stat label="Problems" value={health ? problems.length : '—'} hint={`${critical} critical`} tone={critical ? 'red' : problems.length ? 'gold' : 'green'} icon={<HeartPulse size={15} />} />
      <Stat label="Budgets at risk" value={budgets ? atRisk.length : '—'} hint="over 80 % or out before period end" tone={atRisk.length ? 'gold' : undefined} icon={<AlertTriangle size={15} />} />
    </div>
    <SectionTitle count={s?.gpus} action={<span className="flex items-center gap-1.5 text-[12px] text-muted"><StatusDot tone={live === 'live' ? 'green' : 'slate'} pulse={live === 'live'} />{live === 'live' ? 'live' : 'refreshing every few seconds'}</span>}>Fleet map</SectionTitle>
    <FleetMap fleet={fleet} />
    <div className="grid gap-4 xl:grid-cols-[minmax(0,1.15fr)_minmax(0,1fr)]">
      <Panel title="Waiting work" subtitle="Pending workloads, oldest first, with the scheduler's reason for each.">
        {!waiting ? <p className="muted">Loading…</p> : !waiting.length ? <Empty title="Nothing is waiting" /> : <ul className="stack">{[...waiting].reverse().slice(0, 12).map(w =>
          <li key={w.id} className="grid gap-0.5 text-[13px]"><div className="flex items-center justify-between gap-2"><a className="truncate font-semibold" href={'#/platform/workloads/' + w.id}>{w.name}</a>
            <span className="shrink-0 text-[12px] text-muted">{w.project} · {w.count} × {w.profile} · {ago(w.created_at)}</span></div>
            {w.pending_reason && <small><strong className="text-warning">{w.pending_reason.code}</strong> {w.pending_reason.message}</small>}</li>)}</ul>}
      </Panel>
      <Panel title="Queue tree" subtitle="Guaranteed quota (marker), in use (accent) and borrowed beyond quota (amber), by department and project.">
        {!org ? <p className="muted">Loading…</p> : !org.length ? <Empty title="No departments yet" /> : <div className="stack">{org.map(d => <div key={d.id} className="grid gap-2">
          <QueueLine name={d.name} q={d.queue} strong />
          {d.projects.map(p => <div key={p.id} className="pl-4"><QueueLine name={p.name} q={p.queue} /></div>)}</div>)}</div>}
      </Panel>
    </div>
    <div className="content-grid">
      <Panel title="Alerts board" subtitle="Checks that are not OK right now, worst first. Acknowledge or schedule downtime from Alerts and health." action={<a href="#/platform/health" className="text-[12.5px] font-semibold">Open</a>}>
        {!health ? <p className="muted">Loading…</p> : !problems.length ? <Empty title="All checks OK" /> : <ul className="stack">{[...problems].sort((a, b) => (a.state === 'CRITICAL' ? -1 : 0) - (b.state === 'CRITICAL' ? -1 : 0)).slice(0, 10).map(c =>
          <li key={c.id} className="flex items-start gap-2.5 text-[13px]"><span className="mt-1.5"><StatusDot tone={stateTone(c.state)} pulse={c.state === 'CRITICAL' && !c.acknowledged} /></span>
            <div className="min-w-0"><div><strong className="font-mono text-[12px]">{c.host}</strong> {c.service} <Badge tone={stateTone(c.state)}>{c.state}</Badge>{c.acknowledged && <Badge>ack {c.ack_by}</Badge>}</div>
              <small className="block truncate">{c.output}</small></div></li>)}</ul>}
      </Panel>
      <Panel title="Budgets at risk" subtitle="Budgets over 80 % of their limit, or forecast to run out before the period ends." action={<a href="#/platform/usage" className="text-[12.5px] font-semibold">Open</a>}>
        {!budgets ? <p className="muted">{role === 'auditor' || role === 'admin' || role === 'operator' ? 'Loading…' : ''}</p> : !atRisk.length ? <Empty title="No budget at risk" /> : <ul className="stack">{atRisk.map(b =>
          <li key={b.id} className="grid gap-1 text-[13px]"><div className="flex justify-between"><span>{b.scope_type} {b.scope_id.slice(0, 10)} · {b.period}</span><span className="tabular-nums">{credits(b.spent_cents)} / {credits(b.limit_cents)} cr</span></div>
            <QuotaBar quota={b.limit_cents} used={b.spent_cents} /><small>{b.limit_at ? `limit reached ${date(b.limit_at)}` : 'not spending now'} · then {b.hard_action}</small></li>)}</ul>}
      </Panel>
    </div>
  </Page>;
}

function QueueLine({ name, q, strong = false }: { name: string; q: Dept['queue']; strong?: boolean }) {
  if (!q) return <div className="text-[13px] text-muted">{name}: no queue</div>;
  return <div className="grid gap-1"><div className="flex items-baseline justify-between gap-2 text-[12.5px]"><span className={cn(strong ? 'font-semibold' : 'text-text-2')}>{name}</span>
    <span className="tabular-nums text-muted">{num(q.used, 2)} / {q.quota < 0 ? '∞' : num(q.quota, 2)}{q.limit >= 0 ? ` (cap ${num(q.limit, 2)})` : ''}</span></div>
    <QuotaBar quota={q.quota} used={q.used} limit={q.limit} /></div>;
}

/** Nodes → GPUs → slices. Each GPU is a tile; the coloured part is how much of it is allocated, split by workload. */
export function FleetMap({ fleet }: { fleet: Fleet | null }) {
  if (!fleet) return <Card className="p-6 text-[13px] text-muted">Loading the fleet…</Card>;
  if (!fleet.nodes.length) return <Card className="p-6"><Empty title="No GPUs yet">Enroll a machine or add simulated capacity under GPU fleet.</Empty></Card>;
  const pools = [...new Set(fleet.nodes.map(n => n.pool))];
  return <div className="grid gap-3">{pools.map(pool => <Card key={pool} className="p-3.5">
    <div className="mb-2.5 flex flex-wrap items-center justify-between gap-x-3 gap-y-1 text-[12px]"><strong className="uppercase tracking-[.07em] text-text-2">pool {pool}</strong>
      <span className="flex flex-wrap items-center gap-x-3 text-muted"><Legend tone="bg-primary" label="allocated" /><Legend tone="bg-raised" label="free" /><Legend tone="bg-[repeating-linear-gradient(135deg,var(--raised)_0_4px,transparent_4px_8px)]" label="not schedulable" /></span></div>
    <div className="grid gap-2.5 lg:grid-cols-2 2xl:grid-cols-3">{fleet.nodes.filter(n => n.pool === pool).map(n =>
      <div key={n.id} className="min-w-0 rounded-xl border border-border bg-panel-2 p-2.5">
        <div className="mb-2 flex items-center justify-between gap-2 text-[12px]"><span className="flex min-w-0 items-center gap-1.5"><StatusDot tone={nodeTone(n.state)} label={n.state} /><strong className="truncate font-mono">{n.id}</strong></span>
          <span className="shrink-0 text-muted">{n.provenance === 'real' ? 'real' : 'sim'} · {n.state}</span></div>
        <div className="grid grid-cols-4 gap-1.5 sm:grid-cols-8">{n.gpus.map(g => <GpuTile key={g.id} gpu={g} ready={n.state === 'ready'} />)}</div>
      </div>)}</div>
  </Card>)}</div>;
}

function Legend({ tone, label }: { tone: string; label: string }) {
  return <span className="flex items-center gap-1"><span className={cn('inline-block h-2.5 w-2.5 rounded-sm border border-border', tone)} />{label}</span>;
}

const SHADES = ['bg-primary', 'bg-primary/70', 'bg-primary/45', 'bg-primary/30'];

function GpuTile({ gpu, ready }: { gpu: Gpu; ready: boolean }) {
  const work = gpu.workloads ?? [];
  const util = gpu.metrics?.util;
  const label = `GPU ${gpu.index} ${gpu.model}: ${work.length ? work.map(w => `${w.name} (${num(w.units, 2)})`).join(', ') : 'free'}${util != null ? `, ${num(util, 0)}% busy` : ''}${gpuAlert(gpu) ? `, ${gpu.sybil ? 'duplicate GPU' : gpu.health}` : ''}`;
  const href = work.length === 1 ? '#/platform/workloads/' + work[0].id : undefined;
  const body = <>
    <span className="absolute inset-x-0 bottom-0 flex h-full flex-col-reverse">{work.map((w, i) => <span key={w.id} className={SHADES[i % SHADES.length]} style={{ height: Math.min(1, w.units) * 100 + '%' }} />)}</span>
    {!ready && <span className="absolute inset-0 bg-[repeating-linear-gradient(135deg,var(--raised)_0_4px,transparent_4px_8px)]" />}
    <span className="relative rounded bg-panel px-1 leading-tight text-text"><span className="block text-[10.5px] font-semibold tabular-nums">{gpu.index}</span>
      {util != null && <span className="block text-[9.5px] tabular-nums text-text-2">{num(util, 0)}%</span>}</span>
  </>;
  const cls = cn('relative grid h-12 place-content-center overflow-hidden rounded-lg border bg-raised text-center',
    gpuAlert(gpu) === 'failed' ? 'border-danger' : gpuAlert(gpu) === 'warning' ? 'border-warning' : 'border-border');
  return href ? <a href={href} title={label} aria-label={label} className={cn(cls, 'hover:border-primary-line')}>{body}</a>
    : <span title={label} aria-label={label} role="img" className={cls}>{body}</span>;
}

// ------------------------------------------------------------------------------------------------ allocation timeline

const WINDOWS = { '6 h': 6, '24 h': 24, '3 days': 72, '7 days': 168 } as const;
const grantTone: Record<string, string> = { active: 'bg-primary', scheduled: 'bg-primary/45', requested: 'bg-warning/60', expired: 'bg-muted/40', revoked: 'bg-danger/50' };

export function AllocationTimeline() {
  const { data: grants, error } = useV2<Grant[]>('/grants', 15000);
  const { data: active } = useV2<Workload[]>('/workloads?status=active', 8000, ['workload']);
  const [span, setSpan] = useState<keyof typeof WINDOWS>('24 h');
  const now = Date.now() / 1000;
  const hours = WINDOWS[span];
  const from = now - hours * 3600 * 0.35;
  const to = from + hours * 3600;
  const x = (t: number) => Math.max(0, Math.min(100, ((t - from) / (to - from)) * 100));
  const pools = useMemo(() => [...new Set((grants ?? []).map(g => g.pool))].sort(), [grants]);
  const ticks = Array.from({ length: 5 }, (_, i) => from + ((to - from) * (i + 1)) / 6);  // inner ticks: labels at the edges would be cut off
  const running = (active ?? []).filter(w => w.started_at);
  return <Page title="Allocation timeline" subtitle="Who has which GPUs, when: time-bound grants by pool, and the workloads running on each GPU right now. The line marks now.">
    {error && <Notice>{error.message}</Notice>}
    <div className="flex flex-wrap items-center gap-2">{(Object.keys(WINDOWS) as (keyof typeof WINDOWS)[]).map(k =>
      <button key={k} type="button" onClick={() => setSpan(k)} aria-pressed={span === k}
        className={cn('rounded-full border px-3 py-1 text-[12.5px] font-semibold', span === k ? 'border-primary-line bg-primary-soft' : 'border-border text-muted hover:text-text')}>{k}</button>)}
      <span className="ml-auto flex flex-wrap gap-3 text-[12px] text-muted">{Object.entries(grantTone).map(([k, c]) => <Legend key={k} tone={c} label={k} />)}</span></div>
    <Panel title="Grants by pool" subtitle="Each bar is one grant: GPU count × share, from its start to its end. Hover for details; open Quotas and grants to approve, extend or revoke.">
      <Axis ticks={ticks} x={x} />
      {!grants ? <p className="muted">Loading…</p> : !grants.length ? <Empty title="No grants yet" /> : <div className="grid gap-4">{pools.map(pool => {
        const rows = grants.filter(g => g.pool === pool && g.ends_at > from && g.starts_at < to);
        return <div key={pool}><div className="mb-1.5 text-[12px] font-semibold uppercase tracking-[.07em] text-text-2">pool {pool}</div>
          {!rows.length ? <p className="text-[12px] text-muted">No grants in this window.</p> : <div className="relative grid gap-1.5">
            <NowLine left={x(now)} />
            {rows.map(g => <div key={g.id} className="relative h-7 rounded-md bg-panel-2">
              <span title={`${g.project}${g.member ? ' / ' + g.member : ''}: ${g.count} × ${g.profile}, ${date(g.starts_at)} → ${date(g.ends_at)} (${g.status})`}
                className={cn('absolute inset-y-0.5 flex items-center overflow-hidden rounded px-1 text-[11.5px] font-semibold', grantTone[g.status] ?? 'bg-muted/40')}
                style={{ left: x(g.starts_at) + '%', width: Math.max(0.8, x(g.ends_at) - x(g.starts_at)) + '%' }}>
                <span className="truncate rounded bg-panel px-1 text-text">{g.project}{g.member ? ` · ${g.member}` : ''} · {g.count}×{g.profile}</span></span></div>)}
          </div>}</div>;
      })}</div>}
    </Panel>
    <Panel title="Running on each GPU" subtitle="Workloads by GPU, from when they started to their time limit. Fractions share a row.">
      <div className="grid grid-cols-[9rem_1fr] gap-2"><span /><Axis ticks={ticks} x={x} /></div>
      {!active ? <p className="muted">Loading…</p> : !running.length ? <Empty title="Nothing running" /> : <div className="grid gap-1.5">
        {[...new Set(running.flatMap(w => w.placement.map(p => p.gpu_id)))].sort().map(gpu => <div key={gpu} className="grid grid-cols-[9rem_1fr] items-center gap-2">
          <span className="truncate font-mono text-[11.5px] text-muted" title={gpu}>{gpu}</span>
          <div className="relative h-6 rounded-md bg-panel-2"><NowLine left={x(now)} />{running.filter(w => w.placement.some(p => p.gpu_id === gpu)).map(w => {
            const end = w.deadline_at ?? now;
            return <a key={w.id} href={'#/platform/workloads/' + w.id} title={`${w.name} (${w.project}), started ${date(w.started_at)}, limit ${date(end)}`}
              className="absolute inset-y-0.5 flex items-center overflow-hidden rounded bg-primary/80 px-1 text-[11px] font-semibold hover:bg-primary"
              style={{ left: x(w.started_at!) + '%', width: Math.max(0.8, x(end) - x(w.started_at!)) + '%' }}><span className="truncate rounded bg-panel px-1 text-text">{w.name}</span></a>;
          })}</div></div>)}
      </div>}
      {active && running.length > 0 && <p className="mt-2 text-[12px] text-muted">{running.length} running · longest {hoursText(Math.max(...running.map(w => w.runtime_s ?? 0)))}</p>}
    </Panel>
  </Page>;
}

const hours_ = (t: number) => Math.abs(t - Date.now() / 1000) > 12 * 3600;  // far ticks also name the day

function Axis({ ticks, x }: { ticks: number[]; x: (t: number) => number }) {
  return <div className="relative mb-2 h-5 border-b border-border text-[10.5px] text-muted" aria-hidden="true">{ticks.map(t =>
    <span key={t} className="absolute -translate-x-1/2 whitespace-nowrap" style={{ left: x(t) + '%' }}>{new Date(t * 1000).toLocaleString([], hours_(t) ? { weekday: 'short', hour: '2-digit', minute: '2-digit' } : { hour: '2-digit', minute: '2-digit' })}</span>)}</div>;
}

function NowLine({ left }: { left: number }) {
  return <span aria-hidden="true" className="pointer-events-none absolute -inset-y-1 z-10 w-px bg-danger" style={{ left: left + '%' }}><span className="absolute -top-1 -left-[3px] h-[7px] w-[7px] rounded-full bg-danger" /></span>;
}

