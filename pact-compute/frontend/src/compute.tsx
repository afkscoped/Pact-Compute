// My compute (consumers, researchers, anyone who runs work): a live home and the request-a-GPU wizard.
import { BatchRequest } from './batch';
import { NodeSelect, PoolSelect } from './pools';
import { useEffect, useMemo, useState } from 'react';
import { ArrowRight, Boxes, Check, Clock3, Coins, Cpu, Gauge, Layers, Plus, Rocket, Terminal } from 'lucide-react';
import { toast } from 'sonner';
import { date, Empty, Notice, num, pct, Page, Panel, Status } from './shared';
import { Button, Card } from './ui';
import { Badge, Meter, QuotaBar, Ring, SectionTitle, Stat, StatusDot, type Tone } from './ui/kit';
import { cn } from './lib/cn';
import { ApiError, credits, hoursText, send, useV2, v2, type Estimate, type Me, type ProjectCredits, type Template, type Workload } from './v2';

const WAITING = ['pending', 'suspended'];
export const statusTone = (status: string): Tone => status === 'running' ? 'green' : ['pending', 'admitted', 'starting', 'suspended'].includes(status) ? 'gold'
  : ['failed', 'preempted'].includes(status) ? 'red' : status === 'succeeded' ? 'blue' : 'slate';

