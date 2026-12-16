// Cluster builder (administrators and operators): nodes -> pool -> GPU layout -> project quotas -> preview -> apply.
// Everything goes through one route, POST /cluster/build, which saves all of it or nothing (see builder-plan.ts).
import { useEffect, useMemo, useRef, useState } from 'react';
import { ArrowRight, Check, RefreshCw, Rocket, Trash2 } from 'lucide-react';
import { Empty, LinkButton, Loading, Notice, num, Page, Panel, RetryNotice } from './shared';
import { Button } from './ui';
import { Badge, StatusDot, type Tone } from './ui/kit';
import { cn } from './lib/cn';
import { CopyButton } from './platform';
import { send, useV2, type Dept, type Fleet } from './v2';
import { busy, chosenNodes, emptyDraft, KEEP, layoutOf, migRoom, NEW_POOL, planBody, poolName, problems, type Context, type Draft, type Layout, type MigProfile, type MigTable } from './builder-plan';

type Change = { kind: string; target: string; before: string; after: string };
type Result = { preview: string; pool: string; kubernetes: boolean; changes: Change[]; warnings: string[]; manifests: string; applied: boolean };
type Cluster = { kubectl: boolean; error: string | null; cluster_error?: string; nodes: Record<string, string>; queues: Record<string, string> };

const STEPS = ['Nodes', 'Pool', 'GPU layout', 'Quotas', 'Review and apply'];
const SUBTITLE = 'Turn nodes into a pool: choose how their GPUs are shared and who gets how much. You see every change before anything is saved.';
const option = (on: boolean) => cn('rounded-xl border p-3.5 text-left transition-colors', on ? 'border-primary-line bg-primary-soft' : 'border-border bg-panel-2 hover:border-border-strong');

