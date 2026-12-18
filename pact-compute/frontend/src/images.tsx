// Private images: upload, name the machines, consent, run, read the ordered result, download or delete. /api/v2/inputs.
import { useState } from 'react';
import { Empty, Notice, Page, Panel, Status, TableScroll } from './shared';
import { act, ago, credits, send, useV2, type Me } from './v2';

type Machine = { id: string; name: string; pool: string; gpu: string | null; eligible: boolean; reason: string; rtt_ms: number | null };
type Options = { machines: Machine[]; consent: string; limits: { files: number; bytes: number; total_bytes: number; pixels: number; default_hours: number } };
type SetView = { id: string; state: string; task: string; count: number; bytes: number; created_at: number; expires_at: number; consent: { machines: string[] } | null };
type Result = SetView & { complete: boolean; covered: number;
  parts: { job: string; machine: string | null; status: string; message: string | null; start: number; end: number; replay: string; charged_cents: number }[];
  rows: { row: number; name: string | null; duplicate_of: number | null; missing?: boolean; machine?: string; predictions?: { label: string; probability: number }[]; error?: string }[] };

const id32 = () => Array.from(crypto.getRandomValues(new Uint8Array(16)), b => b.toString(16).padStart(2, '0')).join('');
const SIDE = 1600;  // longest side after shrinking; the model itself looks at 224 pixels
/** Phone photos exceed the server's limits, so larger ones are redrawn smaller here. This also drops their hidden data. */
async function shrink(file: File, limits: Options['limits']): Promise<Blob> {
  const image = await createImageBitmap(file).catch(() => { throw new Error(file.name + ' could not be read as an image.'); });
  try {
    if (file.size <= limits.bytes && image.width * image.height <= limits.pixels) return file;
    for (let side = SIDE; side >= 400; side /= 2) {
      const scale = Math.min(1, side / Math.max(image.width, image.height)), canvas = document.createElement('canvas');
      canvas.width = Math.max(1, Math.round(image.width * scale));
      canvas.height = Math.max(1, Math.round(image.height * scale));
      const context = canvas.getContext('2d')!;
      context.fillStyle = '#fff';  // JPEG has no transparency
      context.fillRect(0, 0, canvas.width, canvas.height);
      context.drawImage(image, 0, 0, canvas.width, canvas.height);
      const small = await new Promise<Blob | null>(done => canvas.toBlob(done, 'image/jpeg', 0.85));
      if (small && small.size <= limits.bytes) return small;
    }
    throw new Error(file.name + ' is too large, even after shrinking it.');
  } finally { image.close(); }
}
const base64 = (file: Blob) => new Promise<string>((ok, fail) => {
  const reader = new FileReader();
  reader.onload = () => ok(String(reader.result).split(',')[1] ?? '');
  reader.onerror = () => fail(new Error('Could not read the image.'));
  reader.readAsDataURL(file);
});

export default function Images() {
  const { data: me } = useV2<Me>('/me');
  const { data: options, error: closed } = useV2<Options>('/inputs/options', 10000);
  const { data: sets, refresh, error } = useV2<SetView[]>('/inputs', 10000, ['workload']);
  const [project, setProject] = useState('');
  const [files, setFiles] = useState<File[]>([]);
  const [open, setOpen] = useState('');
  const projectId = project || me?.projects[0]?.id || '';
  const limits = options?.limits;
  const tooMany = !!limits && files.length > limits.files;
  const upload = (sample: boolean) => act('Images are stored.', async () => {
    const images: { name: string; content: string }[] = [];
    let total = 0;
    for (const f of sample ? [] : files) {  // one at a time, so large photos don't fill the memory
      const small = await shrink(f, limits!);
      total += small.size;
      if (total > limits!.total_bytes) throw new Error('These images are too large together. Upload fewer at once.');
      images.push({ name: f.name, content: await base64(small) });
    }
    const made = await send<SetView>('POST', '/inputs', { project_id: projectId, images, request_id: id32() });
    setFiles([]);
    setOpen(made.id);
  }, () => void refresh());
  return <Page title="Private images" subtitle="Classify your own images on machines you choose by name.">
    <div className="space-y-4">
      {(error || closed) && <Notice>{(error ?? closed)!.message}</Notice>}
      {me && !me.projects.length && <Notice>You are not in a project, so there is nothing to choose here. Sign in as a researcher (for example sashank or asha) or a student with a project (priya), or ask an administrator to add you to a project on People and access.</Notice>}
      <Panel title="Add images" subtitle="PNG, JPEG or WebP. Location data and other hidden data are removed first.">
        <div className="grid gap-3 md:grid-cols-2">
          <label>Project<select value={projectId} onChange={e => setProject(e.target.value)}>{me?.projects.map(p => <option key={p.id} value={p.id}>{p.name}</option>)}</select></label>
          <label>Images<input type="file" multiple accept="image/png,image/jpeg,image/webp" onChange={e => setFiles([...(e.target.files ?? [])])} /></label>
        </div>
        {limits && <p className="muted">Up to {limits.files} images. Large photos are made smaller before they are sent. They are deleted after {limits.default_hours} hours.</p>}
        {tooMany && <Notice>Choose at most {limits!.files} images.</Notice>}
        <div className="flex flex-wrap gap-2">
          <button className="button" disabled={!projectId || !files.length || !limits || tooMany} onClick={() => void upload(false)}>Upload {files.length || ''}</button>
          <button className="button secondary" disabled={!projectId} onClick={() => void upload(true)}>Use sample drawings</button>
        </div>
        {me && !me.projects.length && <p>Join a project first.</p>}
      </Panel>
      <Panel title="Your image sets">
        {!sets?.length ? <Empty title="No images yet" /> : <ul className="stack">{sets.map(s => <li key={s.id} className="flex flex-wrap items-center gap-3">
          <button className="button secondary" aria-expanded={open === s.id} onClick={() => setOpen(open === s.id ? '' : s.id)}>{s.count} images, {ago(s.created_at)}</button>
          <Status value={s.state} /><small>{s.state === 'ready' ? 'Deleted on ' + new Date(s.expires_at * 1000).toLocaleString() : 'The images are deleted. Their file names stay with the result.'}</small>
        </li>)}</ul>}
      </Panel>
      {open && <OneSet key={open} id={open} options={options} changed={() => void refresh()} />}
      <p className="muted">The <a className="underline" href="#/compute/cluster">cluster batch</a> uses generated pictures. Its results say nothing about your images.</p>
    </div>
  </Page>;
}

