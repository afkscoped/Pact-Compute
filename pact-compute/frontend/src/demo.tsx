import CpuDemo from './cpuDemo';
import { useState } from 'react';
import { Page, Notice } from './shared';
import { Card } from './ui';
import { useV2, ago, type Fleet } from './v2';
import { settle } from './settle';
import commands from './demoCommands';

const credit = (mc:number) => Number((mc/100000).toFixed(5)) + ' cr';
type Bills = { jobs:number; billable_mc:number; posted_cents:number; unposted_mc:number; grouped_once_cents:number };
type Contract = { id:string; state:string; namespace:string; ceiling_mc:number; units:{accepted:number; refunded:number; disputed:number} };
type Ledger = { reconcile:{ok:boolean}; projects:{id:string;name:string;held_mc:number;available_mc:number}[] };
const stops = [
  ['01','Submit work','/compute','Choose a simulated pool. Preview explains eligibility before allocation.'],
  ['02','Cluster and slicing','/compute/cluster','Compare whole devices and shares. Logical capacity does not prove hardware isolation.'],
  ['03','Verify a decision','/lab/checks','Change one rule. Follow the matched words, state transitions and six checks. Missing evidence stays unknown.'],
  ['04','Investigate collusion','/lab/collusion','Inspect the probe and sample count. An alert prompts review, it does not establish intent.'],
  ['05','Private images','/compute/images','Show the input and placement requirements only. A preview is not a completed inference.'],
  ['06','Replay the evidence','/lab/evidence','Play the archived trace. Compare the baseline, workload and unfinished count before comparing speed.'],
];

function Billing() {
  const [accepted,setAccepted] = useState(90);
  const [refunded,setRefunded] = useState(5);
  const s = settle(accepted,refunded);
  const {data:archive,error} = useV2<{bills:Bills}>('/work/compare');
  const {data:ledger,error:ledgerError} = useV2<Ledger>('/work/sandbox',15000);
  const {data:contracts,error:contractError} = useV2<Contract[]>('/work/contracts',15000);
  const b = archive?.bills;
  return <>
    <Card className="grid gap-5 p-5 lg:grid-cols-2">
      <div className="grid gap-3">
        <h2 className="text-lg font-semibold">Useful work · billing sandbox</h2>
        <p>Modelled contract · up to 120 rows at 0.10 credits each. No wallet changes.</p>
        <label>Accepted rows · {accepted}
          <input className="w-full" type="range" min="0" max="120" value={accepted} onChange={e=>{const a=Number(e.target.value); setAccepted(a); setRefunded(Math.min(a,refunded));}} />
        </label>
        <label>Refunded rows · {refunded}
          <input className="w-full" type="range" min="0" max={accepted} value={refunded} onChange={e=>setRefunded(Number(e.target.value))} />
        </label>
        <div className="flex flex-wrap gap-4">{([['Partial delivery',90,5],['All accepted',120,0],['All rejected',0,0],['Full refund',90,90]] as const).map(([label,a,r])=>
          <button key={label} className="rounded-lg border border-border px-3 py-2" onClick={()=>{setAccepted(a);setRefunded(r);}}>{label}</button>)}</div>
      </div>
      <div className="grid gap-2 rounded-xl bg-panel-2 p-4">
        <p className="text-xs uppercase tracking-widest">Net charge · ({accepted} − {refunded}) × 0.10</p>
        <strong className="text-3xl tabular-nums">{credit(s.net)}</strong>
        {([['Released',s.release],['Refund',s.refund],['Producer',s.producer],['Platform',s.platform]] as const).map(([name,v])=>
          <div key={name}><div className="flex justify-between"><span>{name}</span><b>{credit(v)}</b></div>
          <div className="h-1.5 rounded bg-panel"><div className="h-full rounded bg-current" style={{width:(100*v/s.hold)+'%'}} /></div></div>)}
        <p>Held {credit(s.hold)}. Release {120-accepted} rejected rows, reverse {refunded} accepted rows, then split the remaining charge 80/20. Unallocated balance {credit(s.hold-s.release-s.refund-s.producer-s.platform)}.</p>
      </div>
    </Card>
    <div className="grid gap-3 lg:grid-cols-2">
      <Card className="space-y-2 p-4"><h2 className="font-semibold">Archived register · rounding effect</h2>
        {error ? <Notice>{error.message}</Notice> : b ? <>
          <p>{b.jobs} jobs accrued {b.billable_mc} millicents. Per-job flooring posted {b.posted_cents} cents. Flooring once after grouping would post {b.grouped_once_cents} cents.</p>
          <p>Unposted = {b.billable_mc} − {b.posted_cents} × 1,000 = {b.unposted_mc} millicents. Grouping changes rounding, not the work performed. No retroactive credit.</p>
        </> : 'Loading register…'}
      </Card>
      <Card className="space-y-2 p-4"><h2 className="font-semibold">Current sandbox · journal {ledgerError ? 'unavailable' : ledger ? ledger.reconcile.ok ? 'balanced' : 'mismatch' : 'pending'}</h2>
        {ledger?.projects.map(p=><p key={p.id}>{p.name} · held {credit(p.held_mc)} · available {credit(p.available_mc)}</p>)}
        {contractError ? <Notice>{contractError.message}</Notice> : contracts?.length===0 ? <p>No contracts visible. The calculator above is independent of this journal.</p> : contracts?.map(c=><p key={c.id}>{c.namespace} · {c.id.slice(0,8)} · {c.state} · cap {credit(c.ceiling_mc)} · {c.units.accepted} accepted / {c.units.refunded} refunded / {c.units.disputed} disputed</p>)}
      </Card>
    </div>
  </>;
}