export function ClusterBuilder({ role }: { role: string }) {
  const allowed = role === 'admin' || role === 'operator', admin = role === 'admin';
  const { data: fleet, error: fleetError, refresh: refreshFleet } = useV2<Fleet>(allowed ? '/fleet' : null, 10000, ['workload']);
  const { data: catalog, error: catalogError } = useV2<{ mig: MigTable }>(allowed ? '/catalog' : null);
  const { data: org, error: orgError, refresh: refreshOrg } = useV2<Dept[]>(allowed ? '/org' : null);
  const { data: settings, error: settingsError, refresh: refreshSettings } = useV2<{ cluster: { kubernetes_pools: string[] } }>(allowed ? '/settings' : null);
  const [draft, setDraft] = useState<Draft>(emptyDraft);
  const [step, setStep] = useState(0);
  const [shown, setShown] = useState<{ result: Result; body: string } | null>(null);
  const [failure, setFailure] = useState('');
  const [working, setWorking] = useState<'preview' | 'apply' | null>(null);
  const panel = useRef<HTMLDivElement>(null);
  const opened = useRef(false);
  const context = useMemo<Context | null>(() => fleet && catalog && org && settings ? {
    nodes: fleet.nodes.filter(n => n.lifecycle !== 'retired'), projects: org.flatMap(d => d.projects),
    kubernetesPools: settings.cluster.kubernetes_pools, mig: catalog.mig, admin } : null, [fleet, catalog, org, settings, admin]);
  useEffect(() => {  // keyboard and screen-reader users land on the new step
    if (opened.current) panel.current?.focus();
    opened.current = true;
  }, [step]);

  const set = (patch: Partial<Draft>) => setDraft(d => ({ ...d, ...patch }));
  const refresh = () => { void refreshFleet(); void refreshOrg(); void refreshSettings(); };
  const body = context ? planBody(draft, context) : null;
  const wrong = context ? problems(draft, context) : null;
  const ready = !!wrong && wrong.every(list => !list.length);
  const applied = shown?.result.applied ? shown.result : null;
  const current = shown && body && shown.body === JSON.stringify(body) ? shown.result : null;  // a preview of exactly this plan

  async function run(apply: boolean) {
    if (!body || (apply && !current)) return;
    setWorking(apply ? 'apply' : 'preview');
    setFailure('');
    try {
      const result = await send<Result>('POST', '/cluster/build', apply ? { ...body, dry_run: false, preview: current!.preview } : body);
      setShown({ result, body: JSON.stringify(body) });
      if (apply) refresh();
    } catch (error) {
      setShown(null);
      setFailure(error instanceof Error ? error.message : 'The request failed.');
      refresh();
    } finally { setWorking(null); }
  }
  const wantsPreview = step === 4 && ready && !current && !failure && !working && !applied;
  useEffect(() => { if (wantsPreview) void run(false); }, [wantsPreview]);
  function go(next: number) { setFailure(''); setStep(next); }

  if (!allowed) return <Page title="Cluster builder" subtitle={SUBTITLE}><Notice type="info">Only administrators and operators can build pools.</Notice></Page>;
  const error = fleetError ?? catalogError ?? orgError ?? settingsError;
  if (!context || !wrong) return <Page title="Cluster builder" subtitle={SUBTITLE}>
    {error ? <RetryNotice onRetry={() => location.reload()}>{error.message}</RetryNotice> : <Loading label="Loading nodes and quotas" />}</Page>;
  if (applied) return <Page title="Cluster builder" subtitle={SUBTITLE}>
    <Applied result={applied} context={context} onAgain={() => { setShown(null); setDraft(emptyDraft()); setStep(0); }} /></Page>;
  const blockedBy = wrong.slice(0, step).findIndex(list => list.length);
  return <Page title="Cluster builder" subtitle={SUBTITLE}>
    {error && <Notice>{error.message} Showing the last known state.</Notice>}
    <ol className="flex flex-wrap gap-2" aria-label="Steps">{STEPS.map((name, i) => <li key={name}>
      <button type="button" disabled={!!working || wrong.slice(0, i).some(list => list.length)} onClick={() => go(i)} aria-current={step === i ? 'step' : undefined}
        className={cn('flex items-center gap-2 rounded-full border px-3 py-1.5 text-[12.5px] font-semibold transition-colors disabled:cursor-not-allowed',
          step === i ? 'border-primary-line bg-primary-soft text-text' : i < step ? 'border-border text-text-2' : 'border-border text-muted enabled:hover:text-text')}>
        <span className={cn('grid h-5 w-5 place-items-center rounded-full text-[11px]', i <= step ? 'bg-primary text-primary-ink' : 'bg-raised')}>{i < step ? <Check size={12} aria-hidden="true" /> : i + 1}</span>{name}</button></li>)}</ol>
    <div ref={panel} tabIndex={-1} role="group" aria-label={`Step ${step + 1} of ${STEPS.length}: ${STEPS[step]}`} className="grid gap-4 outline-none">
      {step === 0 && <NodesStep draft={draft} context={context} set={set} />}
      {step === 1 && <PoolStep draft={draft} context={context} set={set} />}
      {step === 2 && <LayoutStep draft={draft} context={context} set={set} />}
      {step === 3 && <QuotaStep draft={draft} context={context} set={set} />}
      {step === 4 && blockedBy < 0 && <ReviewStep result={current} working={working} failure={failure} onPreview={() => void run(false)} onApply={() => void run(true)} />}
      {step > 0 && step < 4 && wrong[step].length > 0 && <Notice type="info">{wrong[step].map(text => <p key={text}>{text}</p>)}</Notice>}
      {step === 4 && blockedBy >= 0 && <Notice>{wrong[blockedBy][0]} <button type="button" className="underline" onClick={() => go(blockedBy)}>Go to {STEPS[blockedBy]}</button></Notice>}
    </div>
    <div className="flex justify-between">
      <Button variant="ghost" disabled={step === 0 || !!working} onClick={() => go(step - 1)}>Back</Button>
      {step < 4 && <Button variant="primary" disabled={wrong.slice(0, step + 1).some(list => list.length)} onClick={() => go(step + 1)}>Next: {STEPS[step + 1]}<ArrowRight size={15} aria-hidden="true" /></Button>}
    </div>
  </Page>;
}

type StepProps = { draft: Draft; context: Context; set: (patch: Partial<Draft>) => void };

