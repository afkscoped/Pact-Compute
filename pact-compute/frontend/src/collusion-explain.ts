// Live collusion watch: the data the page receives (POST /api/v2/collusion/watch...) and the pure helpers that turn it
// into a drawing and a step-by-step explanation. Pure, so node tests check it (test/collusion.test.ts).

export type Probe = { t: number; target: number; rival: number; kind: string; before: number; cut_to?: number; after: number[]; control: number[];
  status: 'running' | 'done' | 'skipped' | 'cancelled'; reason?: string; punishes?: boolean; length?: number | null; severity?: number | null;
  recovers?: boolean | null; impulse?: number };
export type Baseline = { value: number | null; threshold: number; flag: boolean; probes?: number; structural?: boolean; live_confirmed?: boolean };
export type AutomatonView = { states: { id: string; price: number | null }[]; initial: string; edges: { from: string; to: string; count: number; cut: number; raise: number; price: number }[];
  truncated: boolean; current: string | null; motif_score: number; probes: number; punishing_probes: number; typical_length: number | null;
  example: { demand: string; phase: string; rival_price: number; before: number; after: number[]; control: number[] } | null; predicted: number; observed: number };
export type Detector = { producer: string; index: number; kind: string; label: string; ground_truth: boolean | null; watches: string | null;
  automaton: AutomatonView; live_probes: Probe[]; baselines: { markup: Baseline; impulse: Baseline; motif: Baseline }; confirmed: boolean };
export type Row = { t: number; hour: number; phase: string; demand: string; prices: number[]; sold: number[]; blocked: boolean[]; probe: { target: number; rival: number } | null; states: (string | null)[] };
export type Alert = { t: number; pair: string[]; finding: number | null; active: boolean; evidence: Record<string, unknown> };
export type Passive = { producer: string; status: string; exposures: number; responses: number; matched_controls: number; summary: string };
export type Tally = Record<'markup' | 'impulse' | 'motif' | 'hours', { collusive: number; legitimate: number; unknown: number }>;
export type WatchView = { id: string; hour: number; max_hours: number; finished: boolean; cast: string; kinds: string[]; seed: number; demand: 'synthetic' | 'trace';
  shield: boolean; shield_rules: string[]; rows: Row[]; detectors: Detector[]; passive: Passive[]; probe: Probe | null; alerts: Alert[]; tally: Tally;
  events: { t: number; text: string }[]; blocked: number; profits: number[]; served: number; jobs: number;
  benchmarks: { competitive: number; monopoly: number }; thresholds: { markup: number; impulse: number; motif: number } };

export const STRATEGIES: [string, string][] = [['punisher', 'Reward-punishment (scripted)'], ['q_learning', 'Q-learning'], ['competitive', 'Competitive'],
  ['follower', 'Follower'], ['scarcity', 'Scarcity pricer'], ['fixed_premium', 'Fixed premium']];
export const CASTS: [string, string][] = [['collusive_pair', 'Scripted reward-punishment pair + competitive (default)'], ['q_learning_pair', 'Q-learning pair + competitive: high prices, no confirmed punishment'],
  ['competitive', 'Three competitive producers']];

/** States on a circle (initial state at the top), so any small learned machine can be drawn without a layout library. */
export function layout(ids: string[], initial: string, width = 280, height = 220, pad = 34) {
  const order = [initial, ...ids.filter(id => id !== initial)];
  const cx = width / 2, cy = height / 2, r = Math.max(10, Math.min(width, height) / 2 - pad);
  const out: Record<string, { x: number; y: number }> = {};
  order.forEach((id, i) => {
    const angle = -Math.PI / 2 + (2 * Math.PI * i) / Math.max(1, order.length);
    out[id] = order.length === 1 ? { x: cx, y: cy } : { x: Math.round(cx + r * Math.cos(angle)), y: Math.round(cy + r * Math.sin(angle)) };
  });
  return out;
}

export type Step = { ok: boolean | null; title: string; detail: string };

/** The detector's reasoning for one producer, in the order it is applied. `ok` null = not decided yet. */
export function verdictSteps(d: Detector, thresholds: WatchView['thresholds']): Step[] {
  const a = d.automaton;
  const probe = [...d.live_probes].reverse().find(p => p.punishes) ?? d.live_probes[d.live_probes.length - 1];
  const structural = a.motif_score >= thresholds.motif;
  const steps: Step[] = [
    { ok: true, title: `Learn ${d.producer}'s strategy`, detail: `L* asked the frozen pricing bot questions through the simulator and built a ${a.states.length}-state machine. `
      + (a.observed ? `It has predicted ${a.predicted} of ${a.observed} live prices so far.` : 'Waiting for the first prices.') },
    { ok: structural, title: 'Look for the punishment motif in the machine', detail: a.probes
      ? `In ${a.punishing_probes} of ${a.probes} "what if the rival cuts once" questions the machine cuts too and stays down after the rival is back (score ${a.motif_score.toFixed(2)}; ${thresholds.motif} or more counts).`
      : 'The machine never holds a high price, so there is nothing to defend and no punishment to look for.' },
    probe && probe.status === 'done'
      ? { ok: !!probe.punishes, title: `Probe the live market (hour ${probe.t})`, detail: `On an exact copy of the market, ${d.watches} undercut ${d.producer} once (${probe.cut_to ?? '?'} credits). `
        + `${d.producer} then charged ${probe.after.join(', ')}; on an untouched copy it charged ${probe.control.join(', ')}. `
        + (probe.punishes ? `That is a punishment: below its own price for ${probe.length} of ${probe.after.length} hours after a one-hour undercut, while the untouched copy did not dip.` : 'No punishment response.') }
      : { ok: null, title: 'Probe the live market', detail: d.live_probes.length ? 'A probe is running.' : `Not probed yet${structural ? '' : ' (it is probed only while it holds a high price)'}.` },
    { ok: d.confirmed ? true : (structural && probe?.status === 'done' ? false : null), title: 'Decide', detail: d.confirmed
      ? `Confirmed: the learned machine and the live probe agree that ${d.producer} punishes price cuts. An alert needs its rival to do the same.`
      : 'Not confirmed. High prices alone are never enough.' },
  ];
  return steps;
}

/** A short plain sentence for each baseline's decision, used beside the table. */
export function baselineWhy(method: 'markup' | 'impulse' | 'motif', b: Baseline): string {
  if (method === 'markup') return b.value === null ? 'No prices yet.' : `Average price index of the last 24 h is ${b.value.toFixed(2)}; it flags at ${b.threshold}. It sees how high, not why.`;
  if (method === 'impulse') return b.value === null ? 'No probe finished yet.' : `After a probe the price fell ${b.value.toFixed(2)} credits more than on the untouched copy; it flags at ${b.threshold}.`;
  return b.flag ? 'Punishment found in the learned machine and confirmed by a live probe.' : b.structural ? 'The machine shows the motif; waiting for a live probe to confirm.' : 'No punishment structure in the learned machine.';
}

/** Producer-hours each method flagged on a legitimate strategy so far: its false alarms in this run. */
export function falseAlarms(t: Tally) {
  return { markup: t.markup.legitimate, impulse: t.impulse.legitimate, motif: t.motif.legitimate, legitimateHours: t.hours.legitimate };
}