export function ComputeHome({ role }: { role: string }) {
  const { data: me } = useV2<Me>('/me');
  const { data: active, error } = useV2<Workload[]>('/workloads?status=active', 4000, ['workload', 'meter']);
  const { data: recent } = useV2<Workload[]>('/workloads?limit=12', 15000, ['workload']);
  const { data: projects } = useV2<ProjectCredits[]>('/projects', 30000, ['meter']);
  const running = (active ?? []).filter(w => !WAITING.includes(w.status));
  const waiting = (active ?? []).filter(w => WAITING.includes(w.status));
  const units = running.reduce((sum, w) => sum + w.units, 0);
  const balance = (projects ?? []).reduce((sum, p) => sum + p.credits.balance_cents - p.credits.held_cents, 0);
  const burn = (projects ?? []).reduce((sum, p) => sum + p.credits.burn_cents_per_hour, 0);
  const finished = (recent ?? []).filter(w => !['pending', 'admitted', 'starting', 'running', 'suspended', 'preempting', 'suspending', 'stopping'].includes(w.status)).slice(0, 6);
  const noProjects = me && !me.projects.length && role !== 'admin';
  return <Page title="My compute" subtitle="Your GPU work at a glance: what is running, what is waiting and why, and how long your credits last at today's rate."
    action={<a className="button primary" href="#/compute/request"><Plus size={16} />Request a GPU</a>}>
    {error && <Notice>{error.message}</Notice>}
    {noProjects && <Notice type="info">You are not in a project yet, so you cannot run work. Ask an administrator to add you to one; it then appears here.</Notice>}
    <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
      <Stat label="Running" value={active ? running.length : '—'} hint={`${num(units, 2)} GPU units in use`} tone={running.length ? 'green' : undefined} icon={<Rocket size={15} />} />
      <Stat label="Waiting" value={active ? waiting.length : '—'} hint={waiting[0]?.pending_reason?.code ?? 'nothing queued'} tone={waiting.length ? 'gold' : undefined} icon={<Clock3 size={15} />} />
      <Stat label="Credits available" value={projects ? credits(balance) : '—'} hint={`across ${projects?.length ?? 0} project(s), after holds`} icon={<Coins size={15} />} />
      <Stat label="Spending now" value={projects ? credits(burn) + ' cr/h' : '—'} hint={burn > 0 && balance > 0 ? `lasts about ${hoursText((balance / burn) * 3600)}` : 'not spending'} icon={<Gauge size={15} />} />
    </div>
    <SectionTitle count={active?.length} action={<a href="#/platform/workloads" className="text-[12.5px] font-semibold">All workloads</a>}>Active work</SectionTitle>
    {!active ? <Card className="p-6 text-[13px] text-muted">Loading…</Card> : !active.length
      ? <Card className="grid place-items-center gap-3 p-8 text-center"><span className="grid h-11 w-11 place-items-center rounded-xl bg-primary-soft text-primary"><Cpu size={20} /></span>
        <div><strong className="text-[14px]">Nothing running</strong><p className="mt-1 text-[13px] text-muted">Pick a workload, a GPU size and a time limit. You see the price and the expected wait before anything is held.</p></div>
        <a className="button primary" href="#/compute/request">Request a GPU<ArrowRight size={15} /></a></Card>
      : <div className="grid gap-3 md:grid-cols-2 2xl:grid-cols-3">{active.map(w => <JobCard key={w.id} w={w} />)}</div>}
    <div className="content-grid">
      <Panel title="Credits by project" subtitle="Balance after holds, spending over the last 15 minutes and when it runs out at that rate.">
        {!projects ? <p className="muted">Loading…</p> : !projects.length ? <Empty title="No projects yet" /> : <div className="stack">{projects.map(p => {
          const left = p.credits.balance_cents - p.credits.held_cents;
          return <div key={p.id} className="grid gap-1.5">
            <div className="flex items-baseline justify-between gap-2 text-[13px]"><strong>{p.name}</strong><span className="tabular-nums">{credits(left)} cr</span></div>
            <Meter wide value={p.credits.balance_cents > 0 ? p.credits.held_cents / p.credits.balance_cents : 0} warn={0.8} />
            <small>{credits(p.credits.held_cents)} held for running work · {credits(p.credits.burn_cents_per_hour)} cr/h · {p.credits.balance_cents <= 0 ? 'no credits: ask your project lead'
              : p.credits.exhausted_at ? `runs out ${date(p.credits.exhausted_at)}` : 'not spending'}</small>
          </div>;
        })}</div>}
      </Panel>
      <Panel title="Recently finished" subtitle="Your last finished, failed or cancelled workloads and what they cost.">
        {!recent ? <p className="muted">Loading…</p> : !finished.length ? <Empty title="Nothing finished yet" /> : <ul className="stack">{finished.map(w =>
          <li key={w.id} className="flex items-center justify-between gap-3 text-[13px]">
            <a href={'#/platform/workloads/' + w.id} className="min-w-0 truncate font-semibold">{w.name}</a>
            <span className="flex shrink-0 items-center gap-2"><Status value={w.status} /><span className="tabular-nums text-muted">{credits(w.charged_cents)} cr</span></span></li>)}</ul>}
      </Panel>
    </div>
    {role === 'admin' && <Panel title="Admin CLI" subtitle="The pact CLI uses the same API as this console: submit, follow and verify work from a script.">
      <pre className="overflow-auto rounded-lg bg-panel-2 p-3 font-mono text-[12px] leading-relaxed">{`pact login --server ${location.origin} -u ${me?.username ?? '<you>'}
pact submit resnet50-train --project <project> --profile fraction-0.5 --hours 1
pact jobs            # your work and why anything waits
pact verify <job-id> # receipts, challenges, physics, fingerprint`}</pre>
      <p className="mt-2 flex items-center gap-1.5 text-[12px] text-muted"><Terminal size={13} />scripts/pact.ps1 on Windows, scripts/pact.sh on Linux and WSL.</p>
    </Panel>}
  </Page>;
}