function Operations() {
  const {data,error} = useV2<Fleet>('/fleet',5000,['telemetry','workload']);
  const {data:jobs} = useV2<{name:string;id:string;status:string}[]>('/workloads',15000);
  return <Card className="space-y-3 p-4">
    <h2 className="text-lg font-semibold">Operations wall · {data ? data.summary.online+' / '+data.summary.nodes+' online' : 'awaiting fleet'}</h2>
    <p>Refresh every 5 seconds. Age is the node heartbeat. Values are last reported and may be stale. A dash means unavailable.</p>
    {error && <Notice>{error.message}</Notice>}
    <div className="grid gap-2 md:grid-cols-2 xl:grid-cols-3">{data?.nodes.flatMap(n=>n.gpus.map(g=>
      <div key={g.id} className="rounded-lg bg-panel-2 p-3">
        <b>{n.name} · {g.model} #{g.index}</b>
        <p>{n.provenance} · {n.state} · {n.last_seen ? ago(n.last_seen) : 'no heartbeat'}</p>
        <p>{g.metrics?.temp_c ?? '—'} °C · {g.metrics?.power_w ?? '—'} W · {g.metrics?.mem_used_mib ?? '—'} / {g.vram_mib} MiB</p>
        <p>Health {g.health} · {g.sharing} · {g.metrics?.util ?? '—'}% busy</p>
      </div>))}</div>
    <p><a className="underline" href="#/platform/health">Inspect health checks</a> · <a className="underline" href="#/platform/scheduler">Explain scheduler choices</a> · <a className="underline" href="#/machines">Producer view</a></p>
    <p>Open a job for its evidence and work journal sandbox</p>
    <div className="flex flex-wrap gap-3">{jobs?.slice(0,7).map(j=><a className="underline" key={j.id} href={'#/platform/workloads/'+j.id}>{j.name} · {j.status}</a>)}</div>
  </Card>;
}

export default function Demo({role}:{role:string}) {
  const [query,setQuery] = useState('submit');
  return <Page title="Demo walkthrough" subtitle="PACT Compute · Follow a request from placement to proof and payment. Each explanation uses local rules or recorded evidence.">
    <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">{stops.map(([number,title,path,why])=>
      <a key={path} href={'#'+path} className="rounded-xl border border-border bg-panel p-4 hover:bg-panel-2">
        <span className="font-mono text-xs text-muted">{number} / 06</span>
        <h2 className="my-1 font-semibold">{title} →</h2><p className="text-sm text-muted">{why}</p>
      </a>)}</div>
    <CpuDemo />
    <Billing />
    {['admin','operator'].includes(role) && <Operations />}
    <Card className="p-4"><details><summary className="cursor-pointer font-semibold">CLI reference · search commands and flags</summary>
      <p>Generated from the platform parser. Syntax only. Roles and device permissions still apply. Skip load-mix on three nodes.</p>
      <label>Search syntax<input value={query} onChange={e=>setQuery(e.target.value)} /></label>
      {commands.filter(([,usage])=>usage.toLowerCase().includes(query.toLowerCase())).map(([name,usage])=><pre className="my-2 whitespace-pre-wrap break-words rounded bg-panel-2 p-3" key={name}>{usage}</pre>)}
    </details></Card>
  </Page>;
}
