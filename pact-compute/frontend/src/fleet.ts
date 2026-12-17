// How a GPU tile on the fleet map shows its health. The platform's health values are 'ok', 'suspect' and 'failed'
// (platform/models.py Gpu.health); a duplicate GPU (sybil) counts as failed.
export type GpuHealth = { health: string; sybil?: string | null };

export function gpuAlert(gpu: GpuHealth): 'failed' | 'warning' | null {
  if (gpu.health === 'failed' || gpu.sybil) return 'failed';
  return gpu.health && gpu.health !== 'ok' ? 'warning' : null;
}