function JobCard({ w }: { w: Workload }) {
  const tone = statusTone(w.status);
  return <a href={'#/platform/workloads/' + w.id} className="group block min-w-0 rounded-card border border-border bg-panel p-4 text-text shadow-card transition-colors hover:border-primary-line">
    <div className="flex items-start gap-3">
      <Ring value={w.progress?.fraction} label={'Progress of ' + w.name} />
      <div className="min-w-0 flex-1">
        <div className="flex items-center gap-2"><StatusDot tone={tone} pulse={w.status === 'running'} /><strong className="truncate text-[13.5px]">{w.name}</strong></div>
        <p className="mt-0.5 truncate text-[12px] text-muted">{w.template} · {w.count} × {w.profile} · {w.project}</p>
      </div>
      <Badge tone={tone}>{w.status}</Badge>
    </div>
    {w.pending_reason ? <p className="mt-3 rounded-lg bg-warning-soft px-2.5 py-1.5 text-[12px] text-warning"><strong>{w.pending_reason.code}</strong>: {w.pending_reason.message}</p>
      : <div className="mt-3 grid grid-cols-3 gap-2 text-[12px]">
        <div><span className="block text-muted">Runtime</span><strong className="tabular-nums">{hoursText(w.runtime_s)}</strong></div>
        <div><span className="block text-muted">{w.progress?.metric ?? 'Progress'}</span><strong className="tabular-nums">{w.progress?.value != null ? num(w.progress.value, 1) : w.progress?.fraction != null ? pct(w.progress.fraction) : '—'}</strong></div>
        <div><span className="block text-muted">Charged</span><strong className="tabular-nums">{credits(w.charged_cents)} cr</strong></div>
      </div>}
    {w.over_quota && <p className="mt-2 text-[11.5px] text-warning">On borrowed capacity: cheaper, but may be reclaimed (it resumes from a checkpoint).</p>}
  </a>;
}

// ------------------------------------------------------------------------------------------------ request wizard

const SIZES: { profile: string; title: string; note: string }[] = [
  { profile: 'whole', title: 'Whole GPU', note: 'All of one GPU: memory and compute.' },
  { profile: 'fraction-0.5', title: 'Half a GPU', note: 'Shares a GPU with one other job.' },
  { profile: 'fraction-0.25', title: 'Quarter GPU', note: 'For notebooks, inference and small batches.' },
  { profile: 'mig-1g.10gb', title: 'MIG 1g.10gb', note: 'A hardware slice (A100/H100 only).' },
  { profile: 'mig-3g.40gb', title: 'MIG 3g.40gb', note: 'A larger hardware slice (A100 80 GB).' },
];
const STEPS = ['Workload', 'Size', 'Time and project', 'Review'];
const outlookTone: Record<Estimate['outlook'], Tone> = { now: 'green', queued: 'gold', no_capacity: 'red' };
const outlookText: Record<Estimate['outlook'], string> = { now: 'Starts now', queued: 'Will queue', no_capacity: 'Cannot run here' };

