// Illustrative work-v1 defaults. Keep integer millicents until display.
export function settle(accepted: number, refunded: number) {
  if (![accepted, refunded].every(Number.isInteger) || refunded < 0 || refunded > accepted || accepted > 120)
    throw new RangeError('Expected 0 ≤ refunded ≤ accepted ≤ 120');
  const hold = 120 * 10000, refund = refunded * 10000;
  const net = (accepted - refunded) * 10000, producer = net * 8 / 10;
  return { hold, release: hold - accepted * 10000, refund, net, producer, platform: net - producer };
}