function NodesStep({ draft, context, set }: StepProps) {
  const all = context.nodes.every(n => draft.nodeIds.includes(n.id));
  return <Panel title="Choose nodes" subtitle="The machines whose GPUs go into the pool."
    action={context.nodes.length ? <Button size="sm" onClick={() => set({ nodeIds: all ? [] : context.nodes.map(n => n.id) })}>{all ? 'Clear all' : 'Choose all'}</Button> : undefined}>
    {!context.nodes.length ? <Empty title="No nodes yet" action={<LinkButton to="/platform/fleet">Open GPU fleet</LinkButton>}>Connect a machine or add simulated capacity first.</Empty>
      : <div className="grid gap-2.5 md:grid-cols-2">{context.nodes.map(n => {
        const on = draft.nodeIds.includes(n.id);
        return <label key={n.id} className={cn(option(on), '!flex cursor-pointer items-start gap-3')}>
          <input type="checkbox" className="mt-1 !w-auto" checked={on} onChange={() => set({ nodeIds: on ? draft.nodeIds.filter(id => id !== n.id) : [...draft.nodeIds, n.id] })} />
          <span className="min-w-0"><span className="flex flex-wrap items-center gap-1.5"><strong className="break-all font-mono text-[13px] text-text">{n.id}</strong>
            <Badge>{n.kind === 'simulated' ? 'simulated' : 'real'}</Badge>{busy(n) && <Badge tone="gold">running work</Badge>}{n.lifecycle !== 'ready' && <Badge tone="gold">{n.lifecycle}</Badge>}</span>
            <span className="mt-1 block text-[12px] text-muted">{n.gpus.length} × {n.gpus[0]?.model ?? 'no GPU'} · pool {n.pool}</span></span></label>;
      })}</div>}
  </Panel>;
}

const SCHEDULERS = [
  { value: false, title: 'Built-in scheduler', note: 'For machines connected with the PACT agent and for simulated nodes.' },
  { value: true, title: 'Kubernetes (KAI Scheduler)', note: 'For simulated nodes on the connected cluster. The platform creates them and the queues there.' },
];

function PoolStep({ draft, context, set }: StepProps) {
  const pools = [...new Set([...context.nodes.map(n => n.pool), ...context.kubernetesPools])].sort();
  const pool = poolName(draft), kubernetes = draft.kubernetes ?? context.kubernetesPools.includes(pool);
  const moving = chosenNodes(draft, context).filter(n => n.pool !== pool);
  return <Panel title="Choose a pool" subtitle="Jobs ask for a pool; the scheduler only uses the nodes in it.">
    <div className="grid gap-3 md:grid-cols-2">
      <label>Pool<select value={draft.pool} onChange={e => set({ pool: e.target.value, kubernetes: null })}>
        <option value="" disabled>Select a pool</option>
        {pools.map(name => <option key={name} value={name}>{name} (nodes: {context.nodes.filter(n => n.pool === name).length})</option>)}
        <option value={NEW_POOL}>New pool…</option></select></label>
      {draft.pool === NEW_POOL && <label>New pool name<input value={draft.newPool} maxLength={40} autoComplete="off" autoCapitalize="none" spellCheck={false} placeholder="shared-a100" onChange={e => set({ newPool: e.target.value })} />
        <small>Lowercase letters, digits and dashes.</small></label>}
    </div>
    <fieldset className="mt-4 grid gap-2.5 md:grid-cols-2" disabled={!context.admin}><legend>Who schedules this pool?</legend>
      {SCHEDULERS.map(o => <label key={o.title} className={cn(option(kubernetes === o.value), '!flex items-start gap-3')}>
        <input type="radio" name="scheduler" className="mt-1 !w-auto" checked={kubernetes === o.value} onChange={() => set({ kubernetes: o.value })} />
        <span><strong className="block text-[13px] text-text">{o.title}</strong><span className="text-[12px] text-muted">{o.note}</span></span></label>)}</fieldset>
    {!context.admin && <p className="mt-2 text-[12px] text-muted">Only an administrator can change who schedules a pool.</p>}
    {pool && moving.length > 0 && <p className="mt-3 text-[12.5px] text-text-2">Moves here: {moving.map(n => `${n.id} (from ${n.pool})`).join(', ')}.</p>}
  </Panel>;
}

