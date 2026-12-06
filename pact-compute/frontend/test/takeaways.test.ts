import assert from 'node:assert/strict';
import { test } from 'node:test';
import { demandSteps, robustnessRows, robustnessVerdict, rq3Takeaways, rq4Takeaways, rq5Takeaways, type DemandProfile, type StudyData } from '../src/help/takeaways.ts';

const detector = (f1: number, fpr: number) => ({ precision: 1, recall: 0.83, f1, false_positive_rate: fpr });
const pair = (meets: boolean[]) => ({ baseline: {}, chosen: null, tried: meets.map((m, i) => ({ rule: 'rule ' + i, meets_goal: m, meets_goal_frozen: true, frozen: {} })) });
const study = (repairs: boolean[]): StudyData => ({
  rq3: { methods: { markup_threshold: detector(0.625, 0.714), automaton_motif_active: detector(0.909, 0), automaton_motif_passive_logs: detector(0, 0) },
    per_agent: { punisher_l1: { label: true, motif_active: { score: 0 } }, punisher_l2: { label: true, motif_active: { score: 1 } } } },
  rq4: { summary: { pairs: 96, predicted: 70, confirmed: 70, observed_in_market: 16, predicted_and_observed: 16, precision_confirmed: 1, recall_of_observed: 1, predicted_never_observed: 54 } },
  rq5: { pairs: { q_learning: pair(repairs) } },
});

test('takeaways quote the numbers they summarise', () => {
  const rq3 = rq3Takeaways(study([false]).rq3!).join(' ');
  assert.match(rq3, /71% of honest/);
  assert.match(rq3, /F1 0\.91 with 0% false alarms/);
  assert.match(rq3, /misses Reward-punishment, 1-hour punishment/);
  assert.match(rq4Takeaways(study([false]).rq4!).join(' '), /predicted 70 .* 96 .* all 70 were confirmed/);
  assert.match(rq5Takeaways(study([false]).rq5!)[0], /once they re-learned under the rule none met all three goals/);
  assert.match(rq5Takeaways(study([true]).rq5!)[0], /rule 0 met all three goals/);
  const stuck = { pairs: { punisher_pair: { baseline: {}, chosen: null, tried: [{ rule: 'cap', meets_goal: false, meets_goal_frozen: false, frozen: { price_index_deadline: 1 } }, { rule: 'strict cap', meets_goal: false, meets_goal_frozen: false, frozen: { price_index_deadline: -0.4 } }] } } };
  assert.match(rq5Takeaways(stuck)[0], /no rule met all three goals. 1 of 2 rules leave .* strict cap lowers them .* audit/);
});

test('robustness verdict says which conclusions hold and which change', () => {
  const same = robustnessRows(study([false]), { demand: {} as DemandProfile, rq3: study([false]).rq3, rq4: study([false]).rq4, rq5: study([false]).rq5 });
  assert.ok(same.every(row => row.same));
  assert.match(robustnessVerdict(same), /Every conclusion holds/);
  const changed = robustnessRows(study([false]), { demand: {} as DemandProfile, rq3: study([true]).rq3, rq4: study([true]).rq4, rq5: study([true, true]).rq5 });
  assert.deepEqual(changed.filter(row => !row.same).map(row => [row.modelled, row.real]), [['0', '2']]);
  assert.match(robustnessVerdict(changed), /RQ5\) changes/);
});

test('real-data steps use the measured profile', () => {
  const steps = demandSteps({ source: 'openb.csv', gpu_pods_in_trace: 7064, gpu_pods: 7039, window_days: 34.29, skipped_before_window: 25, trace_hours: 823, jobs_with_length: 6178,
    arrivals_per_hour: 8.553, burstiness: 5.98, hours_without_arrivals: 0.03, mean_job_hours: 1.805, synthetic_mean_job_hours: 2.426, load_scale: 0.803, job_hours_share: { 1: 0.8126 } });
  assert.match(steps.join(' '), /7,064 jobs.*Skip 25.*7,039 jobs over 34\.3 days.*823 hours.*81% finish within one hour.*0\.803/);
});
