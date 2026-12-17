// "Why these simulated numbers": every number the simulated GPUs produce, the model behind it, the real data it was
// fitted to and how well it predicts a GPU it was not fitted on (leave one GPU out). Reads GET /api/v2/calibration.
import type { ReactNode } from 'react';
import { Empty, num, Page, Panel, TableScroll } from './shared';
import { Badge, Stat, type Tone } from './ui/kit';
import { Tip } from './help/kit';
import { useV2 } from './v2';

export type Prov = 'measured' | 'real-trace' | 'calibrated' | 'modelled' | 'simulated' | 'summary' | 'derived' | 'spec';
const PROV: Record<Prov, { label: string; tone: Tone; tip: string }> = {
  measured: { label: 'Measured', tone: 'green', tip: 'Read from a real GPU\'s sensors (NVML) or a real benchmark on this project\'s own hardware.' },
  'real-trace': { label: 'Real trace', tone: 'green', tip: 'A published real-world dataset: the openb GPU cluster trace or NESO grid intensity.' },
  calibrated: { label: 'Calibrated', tone: 'blue', tip: 'A model whose parameters were fitted to measured data. Its error on held-out data is shown beside it.' },
  summary: { label: 'One measured value', tone: 'blue', tip: 'A single measured number (for example a mean); the rest of the shape is borrowed or modelled and says so.' },
  derived: { label: 'Derived', tone: 'blue', tip: 'Computed from other numbers on this page (for example energy x PUE x intensity).' },
  spec: { label: 'Spec sheet', tone: 'slate', tip: 'The manufacturer\'s published specification.' },
  modelled: { label: 'Modelled', tone: 'gold', tip: 'A stated assumption with no measurement behind it yet. Treat it as a placeholder.' },
  simulated: { label: 'Simulated', tone: 'gold', tip: 'An output of the simulator. It inherits the tags of the parameters it was built from.' },
};

/** Provenance chip: where a number comes from, with a hover explanation. */
export function ProvChip({ p, note }: { p: Prov | string; note?: string }) {
  const key = (Object.keys(PROV).find(k => String(p).startsWith(k)) ?? 'modelled') as Prov;
  const v = PROV[key];
  return <Tip text={v.tip + (note ? ' ' + note : '')}><span tabIndex={0}><Badge tone={v.tone}>{v.label}</Badge></span></Tip>;
}

type Line = { a: number; b: number; r2: number | null; resid_sd: number; n: number; power_limit_w?: number; peak_clock_mhz?: number };
type Thermal = { status?: string; tau_s?: number; r_c_per_w?: number; t_amb_c?: number; rise_at_limit_c?: number; rmse_c?: number; detail?: string };
type GpuFit = { alias: string; samples: number; labels: Record<string, number>; power_line: Line; clock_line: Line; thermal: Thermal | null; idle_mem_mib: number | null };
type Profile = { mean: number; sd_1s: number; autocorr_1s: number; footprint_mib: number; provenance: string; p_zero_1s?: number; n?: number;
  fields?: Record<string, string> };
type Pair = { fit_on: string; test_on: string; n_test: number;
  power: { mape_pct: number; mae_w: number; ks: number; old_model_mape_pct: number; old_model_mae_w: number };
  temperature: { mape_pct?: number; mae_c?: number; old_model_mape_pct: number; old_model_mae_c: number; status?: string;
    site_ambient?: { mape_pct: number; mae_c: number; t_amb_c: number } };
  utilisation: Record<string, { n: number; real_mean_pct: number; sim_mean_pct: number; mae_pp: number; ks: number }> };
type Calibration = {
  fit_id: string; tag: string; sources: { what: string; path?: string; rows?: number; provenance: string; sha256?: string | null }[];
  gpus: Record<string, GpuFit>; pooled: { power_line: Line; clock_line: Line; thermal: { tau_s: number; rise_at_limit_c: number; t_amb_c: number } | null };
  workloads: Record<string, Profile | null>;
  roofline: { efficiency: { compute: number; bandwidth: number; per_gpu: Record<string, { fp32: number; bandwidth: number }>; note: string };
    gpus: Record<string, { name: string; attainable_fp32_tflops: number; attainable_bandwidth_gbs: number; ridge_flop_per_byte: number; perf_factor: number;
      attainable_tflops_by_template: Record<string, number> }> };
  validation: { leave_one_gpu_out: Pair[]; note: string;
    temporal_holdout: { runs: number; real_mean_power_w: number[]; predicted_mean_power_w: number; power_mape_pct: number; old_model_power_w: number;
      old_model_power_mape_pct: number; real_mean_util_pct: number[]; predicted_mean_util_pct: number; util_mape_pct: number } | null };
  fingerprint: { centroids: Record<string, number[]>; old_centroids: Record<string, number[]>; provenance: Record<string, string>; window_s: number;
    windows: Record<string, number>; resnet_case: string;
    false_flags: Record<string, { before: { windows: number; false_flags: number }; after: { windows: number; false_flags: number } }> };
};

