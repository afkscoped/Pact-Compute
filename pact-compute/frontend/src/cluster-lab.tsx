import { sharing } from './sharing';
import { useState } from 'react';
import { ArchiveReplay } from './archive-replay';
import { BatchRequest } from './batch';
import { SliceStudy, type Slices } from './evidence';
import { Notice, Page, Status } from './shared';
import { credits, useV2, type Me, type Workload } from './v2';

export default function ClusterLab() {
  const { data: me } = useV2<Me>('/me');
  const [selected, select] = useState('');
  const project = me?.projects.find(p => p.id === selected) ?? me?.projects[0];
  const { data, error } = useV2<Workload[]>(project ? '/workloads?limit=200&project=' + encodeURIComponent(project.id) : null, 4000, ['workload','meter']);
  const { data: report, error: sourceError } = useV2<{slicing?: Slices}>('/results/registry');
  const jobs = data?.filter(w => w.batch_id && w.project === project?.slug) ?? [];
  return <Page title="Cluster and slicing" subtitle="Preview disjoint rows on separate GPUs. Each worker has its own memory and start time.">
    <div className="space-y-4">
      {me && !me.projects.length && <Notice>You are not in a project, so there is nothing to choose here. Sign in as a researcher (for example sashank or asha) or a student with a project (priya), or ask an administrator to add you to a project on People and access.</Notice>}
      <label>Billing project<select value={project?.id ?? ''} onChange={e => select(e.target.value)}>
        {me?.projects.map(p => <option key={p.id} value={p.id}>{p.name} ({p.slug})</option>)}
      </select></label>
      {project ? <BatchRequest key={project.id} project={project.id}/> : <p>Join a funded project to request workers. The comparisons below are available without submitting a job.</p>}
      <h2>Batch activity</h2>
      <p>Shards among the latest 200 project jobs. Open one for the entire batch, verification and billing.</p>
      {error ? <p role="alert">Could not read workloads.</p> : !jobs.length && <p>No recent shards to display.</p>}
      {jobs.map(w => <div key={w.id} className="flex flex-wrap items-center gap-3">
        <a className="underline" href={'#/platform/workloads/'+w.id}>{w.name}</a>
        <Status value={w.status}/> {w.provenance || 'Awaiting placement'} · {credits(w.charged_cents)} cr
      </div>)}
      <a className="underline" href="#/compute/request">Request a single job</a>
      <h2>Compare virtual capacity and replay recordings</h2>
      <p>These reference runs use separate inputs. They do not predict your batch duration.</p>
      {report?.slicing ? <SliceStudy study={report.slicing}/> : (sourceError || report) && <p>OpenB inputs unavailable. Check the data preflight files.</p>}
      <SharingLab/>
      <ArchiveReplay/>
    </div>
  </Page>;
}

function SharingLab() {
  const [weight, choose] = useState(1);
  const [quantum, set] = useState(100);
  const run = sharing(quantum,weight,70,170,5);
  return <details className="rounded-lg border border-border p-4">
    <summary>Simulated time sharing on one GPU</summary>
    <p>Two backlogged jobs for 10 seconds. Each row takes 70 ms for A or 170 ms for B. Switching costs 5 ms.
      These are assumptions. No work is submitted and no credits change hands.</p>
    <div className="grid gap-3 md:grid-cols-2">
      <label>Target quantum<select value={quantum} onChange={e=>set(Number(e.target.value))}>
        {[100,250,500].map(q=><option key={q} value={q}>{q} ms</option>)}</select></label>
      <label>Service weights<select value={weight} onChange={e=>choose(Number(e.target.value))}>
        <option value={1}>1 to 1</option><option value={3}>3 to 1</option></select></label>
    </div>
    <p>At a row boundary, the job with less service divided by weight goes next. A wins ties.
      Finishing a row can exceed the quantum. The last partial row is never started.</p>
    <div aria-live="polite">
      {run.jobs.map(j=><p key={j.name}>{j.name} <meter aria-label={'Service for '+j.name} value={j.service} max={run.horizon}/> {j.service} ms service, {j.rows} rows, {j.maxWait} ms longest wait</p>)}
      <p>Switching {run.overhead} ms, idle {run.idle} ms. Jain fairness {run.fairness?.toFixed(3)} on weighted service. A value of 1 means equal service per unit of weight.</p>
    </div>
    <div className="max-h-64 overflow-auto" tabIndex={0} role="region" aria-label="Simulated service timeline">
      <table><caption>Virtual service intervals in milliseconds</caption>
        <thead><tr>{['Job','Start','Service','Rows','Wait','Overrun'].map(t=><th key={t}>{t}</th>)}</tr></thead>
        <tbody>{run.trace.map(t=><tr key={t.start}><td>{t.name}</td><td>{t.start}</td><td>{t.duration}</td><td>{t.count}</td><td>{t.wait}</td><td>{t.overrun}</td></tr>)}</tbody>
      </table>
    </div>
  </details>;
}