export function RequestWizard() {
  const { data: me } = useV2<Me>('/me');
  const { data: templates } = useV2<Template[]>('/templates');
  const [step, setStep] = useState(0);
  const [form, setForm] = useState({ project_id: '', template: 'embeddings', profile: 'whole', count: 1, pool: '', node_id: '', max_hours: 0.25, duration_s: 12, name: '' });
  const [quote, setQuote] = useState<Estimate | null>(null);
  const [quoteError, setQuoteError] = useState('');
  const [busy, setBusy] = useState(false);
  const probe = ['memory-stream', 'idle-hold'].includes(form.template);
  const request = { ...form, duration_s: undefined, params: probe ? { probe_version: 1, duration_s: form.duration_s } : {},
    pool: form.pool || null, node_id: form.node_id.trim() || null };
  const chosen = templates?.find(t => t.id === form.template);
  const choices = useMemo(() => (templates ?? []).filter(t => t.id !== 'trace-job' && t.id !== 'image-batch'), [templates]);
  useEffect(() => { if (me?.projects.length && !form.project_id) setForm(f => ({ ...f, project_id: me.projects[0].id })); }, [me, form.project_id]);
  useEffect(() => {
    if (!form.project_id) return;
    let current = true;
    const timer = window.setTimeout(() => {
      v2<Estimate>('/workloads/estimate', { method: 'POST', body: JSON.stringify({ ...request, name: undefined }) })
        .then(q => { if (current) { setQuote(q); setQuoteError(''); } })
        .catch(failure => { if (current) { setQuote(null); setQuoteError(failure instanceof ApiError ? failure.message : String(failure)); } });
    }, 250);
    return () => { current = false; window.clearTimeout(timer); };
  }, [form]);
  async function submit() {
    setBusy(true);
    try {
      const w = await send<Workload>('POST', '/workloads', { ...request, name: form.name || null });
      toast.success(`Submitted ${w.name}`);
      location.hash = '/platform/workloads/' + w.id;
    } catch (failure) { toast.error(failure instanceof Error ? failure.message : 'Submission failed.'); }
    finally { setBusy(false); }
  }
  const set = (patch: Partial<typeof form>) => { setQuote(null); setQuoteError(''); setForm(f => ({ ...f, ...patch })); };
  if (me && !me.projects.length) return <Page title="Request a GPU" subtitle="Choose what to run, how much GPU and for how long; see the price and the wait before anything is held.">
    <Notice type="info">You are not a member of any project yet. Ask an administrator to add you to one; then you can request GPUs here.</Notice></Page>;
  return <Page title="Request a GPU" subtitle="Choose what to run, how much GPU and for how long; see the price and the wait before anything is held.">
    <BatchRequest key={form.project_id} project={form.project_id} />
    <ol className="flex flex-wrap gap-2" aria-label="Steps">{STEPS.map((label, i) => <li key={label}>
      <button type="button" onClick={() => setStep(i)} aria-current={step === i ? 'step' : undefined}
        className={cn('flex items-center gap-2 rounded-full border px-3 py-1.5 text-[12.5px] font-semibold transition-colors',
          step === i ? 'border-primary-line bg-primary-soft text-text' : i < step ? 'border-border text-text-2' : 'border-border text-muted hover:text-text')}>
        <span className={cn('grid h-5 w-5 place-items-center rounded-full text-[11px]', i < step ? 'bg-primary text-primary-ink' : step === i ? 'bg-primary text-primary-ink' : 'bg-raised')}>{i < step ? <Check size={12} /> : i + 1}</span>{label}</button></li>)}</ol>
    <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_22rem]">
      <div className="grid content-start gap-4">
        {step === 0 && <Panel title="What do you want to run?" subtitle="Each template is real GPU code with a known metric; the platform measures it while it runs.">
          {!templates ? <p className="muted">Loading…</p> : <div className="grid gap-2.5 md:grid-cols-2">{choices.map(t =>
            <button key={t.id} type="button" onClick={() => set({ template: t.id, duration_s: 12, max_hours: ['memory-stream', 'idle-hold'].includes(t.id) ? 1 / 60 : Math.max(0.25, Math.round(((t.minutes?.[1] ?? 60) / 60) * 4) / 4) })} aria-pressed={form.template === t.id}
              className={cn('rounded-xl border p-3.5 text-left transition-colors', form.template === t.id ? 'border-primary-line bg-primary-soft' : 'border-border bg-panel-2 hover:border-border-strong')}>
              <div className="flex items-center justify-between gap-2"><strong className="text-[13px]">{t.title}</strong><Badge tone={form.template === t.id ? 'blue' : 'slate'}>{t.kind}</Badge></div>
              <p className="mt-1 text-[12px] leading-snug text-muted">{t.description}</p>
              <p className="mt-1.5 text-[11.5px] text-text-2">needs {t.min_vram_mib ? num(t.min_vram_mib / 1024, 0) + ' GB' : 'any'} · reports {t.metric}</p></button>)}</div>}
        </Panel>}
        {step === 1 && <Panel title="How much GPU?" subtitle="Smaller shares start sooner and cost less. Several GPUs run as one gang: all start together or none do.">
          <div className="grid gap-2.5 md:grid-cols-3">{SIZES.map(s => <button key={s.profile} type="button" onClick={() => set({ profile: s.profile })} aria-pressed={form.profile === s.profile}
            className={cn('rounded-xl border p-3.5 text-left transition-colors', form.profile === s.profile ? 'border-primary-line bg-primary-soft' : 'border-border bg-panel-2 hover:border-border-strong')}>
            <strong className="flex items-center gap-2 text-[13px]"><Layers size={14} />{s.title}</strong><p className="mt-1 text-[12px] text-muted">{s.note}</p></button>)}</div>
          <div className="mt-4 grid gap-3 md:grid-cols-2">
            <label>GPUs (gang size)<input type="number" min={1} max={64} value={form.count} onChange={e => set({ count: Math.max(1, Number(e.target.value) || 1) })} /></label>
            <label>Machine (optional)<NodeSelect value={form.node_id} pool={form.pool} onChange={node_id => set({ node_id })} /><small>Real or simulated. A pinned request waits for that machine. Verification runs elsewhere.</small></label>
            <label>Pool<PoolSelect value={form.pool} empty="Project's default pool" onChange={pool => set({ pool, node_id: '' })} /><small>campus = real laptop GPUs; twin = simulated A100/H100 (KWOK). Default = your project's pool.</small></label>
          </div>
        </Panel>}
        {step === 2 && <Panel title="For how long, and on whose credits?" subtitle="The time limit caps the cost: credits for the full limit are held and whatever is not used is released.">
          <div className="grid gap-3 md:grid-cols-2">
            <label>Project<select value={form.project_id} onChange={e => set({ project_id: e.target.value })}>{(me?.projects ?? []).map(p => <option key={p.id} value={p.id}>{p.name} ({p.slug})</option>)}</select></label>
            <label>Name (optional)<input maxLength={63} value={form.name} placeholder={`${form.template}-…`} onChange={e => set({ name: e.target.value })} /></label>
            {probe ? <label>Probe duration in seconds
              <input type="number" min={1} max={60} step={1} value={form.duration_s} onChange={e => set({ duration_s: Number(e.target.value) })} />
              <small>Version 1 workers accept 1 to 60 seconds. The one-minute hold includes startup. Older agents run for 12 seconds.</small>
            </label> : <label className="md:col-span-2">Time limit: <strong>{hoursText(form.max_hours * 3600)}</strong>
              <input type="range" min={0.25} max={24} step={0.25} value={form.max_hours} onChange={e => set({ max_hours: Number(e.target.value) })} className="accent-[var(--primary)]" />
              <small>{chosen?.minutes ? `Typical for this template: ${chosen.minutes[0]}–${chosen.minutes[1]} min.` : ''} It stops at the limit and keeps its last checkpoint.</small></label>}
          </div>
        </Panel>}
        {step === 3 && <Panel title="Review and submit" subtitle="Nothing is held until you submit. You can cancel at any time; unused credits come back.">
          <dl className="form-facts">
            <div><dt>Workload</dt><dd>{chosen?.title ?? form.template}</dd></div>
            <div><dt>GPU</dt><dd>{form.count} × {form.profile}{quote ? ` (${num(quote.units, 2)} GPU units)` : ''}</dd></div>
            <div><dt>Node</dt><dd>{form.node_id.trim() || 'Any eligible node'}</dd></div>
            <div><dt>Pool</dt><dd>{quote?.pool ?? (form.pool || 'project default')}</dd></div>
            <div><dt>Time limit</dt><dd>{hoursText(form.max_hours * 3600)}</dd></div>
            <div><dt>Project</dt><dd>{me?.projects.find(p => p.id === form.project_id)?.name ?? '—'}</dd></div>
            {probe && <div><dt>Probe target</dt><dd>{form.duration_s} s</dd></div>}
            <div><dt>Maximum hold on submission</dt><dd>{quote ? credits(quote.max_cost_cents) + ' cr (released if unused)' : '—'}</dd></div>
          </dl>
          {quote && !quote.affordable && <Notice>The project has {credits(quote.available_cents)} credits available and this can cost up to {credits(quote.max_cost_cents)}. Shorten the time limit or ask your lead for credits.</Notice>}
          <div className="button-row mt-3"><Button variant="primary" size="lg" disabled={busy || !form.project_id || !quote?.affordable || quote.outlook === 'no_capacity'} onClick={() => void submit()}>
            <Rocket size={16} />{busy ? 'Submitting…' : 'Submit workload'}</Button></div>
        </Panel>}
        <div className="flex justify-between">
          <Button variant="ghost" disabled={step === 0} onClick={() => setStep(s => s - 1)}>Back</Button>
          {step < 3 && <Button variant="primary" onClick={() => setStep(s => s + 1)}>Next: {STEPS[step + 1]}<ArrowRight size={15} /></Button>}
        </div>
      </div>
      <aside className="xl:sticky xl:top-20 xl:self-start"><Quote quote={quote} error={quoteError} /></aside>
    </div>
  </Page>;
}