function OneSet({ id, options, changed }: { id: string; options: Options | null; changed: () => void }) {
  const { data, refresh } = useV2<Result>('/inputs/' + id, 3000, ['workload']);
  const [machines, setMachines] = useState<string[]>([]);
  const [second, setSecond] = useState('');
  const [consent, setConsent] = useState(false);
  if (!data) return <p className="muted">Loading…</p>;
  const ready = options?.machines.filter(m => m.eligible) ?? [];
  const after = () => { void refresh(); changed(); };
  return <>
    {!data.parts.length && data.state === 'ready' && <Panel title="Choose machines" subtitle="Only the machines you tick receive your images.">
      {!options?.machines.length ? <Empty title="No real machines are connected" /> : <fieldset><legend>Machines</legend>{options.machines.map(m => <label key={m.id} className="flex items-center gap-2">
        <input type="checkbox" disabled={!m.eligible} checked={machines.includes(m.id)} onChange={e => { setConsent(false); setMachines(e.target.checked ? [...machines, m.id].slice(0, 3) : machines.filter(x => x !== m.id)); }} />
        <span>{m.name} ({m.gpu ?? 'no GPU'}). {m.reason}</span></label>)}</fieldset>}
      <label>Repeat the work on another machine<select value={second} onChange={e => { setConsent(false); setSecond(e.target.value); }}>
        <option value="">No</option>{ready.filter(m => !machines.includes(m.id)).map(m => <option key={m.id} value={m.id}>{m.name}</option>)}</select></label>
      <label className="flex items-start gap-2"><input type="checkbox" checked={consent} disabled={!machines.length} onChange={e => setConsent(e.target.checked)} /><span>{options?.consent}</span></label>
      <button className="button" disabled={!machines.length || !consent} onClick={() => void act('The job is submitted.', () => send('POST', `/inputs/${id}/submit`, { machines, consent, replay_on: second || null }), after)}>Run on {machines.length || 'the chosen'} {machines.length === 1 ? 'machine' : 'machines'}</button>
    </Panel>}
    <Panel title="Image results" subtitle={`${data.covered} of ${data.count} images done.`}>
      {data.parts.map(p => <p key={p.job}><a className="underline" href={'#/platform/workloads/' + p.job}>{p.machine ?? 'Unknown machine'}, rows {p.start + 1} to {p.end}</a> <Status value={p.status} /> {credits(p.charged_cents)} credits. Second check: {p.replay.replace('_', ' ')}. {p.message}</p>)}
      <TableScroll label="Image results"><table><caption>In the order you uploaded them</caption><thead><tr><th>Row</th><th>Picture</th><th>File</th><th>What the model sees (top 3)</th><th>Machine</th></tr></thead>
        <tbody>{data.rows.map(r => <tr key={r.row}><td>{r.row + 1}</td>
          <td>{data.state === 'ready' && r.name ? <img src={`/api/v2/inputs/${id}/files/${r.row}`} alt={`Uploaded picture ${r.row + 1}: ${r.name}`} width={72} height={72} loading="lazy"
            className="rounded-md border border-border object-cover" /> : <span className="muted">Deleted</span>}</td>
          <td>{r.name ?? 'Deleted'}{r.duplicate_of != null && ` (same picture as row ${r.duplicate_of + 1})`}</td>
          <td>{r.missing ? 'Not done' : r.error ? r.error : r.predictions?.length ? <ol className="m-0 list-none p-0">{r.predictions.slice(0, 3).map((x, n) =>
            <li key={n} className={n ? 'text-muted' : 'font-semibold'}>{x.label} <span className="tabular-nums">{(x.probability * 100).toFixed(1)}%</span>
              <span aria-hidden className="ml-2 inline-block h-1.5 rounded bg-primary align-middle" style={{ width: `${Math.max(2, x.probability * 80)}px`, opacity: n ? 0.5 : 1 }} /></li>)}</ol> : 'Features ready'}</td><td>{r.machine ?? ''}</td></tr>)}</tbody></table></TableScroll>
      <div className="flex flex-wrap gap-2">
        {data.complete && <a className="button" href={`/api/v2/inputs/${id}/output`} download>Download result</a>}
        {data.state === 'ready' && <button className="button secondary" onClick={() => { if (window.confirm('Delete these images now and stop unfinished jobs?')) void act('The images are deleted.', () => send('POST', `/inputs/${id}/withdraw`), after); }}>Delete images</button>}
      </div>
    </Panel>
  </>;
}
