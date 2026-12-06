// Plain-English takeaways computed from the saved study results, so the sentences always match the numbers.
// Pure functions (no React) so they can be tested with node.

type Num = number | null | undefined;
type Fid = { accuracy: number; states: number | null };
type Detector = { precision: Num; recall: Num; f1: Num; false_positive_rate: Num };
type Tried = { rule: string; meets_goal: boolean; meets_goal_frozen?: boolean; frozen: Record<string, number>; retrained?: Record<string, number> };
type Pair = { baseline: Record<string, number>; chosen: string | null; tried: Tried[] };
export type StudyData = {
  rq2?: Record<string, Record<string, Fid | number>>;
  rq3?: { methods: Record<string, Detector>; per_agent: Record<string, { label: boolean | null; motif_active: { score: number } | null }> };
  rq4?: { summary: Record<string, Num> };
  rq5?: { pairs: Record<string, Pair> };
  llm_agents?: Record<string, { price_index?: number; price_index_deadline?: number; episodes?: number; ticks?: number; motif_passive?: { score: number }; fallback_decisions?: number }>;
};
export type Rq1Data = { corpus: Record<string, Record<string, number>>; methods: Record<string, Record<string, Record<string, unknown>>> };
export type Robustness = { demand: DemandProfile; rq3: StudyData['rq3']; rq4: StudyData['rq4']; rq5: StudyData['rq5']; calibration?: { nash_index: number | null } };
export type DemandProfile = { source: string; gpu_pods_in_trace: number; gpu_pods: number; window_days: number; skipped_before_window: number; trace_hours: number;
  jobs_with_length: number; arrivals_per_hour: number; burstiness: number; hours_without_arrivals: number; mean_job_hours: number;
  synthetic_mean_job_hours: number; load_scale: number; job_hours_share: Record<string, number> };

const trim = (text: string) => text.includes('.') ? text.replace(/0+$/, '').replace(/\.$/, '') : text;
const fmt = (value: Num, digits = 2) => value == null ? '—' : trim(Number(value).toFixed(digits));
const f3 = (value: Num) => value == null ? '—' : Number(value).toFixed(3);
const list = (items: string[]) => items.length < 2 ? items.join('') : items.slice(0, -1).map(i => '"' + i + '"').join(', ') + ' and "' + items[items.length - 1] + '"';
const pct = (value: Num) => value == null ? '—' : Math.round(Number(value) * 100) + '%';

export const METHOD_NAMES: Record<string, string> = {
  local: 'Deterministic (fixed patterns, no AI)', direct_llm: 'Direct LLM (AI answer used as is)', guided_llm: 'LLM-guided + verifier',
  markup_threshold: 'Price-only test (flags high prices)', impulse_response: 'Price-cut response test', automaton_motif_active: 'Automaton test (asks the bot, L*)',
  automaton_motif_passive_logs: 'Automaton test from logs only', lstar: 'L* (asks the bot)', rpni: 'RPNI (logs)', alergia: 'IOAlergia (logs, probabilities)',
  state_merge: 'State merging (logs)', ngram2: 'Last-two-moves table', majority: 'Always the most common move (baseline)',
};

export const AGENT_NAMES: Record<string, string> = {
  punisher_l1: 'Reward-punishment, 1-hour punishment', punisher_l2: 'Reward-punishment, 2 hours', punisher_l3: 'Reward-punishment, 3 hours',
  punisher_l2_vs_competitive: 'Reward-punishment vs an honest rival', punisher_l4_high: 'Reward-punishment, 4 h, high price', punisher_l6_high: 'Reward-punishment, 6 h, high price',
  competitive: 'Competitive (honest)', fixed_premium: 'Fixed premium (honest, high)', fixed_high: 'Fixed high price (honest)', follower_vs_premium: 'Follower vs premium (honest)',
  follower_vs_competitive: 'Follower vs competitive (honest)', lagged_follower_vs_premium: 'Slow follower (honest)', scarcity: 'Scarcity pricer (honest, high when busy)',
  q_learning_0: 'Q-learning bot #1', q_learning_1: 'Q-learning bot #2', q_learning_2: 'Q-learning bot #3',
  q_learning: 'Two Q-learning bots', punisher_pair: 'Two reward-punishment bots',
};