const MODES: { mode: Layout['mode']; title: string; note: string }[] = [
  { mode: 'keep', title: 'Keep as it is', note: 'Leave every GPU the way it is set up now.' },
  { mode: 'whole', title: 'Whole GPUs', note: 'One job per GPU.' },
  { mode: 'fraction', title: 'Fractions', note: 'Several jobs share a GPU, for example half each.' },
  { mode: 'mig', title: 'MIG slices', note: 'Split in hardware. A100 and H100 only.' },
];
const layoutText = (sharing: string, mig: string[]) => sharing === 'mig' ? `MIG ${mig.join(' + ') || 'any slices'}` : sharing === 'fraction' ? 'fractions' : sharing;

function LayoutStep({ draft, context, set }: StepProps) {
  const nodes = chosenNodes(draft, context);
  const table = nodes.flatMap(n => n.gpus).map(g => context.mig[g.catalog_id ?? '']).find(Boolean);
  function change(gpuId: string, next: Layout | null) {
    const perGpu = { ...draft.perGpu };
    if (next) perGpu[gpuId] = next;
    else delete perGpu[gpuId];
    set({ perGpu });
  }
  return <Panel title="Set the GPU layout" subtitle="How jobs may share each GPU. Choose one layout for all, then change single GPUs if needed.">
    <div className="grid gap-2.5 sm:grid-cols-2 xl:grid-cols-4" role="group" aria-label="Layout for all chosen GPUs">{MODES.map(o => {
      const off = o.mode === 'mig' && !table;
      return <button key={o.mode} type="button" disabled={off} aria-pressed={draft.layout.mode === o.mode} onClick={() => set({ layout: { mode: o.mode, mig: [] }, perGpu: {} })}
        className={cn(option(draft.layout.mode === o.mode), 'disabled:cursor-not-allowed')}>
        <strong className="text-[13px]">{o.title}</strong><p className="mt-1 text-[12px] text-muted">{off ? 'None of these GPUs support MIG.' : o.note}</p></button>;
    })}</div>
    {draft.layout.mode === 'mig' && <div className="mt-3"><MigEditor label="all GPUs" table={table} value={draft.layout.mig} onChange={mig => set({ layout: { mode: 'mig', mig } })} /></div>}
    <div className="mt-4 grid gap-2">{nodes.map(n => <details key={n.id} className="rounded-xl border border-border bg-panel-2 p-3">
      <summary className="cursor-pointer text-[13px] font-semibold"><span className="break-all font-mono">{n.id}</span>: set single GPUs ({n.gpus.length})</summary>
      <div className="mt-3 grid gap-3">{n.gpus.map(g => {
        const own = draft.perGpu[g.id], mig = context.mig[g.catalog_id ?? ''];
        return <div key={g.id} className="grid gap-2 border-t border-border pt-3 first:border-0 first:pt-0 md:grid-cols-[minmax(0,1fr)_minmax(0,1.4fr)]">
          <label>GPU {g.index ?? g.id}, now {layoutText(g.sharing, g.mig_layout)}
            <select value={own ? own.mode : 'all'} onChange={e => change(g.id, e.target.value === 'all' ? null : e.target.value === 'keep' ? KEEP : { mode: e.target.value as Layout['mode'], mig: [] })}>
              <option value="all">Same as above</option><option value="keep">Keep as it is</option><option value="whole">Whole GPU</option><option value="fraction">Fractions</option>{mig && <option value="mig">MIG slices</option>}</select></label>
          {own?.mode === 'mig' && <MigEditor label={`GPU ${g.id}`} table={mig} value={layoutOf(draft, g.id).mig} onChange={next => change(g.id, { mode: 'mig', mig: next })} />}</div>;
      })}</div></details>)}</div>
  </Panel>;
}

