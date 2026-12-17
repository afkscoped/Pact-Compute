// The cluster builder's logic without React, so `node --test` covers it: what a draft changes, what is wrong with it
// before the server is asked, and the request body. The server checks everything again (backend platform/builder.py).

export type MigProfile = { compute: number; memory: number; units: number; max_count: number; starts: number[] };
export type MigTable = Record<string, Record<string, MigProfile>>;  // catalogue id -> profile name -> profile
export type Layout = { mode: 'keep' | 'whole' | 'fraction' | 'mig'; mig: string[] };
export type QuotaText = { quota: string; limit: string; weight: string };
export type Draft = {
  nodeIds: string[]; pool: string; newPool: string; kubernetes: boolean | null;  // null: leave the scheduler as it is
  layout: Layout; perGpu: Record<string, Layout>; quotas: Record<string, QuotaText>;
};
export type BuilderGpu = { id: string; index?: number; catalog_id: string | null; model: string; sharing: string; mig_layout: string[]; workloads?: unknown[] };
export type BuilderNode = { id: string; kind: string; pool: string; lifecycle: string; gpus: BuilderGpu[] };
export type BuilderProject = { id: string; slug: string; name: string; queue: { quota: number; limit: number; weight: number } | null };
export type Context = { nodes: BuilderNode[]; projects: BuilderProject[]; kubernetesPools: string[]; mig: MigTable; admin: boolean };

export const NEW_POOL = '+new';
export const KEEP: Layout = { mode: 'keep', mig: [] };
export const emptyDraft = (): Draft => ({ nodeIds: [], pool: '', newPool: '', kubernetes: null, layout: KEEP, perGpu: {}, quotas: {} });

export const poolName = (draft: Draft) => draft.pool === NEW_POOL ? draft.newPool.trim() : draft.pool;
export const chosenNodes = (draft: Draft, context: Context) => context.nodes.filter(n => draft.nodeIds.includes(n.id));
export const busy = (node: BuilderNode) => node.gpus.some(g => g.workloads?.length);
export const layoutOf = (draft: Draft, gpuId: string) => draft.perGpu[gpuId] ?? draft.layout;

/** Can these slices share one GPU? First fit over the allowed start positions, like the scheduler (catalog.place_mig). */
export function migFits(table: Record<string, MigProfile> | undefined, slices: string[]): boolean {
  if (!table) return false;
  const compute = new Set<number>(), memory = new Set<number>(), counts: Record<string, number> = {};
  const range = (start: number, n: number) => Array.from({ length: n }, (_, i) => start + i);
  return slices.every(name => {
    const p = table[name];
    counts[name] = (counts[name] ?? 0) + 1;
    if (!p || counts[name] > p.max_count) return false;
    const start = p.starts.find(s => s + p.compute <= 7 && s + p.memory <= 8
      && range(s, p.compute).every(i => !compute.has(i)) && range(s, p.memory).every(i => !memory.has(i)));
    if (start === undefined) return false;
    range(start, p.compute).forEach(i => compute.add(i));
    range(start, p.memory).forEach(i => memory.add(i));
    return true;
  });
}

/** Slices that still fit next to the chosen ones. */
export const migRoom = (table: Record<string, MigProfile> | undefined, slices: string[]) =>
  Object.keys(table ?? {}).filter(name => migFits(table, [...slices, name]));

export const sameLayout = (gpu: BuilderGpu, layout: Layout) => layout.mode === 'keep'
  || (layout.mode === gpu.sharing && (layout.mode !== 'mig' || layout.mig.join() === (gpu.mig_layout ?? []).join()));

const amount = (text: string) => text.trim() === '' ? NaN : Number(text);

export function quotaProblem(q: QuotaText): string | null {
  const [quota, limit, weight] = [q.quota, q.limit, q.weight].map(amount);
  const gpus = (v: number) => Number.isFinite(v) && (v === -1 || v >= 0);
  if (!gpus(quota) || !gpus(limit)) return 'Quota and limit are numbers of GPUs, or -1 for unlimited.';
  if (limit >= 0 && quota > limit) return 'The quota cannot be above the limit.';
  if (limit >= 0 && quota === -1) return 'An unlimited quota needs an unlimited limit.';
  if (!Number.isFinite(weight) || weight < 0 || weight > 100) return 'The weight is a number from 0 to 100.';
  return null;
}

