import { useEffect, useState } from 'react';
import { Panel } from './shared';
import { useV2 } from './v2';

type Archive = { title: string; fields: string[]; rows: (number | null)[][]; source: string; sha256: string };

export function ArchiveReplay() {
  const { data, error } = useV2<Archive[]>('/results/replay');
  const [source, select] = useState(0);
  const [i, seek] = useState(0);
  const [playing, play] = useState(false);
  const series = data?.[source];
  const last = (series?.rows.length ?? 1) - 1;
  useEffect(() => {
    if (!playing || i >= last) return;
    const timer = window.setTimeout(() => seek(i + 1), 350);
    return () => window.clearTimeout(timer);
  }, [i, last, playing]);
  if (error) return <p role="alert">Archive unavailable. Check reports/calibration and reports/s1.</p>;
  if (!series?.rows[i]) return <p>Loading recorded samples…</p>;
  const row = series.rows[i];
  const active = playing && i < last;
  const peak = Math.max(1, ...series.rows.map(r => r[1] ?? 0));
  return <Panel title="Evidence replay" help="Supporting evidence" subtitle="Archived samples only. Playback advances one record per tick. Gaps remain unmeasured.">
    <div className="flex flex-wrap items-end gap-3">
      <label className="min-w-0">Dataset<select className="max-w-full" value={source} onChange={e => { select(+e.target.value); seek(0); play(false); }}>
        {data?.map((s, n) => <option key={s.title} value={n}>{s.title}</option>)}
      </select></label>
      <button type="button" className="button secondary" onClick={() => { if (i === last) seek(0); play(!active); }}>{active ? 'Pause' : i === last ? 'Replay' : 'Play'}</button>
      <span>Record {i + 1} / {last + 1} · {row[0]} s</span>
    </div>
    <figure className="my-3">
      <svg aria-hidden="true" viewBox="0 0 800 90" className="w-full text-primary">
        {series.rows.map(([t,v], n) => v == null ? null : <rect key={n} x={795 * n / Math.max(1,last)} y={88 - 85*v/peak}
          height={85*v/peak} width={Math.max(.6, 700/(last+1))} fill="currentColor" opacity={n <= i ? 1 : .2} />)}
      </svg>
      <figcaption>{series.fields[0]} by record, scale 0 to {peak.toFixed(2)}. Faded bars follow the cursor.</figcaption>
    </figure>
    <input type="range" className="w-full" aria-label="Archived sample" min={0} max={last} value={i} onChange={e => { play(false); seek(+e.target.value); }} />
    <dl className="form-facts">{series.fields.map((f,n) => <div key={f}><dt>{f}</dt><dd>{row[n+1] ?? 'Unavailable'}</dd></div>)}</dl>
    <details><summary>Source and checksum</summary><p className="break-all">{series.source} · SHA-256 {series.sha256}</p></details>
  </Panel>;
}
