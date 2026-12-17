// My machines (GPU owners): is my machine connected, busy, trusted, and what has it earned? Plus how to connect one.
import { useState } from 'react';
import { Check, Copy, Plug, Server, ShieldCheck, Thermometer, Zap } from 'lucide-react';
import { Empty, Notice, num, Page, Panel, Status } from './shared';
import { Card } from './ui';
import { Badge, Meter, SectionTitle, Sparkline, Stat, StatusDot, type Tone } from './ui/kit';
import { cn } from './lib/cn';
import { ago, credits, useV2, type Gpu, type GpuMetrics, type Me, type NodeDetail, type NodeRow } from './v2';

export const nodeTone = (state: string): Tone => state === 'ready' ? 'green' : ['draining', 'burn-in', 'maintenance'].includes(state) ? 'gold'
  : ['offline', 'lost', 'failed'].includes(state) ? 'red' : 'slate';

export function MachinesHome({ role }: { role: string }) {
  const { data: me, error } = useV2<Me>('/me', 5000, ['telemetry', 'workload']);
  const nodes = me?.nodes ?? [];
  const gpus = nodes.flatMap(n => n.gpus);
  const busy = gpus.filter(g => g.workloads?.length || (g.metrics?.util ?? 0) > 20).length;
  const ops = ['admin', 'operator'].includes(role);
  return <Page title="My GPUs" subtitle="The machines you lend to the platform: whether they are connected, what is running on them, how far they are trusted and what they have earned.">
    <Card className="space-y-2 p-4">
      <h2 className="font-semibold">Bookings and sharing limits</h2>
      <p><a href="#/bookings" className="underline">Exchange bookings</a> · <a href="#/credits" className="underline">Credit history</a> · <a href="#/platform/agreements" className="underline">Platform agreements</a></p>
      <p>Exchange reservations and platform allocations are separate. Earnings below come from the machine record. A listed share does not guarantee unused memory.</p>
      {nodes.flatMap(n=>n.gpus.map(g=><p key={g.id}>{n.name} #{g.index} · {g.sharing} · {g.vram_mib} MiB total · {g.mig_layout?.join(', ') || 'no MIG layout reported'} · {g.workloads?.map(w=>w.name+' ('+w.units+' units, '+w.status+')').join(', ') || 'no allocations reported'}</p>))}
    </Card>
    {error && <Notice>{error.message}</Notice>}
    <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
      <Stat label="Machines online" value={me ? `${nodes.filter(n => n.state === 'ready').length} / ${nodes.length}` : '—'} tone={nodes.some(n => n.state !== 'ready') ? 'gold' : nodes.length ? 'green' : undefined} icon={<Server size={15} />} />
      <Stat label="GPUs" value={me ? gpus.length : '—'} hint={`${busy} busy now`} icon={<Zap size={15} />} />
      <Stat label="Average trust" value={gpus.length ? Math.round((gpus.reduce((s, g) => s + g.reputation, 0) / gpus.length) * 100) + '%' : '—'} hint="from passed and failed spot checks" icon={<ShieldCheck size={15} />} />
      <Stat label="Hottest GPU" value={gpus.some(g => g.metrics?.temp_c != null) ? num(Math.max(...gpus.map(g => g.metrics?.temp_c ?? 0)), 0) + ' °C' : '—'} hint="your temperature limit is enforced" icon={<Thermometer size={15} />} />
    </div>
    {!me ? <Card className="p-6 text-[13px] text-muted">Loading…</Card> : !nodes.length ? <ConnectGuide ops={ops} first /> : <>
      <SectionTitle count={nodes.length}>Your machines</SectionTitle>
      <div className="grid gap-4">{nodes.map(n => <MachineCard key={n.id} node={n} />)}</div>
      <ConnectGuide ops={ops} />
    </>}
  </Page>;
}

function MachineCard({ node }: { node: NodeRow }) {
  const { data: detail } = useV2<NodeDetail>(`/nodes/${node.id}`, 30000, ['meter']);
  const tone = nodeTone(node.state);
  return <Card className="p-4">
    <div className="flex flex-wrap items-center justify-between gap-3">
      <div className="flex min-w-0 items-center gap-2.5"><StatusDot tone={tone} pulse={node.state === 'ready'} label={node.state} />
        <strong className="truncate text-[14px]">{node.name || node.id}</strong><Status value={node.state} />{node.reclaimed && <Badge tone="gold">you reclaimed it</Badge>}
        {node.provenance === 'simulated' && <Badge>simulated</Badge>}</div>
      <div className="flex items-center gap-4 text-[12px] text-muted">
        <span>seen {ago(node.last_seen)}</span>{node.rtt_ms != null && <span>RTT {num(node.rtt_ms, 0)} ms</span>}
        <span className="rounded-md bg-success-soft px-2 py-0.5 font-semibold text-success">earned {detail ? credits(detail.earned_cents) : '…'} cr</span></div>
    </div>
    <p className="mt-1 text-[12px] text-muted">{node.os ?? 'OS unknown'} · driver {node.driver_version ?? '?'} · CUDA {node.cuda_version ?? '?'} · pool {node.pool}</p>
    {node.labels?.fraction_mode && <p className="text-[12px] text-muted">Fractions: {String(node.labels.fraction_mode)}</p>}
    <div className="mt-3 grid gap-3 md:grid-cols-2 xl:grid-cols-3">{node.gpus.map(g => <GpuCard key={g.id} gpu={g} />)}</div>
    {detail && detail.checks.some(c => c.state !== 'OK') && <div className="mt-3 grid gap-1">{detail.checks.filter(c => c.state !== 'OK').map(c =>
      <p key={c.id} className="flex items-center gap-2 text-[12px]"><StatusDot tone={c.state === 'CRITICAL' ? 'red' : 'gold'} /><strong>{c.service}</strong><span className="text-muted">{c.output}</span></p>)}</div>}
  </Card>;
}

function GpuCard({ gpu }: { gpu: Gpu }) {
  const { data: series } = useV2<({ at: number } & GpuMetrics)[]>(`/gpus/${gpu.id}/metrics`, 10000, ['telemetry']);
  const m = gpu.metrics ?? {};
  const util = (series ?? []).slice(-60).map(s => s.util ?? 0);
  const memTotal = (m.mem_used_mib ?? 0) + (m.mem_free_mib ?? 0);
  return <div className={cn('min-w-0 rounded-xl border bg-panel-2 p-3', gpu.sybil ? 'border-[var(--danger-line)]' : 'border-border')}>
    <div className="flex items-center justify-between gap-2"><strong className="truncate text-[13px]">GPU {gpu.index} · {gpu.model}</strong><Status value={gpu.health} /></div>
    <div className="mt-2"><Sparkline values={util} label={`Utilisation of GPU ${gpu.index} over the last minute`} /></div>
    <div className="mt-2 grid grid-cols-4 gap-1.5 text-[11.5px]">
      <div><span className="block text-muted">Busy</span><strong className="tabular-nums">{m.util != null ? num(m.util, 0) + '%' : '—'}</strong></div>
      <div><span className="block text-muted">Temp</span><strong className={cn('tabular-nums', (m.temp_c ?? 0) >= 83 && 'text-warning')}>{m.temp_c != null ? num(m.temp_c, 0) + '°' : '—'}</strong></div>
      <div><span className="block text-muted">Power</span><strong className="tabular-nums">{m.power_w != null ? num(m.power_w, 0) + ' W' : '—'}</strong></div>
      <div><span className="block text-muted">Memory</span><strong className="tabular-nums">{memTotal ? num((m.mem_used_mib ?? 0) / 1024, 1) + '/' + num(memTotal / 1024, 0) : '—'}</strong></div>
    </div>
    <div className="mt-2 flex items-center gap-2 text-[11.5px] text-muted"><span>trust</span><Meter value={gpu.reputation} warn={2} /><span className="tabular-nums">{num(gpu.reputation * 100, 0)}%</span>
      <span className="ml-auto">{gpu.sharing}</span></div>
    <div className="mt-2 border-t border-border pt-2 text-[12px]">{gpu.workloads?.length
      ? gpu.workloads.map(w => <a key={w.id} className="flex justify-between gap-2" href={'#/platform/workloads/' + w.id}><span className="truncate">{w.name}</span><span className="text-muted tabular-nums">{num(w.units, 2)} GPU</span></a>)
      : <span className="text-muted">idle: available to the scheduler</span>}</div>
    {gpu.sybil && <p className="mt-2 text-[11.5px] text-danger">{gpu.sybil}</p>}
  </div>;
}

function CopyLine({ text }: { text: string }) {
  const [copied, setCopied] = useState(false);
  return <div className="flex items-center gap-2 rounded-lg bg-panel-2 px-3 py-2 font-mono text-[12px]"><code className="min-w-0 flex-1 truncate">{text}</code>
    <button type="button" aria-label="Copy command" className="text-muted hover:text-text" onClick={() => { void navigator.clipboard.writeText(text).then(() => { setCopied(true); window.setTimeout(() => setCopied(false), 1500); }).catch(() => undefined); }}>
      {copied ? <Check size={14} /> : <Copy size={14} />}</button></div>;
}

function ConnectGuide({ ops, first = false }: { ops: boolean; first?: boolean }) {
  return <Panel title="Connect a GPU" subtitle="Your machine connects out to the platform over HTTPS; nothing on it is opened to the internet. You can reclaim it at any time.">
    {first && <Empty title="No machines yet" icon={<Plug size={22} />}>Follow the steps below on the computer with the NVIDIA GPU. It appears here as soon as the agent registers.</Empty>}
    <ol className="grid grid-cols-[minmax(0,1fr)] gap-3 text-[13px]">
      <li><strong>1. Check the driver.</strong> <span className="text-muted">In PowerShell or WSL:</span><CopyLine text="nvidia-smi" /></li>
      <li><strong>2. Install the agent</strong> <span className="text-muted">(from the project folder; CUDA PyTorch is about 3 GB):</span>
        <CopyLine text="python -m venv .venv-agent; .\.venv-agent\Scripts\pip install -r deploy\agent\requirements-agent.txt" />
        <CopyLine text="pip install torch torchvision --index-url https://download.pytorch.org/whl/cu128" /></li>
      <li><strong>3. Check the machine.</strong><CopyLine text=".\scripts\pact-agent.ps1 doctor" /></li>
      <li><strong>4. Register with a one-time join token</strong> <span className="text-muted">{ops ? '(create one under Whole fleet → Enroll a real GPU; it shows the exact command and then waits for your machine).' : '(ask an administrator for one; it is shown once).'}</span>
        <CopyLine text={`.\\scripts\\pact-agent.ps1 enroll --server ${location.origin} --token <join-token>`} /></li>
      <li><strong>5. Benchmark, then run it</strong> <span className="text-muted">(the benchmark is the GPU's passport; keep run going):</span>
        <CopyLine text=".\scripts\pact-agent.ps1 benchmark" /><CopyLine text=".\scripts\pact-agent.ps1 run" /></li>
      <li><strong>Need your GPU back?</strong> <span className="text-muted">Running work checkpoints and moves elsewhere:</span><CopyLine text=".\scripts\pact-agent.ps1 reclaim on" /></li>
    </ol>
    {ops && <p className="mt-3"><a className="button secondary" href="#/platform/fleet">Create a join token</a></p>}
    <p className="mt-3 text-[12px] text-muted">Full guide: deploy/agent/README.md. Teammates outside the campus network join over the team's Tailscale network.</p>
  </Panel>;
}