const pctTxt = (v: number | null | undefined) => v == null ? '—' : num(v, 1) + ' %';
const Cell = ({ children }: { children: ReactNode }) => <td className="tabular-nums">{children}</td>;

export function CalibrationPage() {
  const { data, error } = useV2<Calibration>('/calibration');
  if (error) return <Page title="Why these simulated numbers"><Empty title="No calibration">{error.message}</Empty></Page>;
  if (!data) return <Page title="Why these simulated numbers"><p className="muted">Loading…</p></Page>;
  const gtx = data.gpus['gtx-1650'];
  const hold = data.validation.temporal_holdout;
  return <Page title="Why these simulated numbers" subtitle={`Every metric a simulated GPU reports, the model behind it, the real measurements it was fitted to, and its error on a GPU it never saw. Fit ${data.fit_id}.`}>
    <div className="mb-4 grid gap-3 md:grid-cols-4">
      <Stat label="Real telemetry rows fitted" value={num(data.sources[0]?.rows ?? 0, 0)} hint="10 s means of 1 Hz NVML readings, 2 real GPUs" tone="green" />
      <Stat label="GTX 1650 power line fit (R²)" value={num(gtx?.power_line.r2 ?? null, 3)} hint="board power vs utilisation" tone="blue" />
      <Stat label="Burn power, held-out runs" value={hold ? pctTxt(hold.power_mape_pct) : '—'} hint={hold ? `MAPE; the old hand-set model: ${pctTxt(hold.old_model_power_mape_pct)}` : ''} tone="blue" />
      <Stat label="Simulated samples tagged" value={<span className="text-[15px]">{data.tag}</span>} hint="on every simulated reading (source field)" />
    </div>

    <Panel title="Each simulated metric and its source" subtitle="What the simulator computes for every 1-second reading, and where each parameter comes from.">
      <TableScroll label="Simulated metrics and sources"><table><thead><tr><th>Metric</th><th>Model</th><th>Fitted values</th><th>Source</th></tr></thead><tbody>
        <tr><td>Utilisation</td><td>Zero-inflated AR(1) per workload type: mean, 1 s spread, 1 s memory, share of exact zeros</td>
          <td>gemm-burn {pctTxt((data.workloads['gemm-burn']?.mean ?? 0) * 100)}; idle {pctTxt((data.workloads.idle?.mean ?? 0) * 100)} ({pctTxt((data.workloads.idle?.p_zero_1s ?? 0) * 100)} of readings exactly 0)</td>
          <td><ProvChip p="measured" note="gemm-burn and idle; training uses one measured mean; BERT, LoRA, inference and embeddings are still modelled (no trace kept)." /></td></tr>
        <tr><td>Board power</td><td>power / power limit = a + b × utilisation (+ residual noise)</td>
          <td>{Object.entries(data.gpus).map(([id, g]) => <div key={id}>{id}: a {num(g.power_line.a, 3)}, b {num(g.power_line.b, 3)}, R² {num(g.power_line.r2, 3)}, limit {num(g.power_line.power_limit_w ?? null, 0)} W</div>)}
            <div>unowned GPUs (pooled): a {num(data.pooled.power_line.a, 3)}, b {num(data.pooled.power_line.b, 3)} × spec TDP</div></td>
          <td><ProvChip p="calibrated" /></td></tr>
        <tr><td>Temperature</td><td>dT/dt = (R·P − (T − T_amb)) / τ, integrated per GPU</td>
          <td>{Object.entries(data.gpus).map(([id, g]) => <div key={id}>{id}: {g.thermal?.status === 'ok' ? `τ ${num(g.thermal.tau_s ?? null, 0)} s, R ${num(g.thermal.r_c_per_w ?? null, 3)} °C/W, T_amb ${num(g.thermal.t_amb_c ?? null, 1)} °C, fit RMSE ${num(g.thermal.rmse_c ?? null, 1)} °C` : 'not identifiable: ' + (g.thermal?.detail ?? '')}</div>)}
            {data.pooled.thermal && <div>unowned GPUs: τ {num(data.pooled.thermal.tau_s, 0)} s, rise at the power limit {num(data.pooled.thermal.rise_at_limit_c, 1)} °C</div>}</td>
          <td><ProvChip p="calibrated" note="Fitted on the GTX 1650 only; the RTX 4050 trace has too little power range." /></td></tr>
        <tr><td>SM clock</td><td>clock / peak clock = a + b × utilisation</td>
          <td>pooled a {num(data.pooled.clock_line.a, 3)}, b {num(data.pooled.clock_line.b, 3)}; unowned GPUs scale to their spec boost clock</td><td><ProvChip p="calibrated" /></td></tr>
        <tr><td>Memory used</td><td>workload footprint above the idle baseline</td>
          <td>gemm-burn {num(data.workloads['gemm-burn']?.footprint_mib ?? null, 0)} MiB measured; other templates use their stated minimum VRAM</td><td><ProvChip p="measured" note="gemm-burn only; the rest is modelled." /></td></tr>
        <tr><td>Speed on GPUs we do not own</td><td>Roofline: min(e_c × peak FP32, intensity × e_b × peak bandwidth)</td>
          <td>e_c {num(data.roofline.efficiency.compute, 2)}, e_b {num(data.roofline.efficiency.bandwidth, 2)} from the passports</td><td><ProvChip p="calibrated" note="Efficiency measured; arithmetic intensity per template is modelled." /></td></tr>
      </tbody></table></TableScroll>
    </Panel>

    <Panel title="Workload profiles" subtitle="The utilisation process the simulator draws from for each job template.">
      <TableScroll label="Workload profiles"><table><thead><tr><th>Template</th><th>Mean util</th><th>1 s spread</th><th>1 s memory</th><th>Footprint</th><th>Source</th><th>Where each part comes from</th></tr></thead><tbody>
        {Object.entries(data.workloads).filter(([, p]) => p).map(([name, p]) => <tr key={name}><td>{name}</td><Cell>{pctTxt(p!.mean * 100)}</Cell><Cell>{num(p!.sd_1s, 3)}</Cell>
          <Cell>{num(p!.autocorr_1s, 2)}</Cell><Cell>{num(p!.footprint_mib, 0)} MiB</Cell><td><ProvChip p={p!.provenance} /></td>
          <td className="text-[12px] text-muted">{p!.fields ? Object.entries(p!.fields).map(([k, v]) => `${k}: ${v}`).join('; ') : `measured on ${p!.n ?? 0} 10 s windows`}</td></tr>)}
      </tbody></table></TableScroll>
    </Panel>

    <Panel title="Leave-one-GPU-out validation" subtitle="Fit on one real GPU, predict the other one's measured telemetry. MAPE = mean absolute percentage error; KS = largest gap between the two distributions (0 = identical, 1 = disjoint).">
      <TableScroll label="Leave-one-GPU-out validation"><table><thead><tr><th>Fit on → test on</th><th>Power MAPE</th><th>Power MAE</th><th>Power KS</th><th>Old model power MAPE</th>
        <th>Temperature MAPE</th><th>Old model temp. MAPE</th><th>Idle util KS</th></tr></thead><tbody>
        {data.validation.leave_one_gpu_out.map(p => <tr key={p.fit_on}><td>{p.fit_on} → {p.test_on} ({p.n_test} rows)</td>
          <Cell>{pctTxt(p.power.mape_pct)}</Cell><Cell>{num(p.power.mae_w, 1)} W</Cell><Cell>{num(p.power.ks, 2)}</Cell><Cell>{pctTxt(p.power.old_model_mape_pct)}</Cell>
          <Cell>{p.temperature.mape_pct != null ? <>{pctTxt(p.temperature.mape_pct)}<br /><small className="muted">site ambient: {pctTxt(p.temperature.site_ambient?.mape_pct)}</small></> : <small className="muted">{p.temperature.status}</small>}</Cell>
          <Cell>{pctTxt(p.temperature.old_model_mape_pct)}</Cell><Cell>{num(p.utilisation.idle?.ks ?? null, 3)}</Cell></tr>)}
      </tbody></table></TableScroll>
      <p className="mt-2 text-[12.5px] text-muted">{data.validation.note} The two GPUs share only idle and light load, so cross-GPU errors on idle power are large in percent (2–3 W readings) but a few watts in absolute terms. Reported as measured, not tuned.</p>
      {hold && <p className="mt-2 text-[13px]"><strong>Held-out runs:</strong> the gemm-burn profile fitted on the 17 December GTX 1650 run predicts {num(hold.predicted_mean_power_w, 1)} W for the three 13 December runs (measured {hold.real_mean_power_w.map(v => num(v, 1)).join(', ')} W): MAPE {pctTxt(hold.power_mape_pct)}; the old hand-set model said {num(hold.old_model_power_w, 0)} W ({pctTxt(hold.old_model_power_mape_pct)}). Utilisation MAPE {pctTxt(hold.util_mape_pct)}.</p>}
    </Panel>

    <Panel title="Scaling to GPUs we do not own" subtitle="A100, H100 and V100 numbers come from their spec sheets times the efficiency measured on our own GPUs (passport ÷ spec).">
      <TableScroll label="Roofline scaling"><table><thead><tr><th>GPU</th><th>Attainable FP32</th><th>Attainable bandwidth</th><th>Ridge point</th><th>ResNet-50 (est.)</th><th>LLM decode (est.)</th><th>Speed vs reference</th></tr></thead><tbody>
        {Object.entries(data.roofline.gpus).map(([id, g]) => <tr key={id}><td>{g.name}</td><Cell>{num(g.attainable_fp32_tflops, 2)} TFLOPS</Cell><Cell>{num(g.attainable_bandwidth_gbs, 0)} GB/s</Cell>
          <Cell>{num(g.ridge_flop_per_byte, 0)} FLOP/B</Cell><Cell>{num(g.attainable_tflops_by_template['resnet50-train'], 2)}</Cell><Cell>{num(g.attainable_tflops_by_template['llm-inference'], 2)}</Cell>
          <Cell>{num(g.perf_factor, 2)}×</Cell></tr>)}
      </tbody></table></TableScroll>
      <p className="mt-2 text-[12.5px] text-muted">{data.roofline.efficiency.note}</p>
    </Panel>

    <Panel title="Fingerprint centroids refitted" subtitle="The L4 check compares each job's telemetry with typical shapes. Burn and idle are now fitted on real labelled windows.">
      <TableScroll label="Fingerprint centroids"><table><thead><tr><th>Class</th><th>Before (hand-set)</th><th>After</th><th>Source</th></tr></thead><tbody>
        {Object.entries(data.fingerprint.centroids).map(([k, v]) => <tr key={k}><td>{k}</td><Cell>{data.fingerprint.old_centroids[k]?.map(x => num(x, 2)).join(', ')}</Cell>
          <Cell>{v.map(x => num(x, 2)).join(', ')}</Cell><td><ProvChip p={data.fingerprint.provenance[k]} note={data.fingerprint.provenance[k]} /></td></tr>)}
      </tbody></table></TableScroll>
      <p className="mt-2 text-[13px]">Features: mean utilisation, utilisation variability, power ÷ spec TDP, memory ÷ VRAM; {num(data.fingerprint.window_s, 0)} s windows.
        False flags on honest real windows: {Object.entries(data.fingerprint.false_flags).map(([k, v]) => `${k.replaceAll('_', ' ')} ${v.before.false_flags}/${v.before.windows} before, ${v.after.false_flags}/${v.after.windows} after`).join('; ')}.</p>
      <p className="mt-1 text-[12.5px] text-muted">{data.fingerprint.resnet_case}</p>
    </Panel>

    <Panel title="Calibration data" subtitle="What was fitted and what was kept apart for testing.">
      <ul className="stack text-[13px]">{data.sources.map(s => <li key={s.what} className="flex flex-wrap items-center gap-2"><ProvChip p={s.provenance} /><span>{s.what}</span>
        {s.path && <code className="text-[12px]">{s.path}</code>}{s.sha256 && <small className="muted">sha256 {s.sha256.slice(0, 12)}…</small>}</li>)}</ul>
    </Panel>
  </Page>;
}
