// Pure helpers for the explainable governance pages (scheduler internals, policy automata, GPU reputation), kept free
// of React so `node --test` checks them: stepping a DFA, grouping its edges for drawing, replaying scheduler actions on
// a GPU board, and the probability of catching a cheater.

export type DfaState = { id: string; label: string; accepting: boolean; violation: boolean };
export type Dfa = {
  states: DfaState[]; initial: string; delta: Record<string, Record<string, string>>; alphabet: { letter: string; meaning: string }[];
  ltlf: string | null; dwyer: { pattern: string; scope: string; template: string; binding: Record<string, string> };
  examples: Record<string, string[]>; notes: string[]; citations?: Record<string, string>;
};
export type Verdict = 'accepting' | 'open' | 'violated';
export type Step = { letter: string; from: string; state: string; verdict: Verdict };

export function verdictOf(dfa: Dfa, stateId: string): Verdict {
  const s = dfa.states.find(x => x.id === stateId);
  return !s ? 'open' : s.violation ? 'violated' : s.accepting ? 'accepting' : 'open';
}

/** States visited by a trace, one step per event. Unknown letters are skipped (the DFA is complete over its alphabet). */
export function runTrace(dfa: Dfa, trace: string[]): Step[] {
  const steps: Step[] = [];
  let state = dfa.initial;
  for (const letter of trace) {
    const next = dfa.delta[state]?.[letter];
    if (next === undefined) continue;
    steps.push({ letter, from: state, state: next, verdict: verdictOf(dfa, next) });
    state = next;
  }
  return steps;
}

export type EdgeGroup = { from: string; to: string; letters: string[]; all: boolean };

/** One drawn arrow per (from, to) pair with every letter that takes it; `all` when every letter does. */
export function groupEdges(dfa: Dfa): EdgeGroup[] {
  const order = dfa.alphabet.map(a => a.letter);
  const groups = new Map<string, EdgeGroup>();
  for (const s of dfa.states) {
    for (const letter of order) {
      const to = dfa.delta[s.id]?.[letter];
      if (to === undefined) continue;
      const key = s.id + '\u0000' + to;
      const g = groups.get(key) ?? { from: s.id, to, letters: [], all: false };
      g.letters.push(letter);
      groups.set(key, g);
    }
  }
  for (const g of groups.values()) g.all = g.letters.length === order.length;
  return [...groups.values()];
}

// ------------------------------------------------------------------------------------------------ scheduler board

export type BoardJob = { workload: string; queue: string; units: number; borrowed: boolean };
export type Board = Record<string, BoardJob[]>;
export type SchedAction = { kind: string; workload: string; queue: string; message: string; gpus?: string[]; units?: number; borrowed?: number; [key: string]: unknown };

export function profileUnits(profile: string): number {
  if (profile === 'whole') return 1;
  if (profile.startsWith('fraction-')) return Number(profile.slice(9)) || 0;
  return 1;
}

export function boardFrom(gpus: { gpu: string; jobs: { workload: string; queue: string; profile: string; over_quota: boolean }[] }[]): Board {
  const out: Board = {};
  for (const g of gpus) out[g.gpu] = g.jobs.map(j => ({ workload: j.workload, queue: j.queue, units: profileUnits(j.profile), borrowed: j.over_quota }));
  return out;
}

/** The GPU board after one scheduler action: allocate/backfill add the workload (split over its GPUs), reclaim/preempt
 *  remove it; consolidate and wait change nothing on the board. Returns a new board. */
export function applyAction(board: Board, action: SchedAction): Board {
  const next: Board = Object.fromEntries(Object.entries(board).map(([gpu, jobs]) => [gpu, jobs.slice()]));
  const gpus = action.gpus ?? [];
  if (action.kind === 'allocate' || action.kind === 'backfill') {
    const per = (action.units ?? gpus.length) / Math.max(1, gpus.length);
    for (const gpu of gpus) (next[gpu] ??= []).push({ workload: action.workload, queue: action.queue, units: per, borrowed: action.kind === 'backfill' });
  } else if (action.kind === 'reclaim' || action.kind === 'preempt') {
    for (const gpu of Object.keys(next)) next[gpu] = next[gpu].filter(j => j.workload !== action.workload);
  }
  return next;
}

// ------------------------------------------------------------------------------------------------ reputation

/** P(at least one check lands on a cheated job within m jobs) at a fixed check rate p and cheat rate c. */
export function caughtWithin(p: number, m: number, cheatRate = 1): number {
  return 1 - Math.pow(1 - p * cheatRate, m);
}

export function caughtCurve(p: number, jobs: number, cheatRate = 1): { m: number; probability: number }[] {
  return Array.from({ length: jobs }, (_, i) => ({ m: i + 1, probability: caughtWithin(p, i + 1, cheatRate) }));
}

/** Smallest m with P(caught within m) >= target, or null if p * c is 0. */
export function jobsToCatch(p: number, target: number, cheatRate = 1): number | null {
  const q = p * cheatRate;
  if (q <= 0) return null;
  if (q >= 1) return 1;
  return Math.ceil(Math.log(1 - target) / Math.log(1 - q));
}