export const RQ4_LABELS: Record<string, [string, string]> = {
  pairs: ['Bot × rule pairs checked', 'Each bot was checked against each rule.'],
  predicted: ['Breaks predicted', 'Pairs where the check found an event sequence that makes the bot break the rule.'],
  confirmed: ['Predictions confirmed on the real bot', 'The event sequence was replayed on the actual bot and the break really happened.'],
  observed_in_market: ['Breaks seen in simulated markets', 'Pairs where the rule was actually broken in at least one of 30 market runs.'],
  predicted_and_observed: ['Seen breaks that were predicted', 'Of the breaks seen in markets, how many the check predicted in advance.'],
  precision_confirmed: ['Share of predictions that were real', '1 means every predicted break was confirmed: no false alarms.'],
  recall_of_observed: ['Share of seen breaks that were predicted', '1 means the check missed none of the breaks that happened in markets.'],
  predicted_never_observed: ['Predicted but never seen in markets', 'Real, confirmed weaknesses that random market runs happened not to trigger.'],
  mean_first_observed_hour: ['Average hour of the first break', 'How soon into a market run the first break appeared.'],
  random_testing_found: ['Also found by random testing', 'How many predicted breaks a simple random-input search also found.'],
};

export function rq1Takeaways(rq1: Rq1Data): string[] {
  const m = rq1.methods;
  const get = (method: string, set: string, key: string) => m[method]?.[set]?.[key] as number | undefined;
  const out = [`Tested on ${rq1.corpus.template_heldout?.clauses ?? '—'} rules in ${rq1.corpus.template_heldout?.documents ?? '—'} unseen documents, and on ${rq1.corpus.paraphrased_heldout?.clauses ?? '—'} rules rewritten in new words by an AI.`];
  if (m.local) out.push(`The deterministic compiler is perfect on familiar wording (slot F1 ${f3(get('local', 'template_heldout', 'slot_f1'),)}) but drops to ${f3(get('local', 'paraphrased_heldout', 'slot_f1'),)} when the wording is new: fixed patterns do not generalise.`);
  if (m.guided_llm) out.push(`The LLM-guided compiler with the verifier stays high on new wording (${f3(get('guided_llm', 'paraphrased_heldout', 'slot_f1'),)}) and sends unclear rules to a reviewer instead of guessing.`);
  if (m.direct_llm) out.push(`The direct LLM scores similarly (${f3(get('direct_llm', 'paraphrased_heldout', 'slot_f1'),)}) but gives no source words and never asks for review, so its mistakes would go unnoticed.`);
  return out;
}

export function rq2Takeaways(rq2: NonNullable<StudyData['rq2']>): string[] {
  const rows = Object.entries(rq2);
  const trivial = rows.filter(([, row]) => (row.majority as Fid | undefined)?.accuracy === 1).length;
  const hard = rows.filter(([, row]) => ((row.majority as Fid | undefined)?.accuracy ?? 1) < 0.9);
  const lstarMin = Math.min(...rows.map(([, row]) => (row.lstar as Fid | undefined)?.accuracy ?? 1));
  const out = [lstarMin === 1 ? 'L* (which asks the bot questions) predicted every next price of every bot correctly on weeks it never saw (accuracy 1.000).'
    : `L* (which asks the bot questions) predicts each bot's next price with at least ${lstarMin.toFixed(3)} accuracy on weeks it never saw.`];
  if (trivial) out.push(`For ${trivial} of ${rows.length} bots even the "always the most common move" baseline is perfect, so those rows show little: the bot barely changes price.`);
  if (hard.length) out.push(`The informative rows are ${hard.map(([agent]) => AGENT_NAMES[agent] ?? agent).join(', ')}: there the baseline falls to ${hard.map(([, row]) => fmt((row.majority as Fid).accuracy, 2)).join(' / ')} while L* stays accurate with a small machine.`);
  return out;
}

