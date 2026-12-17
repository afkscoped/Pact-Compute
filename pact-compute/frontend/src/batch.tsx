import { useState } from 'react';
import { credits, send, useV2 } from './v2';
import { PoolSelect } from './pools';
import { Button } from './ui';

type Plan = { mode: string; digest: string; hold: number; exclusions: {node: string; reason: string}[];
  shards: {node: string; start: number; end: number; outlook: string; hold: number; job?: string}[] };

function Shard({ id }: { id: string }) {
  const { data } = useV2<{status: string; charged_cents: number; provenance: string}>('/workloads/' + id, 3000, ['workload','meter']);
  return <a className="underline" href={'#/platform/workloads/' + id}>{data ? data.status + ' · ' + credits(data.charged_cents) + ' cr' : 'Open job'}</a>;
}

export function BatchRequest({project}: {project: string}) {
  const [form, change] = useState({pool:'twin', mode:'simulated', workers:2, rows:16, profile:'whole'});
  const [id, identify] = useState('');
  const [plan, show] = useState<Plan>();
  const [busy, wait] = useState(false);
  const [error, warn] = useState('');
  const submitted = !!plan?.shards[0]?.job;
  function set(patch: Partial<typeof form>) {
    change({...form,...patch}); show(undefined); warn('');
  }
  async function run(commit: boolean) {
    wait(true); warn('');
    const request_id = commit ? id : crypto.randomUUID().replaceAll('-', '');
    identify(request_id);
    try {
      show(await send<Plan>('POST', commit ? '/batch/submit' : '/batch/preview',
        {...form, project_id:project, request_id, digest:commit ? plan?.digest : undefined}));
    } catch(e) { warn((e instanceof Error ? e.message : String(e)) + (commit ? ' Check Workloads before retrying.' : '')); }
    finally { wait(false); }
  }
  return <details className="rounded-lg border border-border p-4">
    <summary className="font-semibold">Distribute a synthetic embedding batch</summary>
    <p className="my-2 text-sm">Uses the selected project. Each worker receives distinct generated rows. Jobs start independently. Physical mode sends generated embeddings to the hub and requests a separate replay per shard. Download requires exact output agreement. No uploaded inputs are sent.</p>
    <fieldset disabled={busy || submitted} className="grid gap-3 md:grid-cols-3">
      <label>Execution<select value={form.mode} onChange={e => set({mode:e.target.value, pool:e.target.value === 'real' ? 'campus':'twin', profile:'whole'})}>
        <option value="simulated">Simulation</option><option value="real">Physical · owner opt-in</option></select></label>
      <label>Pool<PoolSelect value={form.pool} onChange={pool => set({pool})}/></label>
      <label>GPU per worker<select value={form.profile} onChange={e => set({profile:e.target.value})}>
        <option value="whole">Whole</option>{form.mode === 'simulated' && <option value="fraction-0.5">Half</option>}</select></label>
      <label>Workers<input type="number" min="1" max="5" value={form.workers} onChange={e=>set({workers:+e.target.value})}/></label>
      <label>Total rows<input type="number" min="1" max="128" value={form.rows} onChange={e=>set({rows:+e.target.value})}/></label>
      <Button disabled={!project || busy || submitted} onClick={()=>void run(false)}>Preview distribution</Button>
    </fieldset>
    {error && <p role="alert">{error}</p>}
    {plan && <div className="mt-3 space-y-2"><strong>{plan.mode} · combined reservation {credits(plan.hold)} cr</strong>
      {plan.shards.map(s => <p key={s.node}>{s.node} · rows {s.start}–{s.end-1} · {credits(s.hold)} cr · {s.job ? <Shard id={s.job}/> : s.outlook}</p>)}
      {plan.exclusions.map(e => <p key={e.node}>{e.node} excluded · {e.reason}</p>)}
      {submitted ? <Button onClick={()=>set({})}>New preview</Button> :
        <Button disabled={busy} onClick={()=>void run(true)}>Submit {plan.mode} batch</Button>}
    </div>}
  </details>;
}