function Quote({ quote, error }: { quote: Estimate | null; error: string }) {
  return <Panel title="Live quote" subtitle="Recomputed as you change anything, from the scheduler's current view of the pool.">
    {error ? <Notice>{error}</Notice> : !quote ? <p className="muted">Pricing…</p> : <div className="grid gap-3" aria-live="polite">
      <div className="flex items-center gap-2"><StatusDot tone={outlookTone[quote.outlook]} pulse={quote.outlook === 'now'} /><strong className="text-[14px]">{outlookText[quote.outlook]}</strong></div>
      <p className="text-[12.5px] text-text-2">{quote.message}</p>
      <div className="grid grid-cols-2 gap-2 text-[12px]">
        <div className="rounded-lg bg-panel-2 p-2.5"><span className="block text-muted">Up to</span><strong className="text-[18px] tabular-nums">{credits(quote.max_cost_cents)}</strong> cr</div>
        <div className="rounded-lg bg-panel-2 p-2.5"><span className="block text-muted">Rate</span><strong className="text-[18px] tabular-nums">{credits(quote.rate_cents_hour)}</strong> cr/h</div>
      </div>
      <small>If it runs on borrowed capacity the rate drops to {credits(quote.borrowed_rate_cents_hour)} cr/h, but it can be reclaimed. You pay only for verified time actually used.</small>
      <div className="grid gap-1.5 text-[12px]"><div className="flex justify-between"><span className="text-muted">Project queue {quote.queue.name}</span>
        <span className="tabular-nums">{num(quote.queue.used, 2)} / {quote.queue.quota < 0 ? '∞' : num(quote.queue.quota, 2)} GPU</span></div>
        <QuotaBar quota={quote.queue.quota} used={quote.queue.used + quote.units} />
        {quote.borrowed && <small className="text-warning">This request goes over the project's guaranteed quota.</small>}</div>
      <div className="grid grid-cols-3 gap-2 text-center text-[11.5px]">
        <div className="rounded-lg border border-border p-2"><strong className="block text-[15px] tabular-nums">{quote.suitable_gpus}</strong><span className="text-muted">GPUs fit</span></div>
        <div className="rounded-lg border border-border p-2"><strong className="block text-[15px] tabular-nums">{num(quote.free_units, 2)}</strong><span className="text-muted">free units</span></div>
        <div className="rounded-lg border border-border p-2"><strong className="block text-[15px] tabular-nums">{quote.waiting_ahead}</strong><span className="text-muted">ahead</span></div>
      </div>
      <div className={cn('flex items-center justify-between rounded-lg px-2.5 py-2 text-[12px]', quote.affordable ? 'bg-success-soft text-success' : 'bg-danger-soft text-danger')}>
        <span className="flex items-center gap-1.5"><Coins size={13} />Project credits available</span><strong className="tabular-nums">{credits(quote.available_cents)}</strong></div>
      <p className="flex items-center gap-1.5 text-[11.5px] text-muted"><Boxes size={12} />Pool {quote.pool ?? 'any'} · {quote.pool_gpus} ready GPU(s)</p>
    </div>}
  </Panel>;
}
