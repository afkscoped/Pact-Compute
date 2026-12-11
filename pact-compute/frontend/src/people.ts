// Per-person page: the sign-in timeline in plain words (unit-tested with `node --test`).
// Kinds are the AuthEvent kinds written by backend/pact/platform/identity.py.
export type AuthEvent = { kind: string; at: number; ip: string | null; user_agent: string | null; details: Record<string, unknown> };
export type TimelineRow = { at: number; text: string; tone: 'ok' | 'warn' | 'bad' | 'info'; where: string };

const LABELS: Record<string, [string, TimelineRow['tone']]> = {
  login_ok: ['Signed in', 'ok'],
  login_failed: ['Wrong username or password', 'warn'],
  account_locked: ['Account locked after repeated failures', 'bad'],
  login_blocked: ['Sign-in refused', 'bad'],
  mfa_failed: ['Wrong authentication code', 'warn'],
  mfa_enrolled: ['Set up an authenticator app (MFA)', 'info'],
  mfa_reset: ['MFA reset by an administrator', 'info'],
  password_changed: ['Changed their password', 'info'],
  password_reset: ['Password reset by an administrator', 'info'],
  account_created: ['Account created', 'info'],
  token_created: ['Created an API token', 'info'],
  token_revoked: ['API token revoked', 'info'],
  ssh_key_added: ['Added an SSH key', 'info'],
};

function reason(details: Record<string, unknown>): string {
  const why = details.reason;
  if (why === 'locked') return 'the account was locked';
  if (why === 'admin_mfa_required') return 'administrators must set up MFA first';
  return typeof why === 'string' && why ? why.replace(/_/g, ' ') : '';
}

export function timeline(events: AuthEvent[]): TimelineRow[] {
  return [...events].sort((a, b) => b.at - a.at).map(e => {
    let [text, tone] = LABELS[e.kind] ?? [e.kind.replace(/_/g, ' '), 'info' as const];
    if (e.kind.startsWith('status_')) [text, tone] = [`Status set to ${e.kind.slice(7)}`, e.kind === 'status_active' ? 'ok' : 'bad'];
    const why = reason(e.details ?? {});
    if (why && (e.kind === 'login_blocked' || e.kind.startsWith('status_') || e.kind === 'login_failed')) text += `: ${why}`;
    if (e.kind === 'login_ok' && e.details?.mfa) text += ' with MFA';
    const by = typeof e.details?.by === 'string' ? ` (by ${e.details.by})` : '';
    return { at: e.at, text: text + by, tone, where: [e.ip, e.user_agent].filter(Boolean).join(' · ') };
  });
}
