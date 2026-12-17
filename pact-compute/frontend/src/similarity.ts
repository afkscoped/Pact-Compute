export type ImageVector = { row: number; name: string; embedding: number[] };

// Compare only rows from the same artifact. The server validates the output shape.
export function rankImages(items: ImageVector[], index: number) {
  const query = items[index]?.embedding;
  if (!query?.length) return [];
  const norm = Math.hypot(...query);
  if (!Number.isFinite(norm) || !norm) return [];
  return items.flatMap(({ row, name, embedding }, i) => {
    if (i === index || embedding?.length !== query.length) return [];
    const dot = embedding.reduce((sum, x, j) => sum + x * query[j], 0);
    const score = dot / (norm * Math.hypot(...embedding));
    return Number.isFinite(score) ? [{ row, name, score: Math.min(1, Math.max(-1, score)) }] : [];
  }).sort((a, b) => b.score - a.score || a.row - b.row);
}