function MigEditor({ label, table, value, onChange }: { label: string; table: Record<string, MigProfile> | undefined; value: string[]; onChange: (slices: string[]) => void }) {
  const room = migRoom(table, value);
  return <div role="group" aria-label={`MIG slices for ${label}`} className="grid content-start gap-2 text-[12.5px]">
    <div className="flex flex-wrap gap-1.5">{!value.length ? <span className="text-muted">No slices yet.</span> : value.map((name, i) =>
      <button key={i} type="button" aria-label={`Remove slice ${name}`} onClick={() => onChange(value.filter((_, at) => at !== i))}
        className="flex items-center gap-1.5 rounded-lg border border-primary-line bg-primary-soft px-2 py-1 font-mono font-semibold">{name}<Trash2 size={12} aria-hidden="true" /></button>)}</div>
    <div className="flex flex-wrap items-center gap-1.5">{!room.length ? <span className="text-muted">The GPU is full.</span> : <><span className="text-muted">Add:</span>{room.map(name =>
      <button key={name} type="button" aria-label={`Add slice ${name}`} onClick={() => onChange([...value, name])}
        className="rounded-lg border border-border bg-raised px-2 py-1 font-mono hover:border-border-strong">+ {name}</button>)}</>}</div>
  </div>;
}

const gpusText = (v: number | undefined) => v == null ? '—' : v < 0 ? 'unlimited' : num(v, 2);
const QUOTA_FIELDS = [['quota', 'Quota (GPUs)'], ['limit', 'Limit (GPUs)'], ['weight', 'Weight']] as const;

function QuotaStep({ draft, context, set }: StepProps) {
  return <Panel title="Set project quotas" subtitle="Quota is guaranteed, limit is the most a project can ever use, weight is its share of idle GPUs. They count over all pools.">
    {!context.projects.length ? <Empty title="No projects yet">You can still build the pool, and set quotas here once a project exists.</Empty>
      : !context.admin ? <><Notice type="info">Only an administrator can change quotas. You can continue without changing them.</Notice>
        <ul className="stack mt-3 text-[13px]">{context.projects.map(p => <li key={p.id} className="flex flex-wrap justify-between gap-x-3"><span>{p.name}</span>
          <span className="tabular-nums text-muted">quota {gpusText(p.queue?.quota)} · limit {gpusText(p.queue?.limit)} · weight {num(p.queue?.weight, 2)}</span></li>)}</ul></>
      : <div className="grid gap-3">{context.projects.map(p => {
        const text = draft.quotas[p.id] ?? { quota: String(p.queue?.quota ?? 0), limit: String(p.queue?.limit ?? -1), weight: String(p.queue?.weight ?? 1) };
        return <div key={p.id} role="group" aria-label={p.name} className="grid items-end gap-3 rounded-xl border border-border bg-panel-2 p-3 sm:grid-cols-[minmax(0,1.3fr)_repeat(3,minmax(0,1fr))]">
          <div className="pb-2"><strong className="text-[13px]">{p.name}</strong><small className="block">{p.slug}</small></div>
          {QUOTA_FIELDS.map(([key, name]) => <label key={key}>{name}<input type="number" step="any" min={key === 'weight' ? 0 : -1} aria-label={`${name}, ${p.name}`} value={text[key]}
            onChange={e => set({ quotas: { ...draft.quotas, [p.id]: { ...text, [key]: e.target.value } } })} /></label>)}</div>;
      })}<small>-1 means unlimited. Parts of a GPU are allowed, for example 0.5.</small></div>}
  </Panel>;
}

const KIND: Record<string, string> = { pool: 'Pool', node: 'Node', gpu: 'GPU', kubernetes: 'Scheduler of pool', quota: 'Project' };

function ChangeList({ changes }: { changes: Change[] }) {
  return <ul className="stack">{changes.map(c => <li key={c.kind + c.target} className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-0.5 text-[13px]">
    <span>{KIND[c.kind] ?? c.kind} <strong className="break-all font-mono text-[12.5px]">{c.target}</strong></span>
    <span className="text-text-2"><span className="text-muted">{c.before}</span> → <strong>{c.after}</strong></span></li>)}</ul>;
}