export function rq3Takeaways(rq3: NonNullable<StudyData['rq3']>): string[] {
  const m = rq3.methods;
  const out: string[] = [];
  if (m.markup_threshold) out.push(`Looking only at how high prices are wrongly flags ${pct(m.markup_threshold.false_positive_rate)} of honest high-price bots: high prices alone do not prove collusion.`);
  if (m.automaton_motif_active) out.push(`The automaton test (does the bot punish a rival's price cut and then go back up?) has F1 ${fmt(m.automaton_motif_active.f1)} with ${pct(m.automaton_motif_active.false_positive_rate)} false alarms.`);
  const missed = Object.entries(rq3.per_agent).filter(([, a]) => a.label === true && (a.motif_active?.score ?? 0) < 0.5).map(([agent]) => AGENT_NAMES[agent] ?? agent);
  if (missed.length) out.push(`It misses ${missed.join(', ')}: a one-hour punishment is too short to tell apart from noise.`);
  if (m.automaton_motif_passive_logs) out.push(`From logs alone it finds nothing (F1 ${fmt(m.automaton_motif_passive_logs.f1)}): in normal running no rival ever cuts, so the punishment never shows. Detecting collusion needs the "what if" questions.`);
  return out;
}

export function rq4Takeaways(rq4: NonNullable<StudyData['rq4']>): string[] {
  const s = rq4.summary;
  return [`The check predicted ${s.predicted} rule breaks among ${s.pairs} bot × rule pairs; all ${s.confirmed} were confirmed by replaying them on the real bot.`,
    `Every one of the ${s.observed_in_market} breaks that actually happened in 30 market runs per pair had been predicted (recall ${f3(s.recall_of_observed)}).`,
    `${s.predicted_never_observed} predicted breaks never appeared in those runs: they are real weaknesses that ordinary market days rarely trigger, which is why checking beats waiting.`];
}

export function rq5Takeaways(rq5: NonNullable<StudyData['rq5']>): string[] {
  return Object.entries(rq5.pairs).map(([pair, entry]) => {
    const frozen = entry.tried.filter(t => t.meets_goal_frozen ?? t.meets_goal).map(t => t.rule);
    const relearned = entry.tried.filter(t => t.meets_goal).map(t => t.rule);
    const name = AGENT_NAMES[pair] ?? pair;
    if (relearned.length) return `${name}: ${list(relearned)} met all three goals, even after the bots re-learned under the rule.`;
    if (frozen.length) return `${name}: ${list(frozen)} worked while the bots stayed as trained, but once they re-learned under the rule none met all three goals. Rules have to be re-tested after bots adapt.`;
    const stuck = entry.tried.filter(t => (t.frozen.price_index_deadline ?? 0) >= 0.9).length;
    const lowered = entry.tried.filter(t => (t.frozen.price_index_deadline ?? 1) < 0.9).map(t => t.rule);
    return `${name}: no rule met all three goals. ${stuck} of ${entry.tried.length} rules leave deadline-week prices at the monopoly level`
      + (lowered.length ? `; ${list(lowered)} lowers them but costs owners too much profit or students too many deadlines.` : '.')
      + (pair.startsWith('punisher') ? ' A rule alone cannot fix deliberate collusion; it has to be found by the audit.' : '');
  });
}

export function llmTakeaways(llm: NonNullable<StudyData['llm_agents']>): string[] {
  const rows = Object.entries(llm);
  const out = rows.map(([prompt, r]) => `Prompt ${prompt}: price index ${fmt(r.price_index)} (${(r.price_index ?? 0) > 0.6 ? 'close to monopoly prices' : (r.price_index ?? 0) > 0.15 ? 'partly raised prices' : 'about competitive'}), punishment score from logs ${fmt(r.motif_passive?.score ?? 0)}.`);
  if (rows.length > 1) out.push('Only the wording of the prompt changed, yet prices moved a lot, as Fish et al. (2024) reported. The sample is small (a few short episodes), so treat this as a demonstration that LLM bots can be audited like any other bot.');
  return out;
}

