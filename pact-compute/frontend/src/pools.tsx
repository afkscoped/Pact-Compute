// Pool and machine pickers fed by the fleet, so real and simulated (KWOK-style) GPUs appear as choices everywhere a
// form asks for a pool or a node, each labelled with what it is.
import { useV2 } from './v2';

type FleetNode = { id: string; name?: string; pool: string; provenance: string; gpus?: { model?: string }[] };
export type PoolChoice = { pool: string; real: number; simulated: number; label: string };

export function usePools() {
  const { data } = useV2<{ nodes: FleetNode[] }>('/fleet', 30000);
  const nodes = data?.nodes ?? [];
  const by = new Map<string, PoolChoice>();
  for (const n of nodes) {
    const p = by.get(n.pool) ?? { pool: n.pool, real: 0, simulated: 0, label: '' };
    const gpus = Math.max(1, n.gpus?.length ?? 1);
    if (n.provenance === 'simulated') p.simulated += gpus; else p.real += gpus;
    by.set(n.pool, p);
  }
  const pools = [...by.values()].sort((a, b) => a.pool.localeCompare(b.pool)).map(p => ({ ...p,
    label: `${p.pool} · ${[p.real && `${p.real} real GPU${p.real > 1 ? 's' : ''}`, p.simulated && `${p.simulated} simulated (KWOK) GPU${p.simulated > 1 ? 's' : ''}`].filter(Boolean).join(' + ')}` }));
  return { pools, nodes, loaded: !!data };
}

/** A pool dropdown; falls back to a text box when the fleet lists no pools (for example a new organisation). */
export function PoolSelect({ value, onChange, empty, required }: { value: string; onChange: (pool: string) => void; empty?: string; required?: boolean }) {
  const { pools, loaded } = usePools();
  if (loaded && !pools.length) return <input value={value} required={required} placeholder="pool name, e.g. campus" onChange={e => onChange(e.target.value)} />;
  return <select value={value} required={required} onChange={e => onChange(e.target.value)}>
    {empty !== undefined && <option value="">{empty}</option>}
    {value && !pools.some(p => p.pool === value) && <option value={value}>{value}</option>}
    {pools.map(p => <option key={p.pool} value={p.pool}>{p.label}</option>)}
  </select>;
}

/** A machine dropdown (optional pin), real and simulated machines, filtered to a pool when one is chosen. */
export function NodeSelect({ value, onChange, pool }: { value: string; onChange: (node: string) => void; pool?: string }) {
  const { nodes } = usePools();
  const list = nodes.filter(n => !pool || n.pool === pool);
  return <select value={value} onChange={e => onChange(e.target.value)}>
    <option value="">Any eligible machine</option>
    {list.map(n => <option key={n.id} value={n.id}>{(n.name || n.id)} · {n.pool} · {n.provenance === 'simulated' ? 'simulated (KWOK)' : 'real'}{n.gpus?.[0]?.model ? ` · ${n.gpus[0].model}` : ''}</option>)}
  </select>;
}