function ReviewStep({ result, working, failure, onPreview, onApply }: { result: Result | null; working: 'preview' | 'apply' | null; failure: string; onPreview: () => void; onApply: () => void }) {
  return <>
    <Panel title="Review the changes" subtitle="Nothing is saved yet. Apply saves all of these changes together, or none of them."
      action={<Button size="sm" disabled={!!working} onClick={onPreview}><RefreshCw size={14} aria-hidden="true" />New preview</Button>}>
      {failure ? <Notice>{failure}</Notice> : !result ? <Loading label="Checking the plan" />
        : !result.changes.length ? <Empty title="Nothing to change">The nodes, GPUs and quotas already look like this.</Empty> : <ChangeList changes={result.changes} />}
      {!!result?.warnings.length && <div className="mt-3 grid gap-2">{result.warnings.map(text => <Notice key={text} type="info">{text}</Notice>)}</div>}
      <div className="button-row mt-3"><Button variant="primary" size="lg" disabled={!!working || !result?.changes.length} onClick={onApply}>
        <Rocket size={16} aria-hidden="true" />{working === 'apply' ? 'Applying…' : 'Apply changes'}</Button></div>
    </Panel>
    {result && <Panel title="Kubernetes YAML" subtitle="What the platform will keep on the cluster after these changes. Read-only: the platform applies it itself."
      action={result.manifests ? <CopyButton text={result.manifests} label="Copy YAML" /> : undefined}>
      {!result.kubernetes && <p className="mb-2 text-[12.5px] text-muted">The built-in scheduler runs this pool, so its nodes are not sent to Kubernetes.</p>}
      {result.manifests ? <pre tabIndex={0} role="region" aria-label="Kubernetes YAML" className="max-h-96 overflow-auto rounded-lg bg-panel-2 p-3 font-mono text-[12px] leading-relaxed">{result.manifests}</pre>
        : <p className="text-[12.5px] text-muted">No pool uses Kubernetes, so there is nothing to show.</p>}
    </Panel>}
  </>;
}

const SYNC: Record<string, { tone: Tone; text: string }> = {
  present: { tone: 'green', text: 'on the cluster' },
  missing: { tone: 'gold', text: 'waiting to be created' },
  unknown: { tone: 'slate', text: 'waiting for an answer from the cluster' },
  conflict: { tone: 'red', text: 'not created: something PACT did not create has this name' },
};

function Applied({ result, context, onAgain }: { result: Result; context: Context; onAgain: () => void }) {
  const { data: cluster, error } = useV2<Cluster>(result.kubernetes ? '/k8s/status' : null, 3000);
  const top = useRef<HTMLDivElement>(null);
  useEffect(() => top.current?.focus(), []);
  const problem = cluster?.error || cluster?.cluster_error || (cluster && !cluster.kubectl ? 'kubectl was not found on the server.' : '');
  const parts = [
    { title: 'Nodes', rows: context.nodes.filter(n => n.pool === result.pool).map(n => [n.id, cluster?.nodes[n.id] ?? 'unknown']) },
    { title: 'Queues', rows: Object.entries(cluster?.queues ?? {}) },
  ];
  return <div ref={top} tabIndex={-1} className="grid gap-4 outline-none">
    <Notice type="success">Saved. Pool {result.pool} is set up in PACT{result.kubernetes ? '; the cluster follows by itself' : ' and ready to use'}.</Notice>
    <Panel title="Saved changes" subtitle="Each one is in the audit log. To undo, build again with the old values, shown before the arrow.">
      <ChangeList changes={result.changes} />
      <div className="button-row mt-3"><Button variant="primary" onClick={onAgain}>Build another pool</Button><LinkButton to="/control">Open Control room</LinkButton></div></Panel>
    {result.kubernetes && <Panel title="On the cluster" subtitle="Checked live. If the cluster cannot be reached, your changes are kept and the platform tries again by itself.">
      {error && <Notice>{error.message}</Notice>}
      {problem && <Notice type="info">The cluster is not in step yet: {problem}</Notice>}
      {!cluster && !error ? <Loading label="Asking the cluster" /> : <div className="grid gap-4 md:grid-cols-2">{parts.map(part => <div key={part.title}>
        <h3 className="mb-1.5 text-[12.5px] font-semibold">{part.title}</h3>
        <ul className="grid gap-1.5 text-[12.5px]">{part.rows.map(([name, state]) => <li key={name} className="flex flex-wrap items-center gap-2"><StatusDot tone={SYNC[state]?.tone ?? 'slate'} />
          <span className="break-all font-mono">{name}</span><span className="text-muted">{SYNC[state]?.text ?? state}</span></li>)}</ul></div>)}</div>}
    </Panel>}
  </div>;
}
