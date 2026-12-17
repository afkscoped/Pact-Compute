// Live job page: the 10-second metering lines and their totals (unit-tested with `node --test`).
// cost_millicents is 1/1000 of a cent; 100 cents = 1 credit. Only charged lines cost the project anything.
export type MeterLine = { start: number; end: number; status: string; charged: boolean; cost_millicents: number; energy_j: number; active_fraction: number };
export type MeterRow = MeterLine & { credits: number; wh: number };
export type MeterSummary = { expectedCents: number | null; remainder: number; zeroActivity: number; lines: number; verified: number; verifiedShare: number | null; chargedCredits: number; unchargedCredits: number; wh: number };

const credits = (millicents: number) => millicents / 100_000;

export function meterRows(lines: MeterLine[], count = 12): MeterRow[] {
  return [...lines].sort((a, b) => b.start - a.start).slice(0, count)
    .map(line => ({ ...line, credits: credits(line.cost_millicents), wh: line.energy_j / 3600 }));
}

export function meterSummary(lines: MeterLine[]): MeterSummary {
  const verified = lines.filter(l => l.status === 'verified').length;
  const billable = lines.filter(l => l.charged);
  const amount = billable.reduce((sum, l) => sum + l.cost_millicents, 0);
  return {
    // /metrics returns at most the newest 2,000 windows.
    expectedCents: lines.length >= 2000 ? null : Math.floor(amount / 1000),
    remainder: amount % 1000,
    zeroActivity: billable.filter(l => l.active_fraction === 0).length,
    lines: lines.length, verified, verifiedShare: lines.length ? verified / lines.length : null,
    chargedCredits: credits(amount),
    unchargedCredits: credits(lines.filter(l => !l.charged).reduce((s, l) => s + l.cost_millicents, 0)),
    wh: lines.reduce((s, l) => s + l.energy_j, 0) / 3600,
  };
}