/** What is wrong with each step (nodes, pool, layout, quotas); empty lists mean the step is ready. */
export function problems(draft: Draft, context: Context): [string[], string[], string[], string[]] {
  const nodes = chosenNodes(draft, context), pool = poolName(draft);
  const onNodes = nodes.length ? [] : ['Choose at least one node.'];
  const onPool: string[] = [], onLayout: string[] = [], onQuotas: string[] = [];
  if (!pool) onPool.push('Choose a pool or name a new one.');
  else if (draft.pool === NEW_POOL && !/^[a-z0-9]([a-z0-9-]{0,38}[a-z0-9])?$/.test(pool))
    onPool.push('A pool name has 1 to 40 lowercase letters, digits or dashes and starts and ends with a letter or digit.');
  else {
    const moving = nodes.filter(n => n.pool !== pool && busy(n)).map(n => n.id);
    if (moving.length) onPool.push(`${moving.join(', ')} ${moving.length > 1 ? 'have' : 'has'} running work. Drain it first, or choose other nodes.`);
    const members = new Set([...nodes, ...context.nodes.filter(n => n.pool === pool && n.lifecycle !== 'retired')]);
    const real = [...members].filter(n => n.kind !== 'simulated').map(n => n.id);
    if ((draft.kubernetes ?? context.kubernetesPools.includes(pool)) && real.length)
      onPool.push(`${real.join(', ')} runs through the PACT agent, which Kubernetes cannot schedule. Use the built-in scheduler or a separate pool.`);
  }
  for (const gpu of nodes.flatMap(n => n.gpus)) {
    const layout = layoutOf(draft, gpu.id);
    if (sameLayout(gpu, layout)) continue;
    const table = context.mig[gpu.catalog_id ?? ''];
    if (gpu.workloads?.length) onLayout.push(`GPU ${gpu.id} has running work. Drain its node first, or keep its layout.`);
    else if (layout.mode === 'mig' && !table) onLayout.push(`GPU ${gpu.id} (${gpu.model}) does not support MIG. Choose another layout for it.`);
    else if (layout.mode === 'mig' && !layout.mig.length) onLayout.push(`Choose at least one MIG slice for GPU ${gpu.id}.`);
    else if (layout.mode === 'mig' && !migFits(table, layout.mig)) onLayout.push(`${layout.mig.join(' + ')} does not fit on GPU ${gpu.id}.`);
  }
  if (context.admin) for (const project of context.projects) {
    const text = draft.quotas[project.id], problem = text && quotaProblem(text);
    if (problem) onQuotas.push(`${project.name}: ${problem}`);
  }
  return [onNodes, onPool, onLayout, onQuotas];
}

/** The request for POST /api/v2/cluster/build: only what differs from now. */
export function planBody(draft: Draft, context: Context) {
  const pool = poolName(draft);
  const gpus = chosenNodes(draft, context).flatMap(n => n.gpus).filter(g => !sameLayout(g, layoutOf(draft, g.id))).map(g => {
    const layout = layoutOf(draft, g.id);
    return { gpu_id: g.id, mode: layout.mode, mig_layout: layout.mode === 'mig' ? layout.mig : null };
  });
  const quotas = !context.admin ? [] : context.projects.flatMap(p => {
    const text = draft.quotas[p.id];
    if (!text) return [];
    const next = { project_id: p.id, quota: amount(text.quota), limit: amount(text.limit), weight: amount(text.weight) };
    return p.queue && p.queue.quota === next.quota && p.queue.limit === next.limit && p.queue.weight === next.weight ? [] : [next];
  });
  const switched = context.admin && draft.kubernetes !== null && draft.kubernetes !== context.kubernetesPools.includes(pool);
  return { node_ids: chosenNodes(draft, context).map(n => n.id), pool, kubernetes: switched ? draft.kubernetes : null, gpus, quotas };
}
