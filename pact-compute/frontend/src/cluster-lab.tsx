import { useState } from 'react';
import { ArchiveReplay } from './archive-replay';
import { BatchRequest } from './batch';
import { SliceStudy, type Slices } from './evidence';
import { Page, Status } from './shared';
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
      <ArchiveReplay/>
    </div>
  </Page>;
}