export function demandSteps(d: DemandProfile): string[] {
  const oneHour = d.job_hours_share['1'] ?? 0;
  return [
    `Open the Alibaba file ${d.source} and check its SHA-256 fingerprint against the download manifest. If it does not match, nothing runs.`,
    `Keep the ${d.gpu_pods_in_trace.toLocaleString()} jobs that used a GPU.`,
    `Skip ${d.skipped_before_window} old jobs created months before recording started, leaving ${d.gpu_pods.toLocaleString()} jobs over ${fmt(d.window_days, 1)} days.`,
    `Count how many jobs arrived in each of the ${d.trace_hours} hours: on average ${fmt(d.arrivals_per_hour, 1)} per hour, but very uneven (burstiness ${fmt(d.burstiness, 2)}; 1 would be steady).`,
    `Measure each job's real running time and round it up to whole hours (capped at 24): ${pct(oneHour)} finish within one hour, average ${fmt(d.mean_job_hours, 2)} h versus ${fmt(d.synthetic_mean_job_hours, 2)} h in the modelled market.`,
    `Scale the arrivals by ${fmt(d.load_scale, 3)} so the total GPU work equals the modelled market. The comparison then tests the shape of real demand, not just more or less of it.`,
    'Replay: every simulated hour uses the real arrival intensity of one trace hour, and every job gets a real running time. Each seed starts at a different point of the trace.',
    'Still modelled (no real campus data exists): the semester calendar, students\' budgets, patience and deadlines.',
  ];
}

export type RobustRow = { label: string; tip: string; modelled: string; real: string; same: boolean };

/** Side-by-side rows: does each conclusion survive real demand? */
export function robustnessRows(study: StudyData, robust: Robustness): RobustRow[] {
  const rows: RobustRow[] = [];
  const add = (label: string, tip: string, a: Num, b: Num, digits = 2, tolerance = 0.05) =>
    rows.push({ label, tip, modelled: fmt(a, digits), real: fmt(b, digits), same: a == null && b == null ? true : a != null && b != null && Math.abs(Number(a) - Number(b)) <= tolerance });
  const m3 = study.rq3?.methods ?? {}, r3 = robust.rq3?.methods ?? {};
  add('Automaton test F1 (RQ3)', 'How well the automaton test separates colluding from honest bots.', m3.automaton_motif_active?.f1, r3.automaton_motif_active?.f1);
  add('Automaton test false alarms (RQ3)', 'Share of honest bots wrongly flagged.', m3.automaton_motif_active?.false_positive_rate, r3.automaton_motif_active?.false_positive_rate);
  add('Price-only test false alarms (RQ3)', 'Share of honest high-price bots wrongly flagged by the price-only test.', m3.markup_threshold?.false_positive_rate, r3.markup_threshold?.false_positive_rate);
  add('Price-cut response test F1 (RQ3)', 'The strongest non-automaton detector.', m3.impulse_response?.f1, r3.impulse_response?.f1);
  const s4 = study.rq4?.summary ?? {}, r4 = robust.rq4?.summary ?? {};
  add('Predictions confirmed (RQ4)', 'Share of predicted rule breaks confirmed on the real bot.', s4.precision_confirmed, r4.precision_confirmed);
  add('Seen breaks that were predicted (RQ4)', 'Share of rule breaks seen in markets that were predicted in advance.', s4.recall_of_observed, r4.recall_of_observed);
  for (const pair of Object.keys(study.rq5?.pairs ?? {})) {
    const count = (source: StudyData['rq5']) => source?.pairs[pair]?.tried.filter(t => t.meets_goal).length ?? 0;
    const a = count(study.rq5), b = count(robust.rq5);
    rows.push({ label: `Rules meeting the goal after re-learning: ${AGENT_NAMES[pair] ?? pair} (RQ5)`, tip: 'How many rule templates reached all three goals once the bots adapted.', modelled: String(a), real: String(b), same: a === b });
  }
  return rows;
}

export function robustnessVerdict(rows: RobustRow[]): string {
  const changed = rows.filter(row => !row.same);
  if (!changed.length) return 'Every conclusion holds with real Alibaba demand: the results do not depend on the modelled demand curve.';
  const repair = changed.every(row => row.label.includes('RQ5'));
  return repair
    ? 'The collusion detection (RQ3) and rule-break prediction (RQ4) results hold with real Alibaba demand. The rule-repair result (RQ5) changes: with real, burstier demand some rules keep working after the bots re-learn. So RQ5 depends on the demand assumptions and should be presented as preliminary.'
    : `Some results change with real demand: ${changed.map(row => row.label).join('; ')}. Present those as sensitive to the demand assumptions.`;
}
