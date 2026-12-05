import { useCallback, useEffect, useState, type FormEvent } from 'react';
import { ArrowDownLeft, ArrowUpRight, Coins, Gift, Landmark, Lock, Unlock, Wallet as WalletIcon } from 'lucide-react';
import { toast } from 'sonner';
import { api, date, Empty, message, Page, Panel, post, RetryNotice, type User } from './shared';
import { Button, Card, Skeleton } from './ui';
import { cn } from './lib/cn';

export type LedgerRow = { id: string; kind: string; amount_cents: number; held_delta_cents: number; balance_after_cents: number; ref_type: string | null; ref_id: string | null; note: string | null; at: number };
export type WalletView = { id: string; kind: 'member' | 'treasury'; balance_cents: number; held_cents: number; available_cents: number; weekly_grant_cents: number; entries: LedgerRow[]; username?: string | null; member_id: string | null };
type WorkspaceView = { treasury: WalletView | null; wallets: WalletView[]; weekly_grant_cents: number };

export const credits = (cents: number | null | undefined) => cents == null ? '—' : (cents / 100).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 });

const kinds: Record<string, { label: string; icon: typeof Gift; tone: string }> = {
  grant: { label: 'Weekly grant', icon: Gift, tone: 'text-success' },
  adjust: { label: 'Top-up', icon: ArrowDownLeft, tone: 'text-success' },
  hold: { label: 'Hold', icon: Lock, tone: 'text-warning' },
  release: { label: 'Hold released', icon: Unlock, tone: 'text-muted' },
  charge: { label: 'GPU usage', icon: ArrowUpRight, tone: 'text-danger' },
  payout: { label: 'Earned', icon: ArrowDownLeft, tone: 'text-success' },
};

/** Compact balance shown in the top bar; refreshes every 15 s. */
export function CreditChip() {
  const [wallet, setWallet] = useState<WalletView | null>(null);
  useEffect(() => {
    let live = true;
    const load = () => api<WalletView>('/credits/wallet').then(w => { if (live) setWallet(w); }).catch(() => undefined);
    void load();
    const timer = window.setInterval(load, 15000);
    return () => { live = false; window.clearInterval(timer); };
  }, []);
  if (!wallet) return null;
  return <a href="#/credits" className="hidden items-center gap-2 rounded-full border border-border bg-panel-2 py-1 pl-1.5 pr-3 text-xs font-semibold text-text transition-colors hover:border-primary-line sm:inline-flex"
    aria-label={`Credits: ${credits(wallet.available_cents)} available`}>
    <span className="grid h-5 w-5 place-items-center rounded-full bg-primary-soft text-primary"><Coins size={12} /></span>
    {credits(wallet.available_cents)}<span className="font-medium text-muted">cr</span></a>;
}

function Stat({ label, value, hint, icon: Icon, accent }: { label: string; value: string; hint: string; icon: typeof Gift; accent?: boolean }) {
  return <Card className={cn('relative overflow-hidden p-5', accent && 'border-primary-line bg-[radial-gradient(ellipse_at_100%_0%,color-mix(in_srgb,var(--primary)_22%,transparent),transparent_60%),var(--panel)]')}>
    <div className="flex items-center justify-between text-[13px] text-text-2">{label}<span className="grid h-8 w-8 place-items-center rounded-lg bg-primary-soft text-primary"><Icon size={16} /></span></div>
    <div className="mt-3 text-3xl font-semibold tracking-tight tabular-nums">{value}<span className="ml-1.5 text-base font-medium text-muted">cr</span></div>
    <p className="mt-1 text-xs text-muted">{hint}</p>
  </Card>;
}

function Ledger({ rows }: { rows: LedgerRow[] }) {
  if (!rows.length) return <Empty title="No ledger entries yet">Grants, holds, charges and earnings appear here.</Empty>;
  return <div className="table-wrap"><table><thead><tr><th>Entry</th><th>When</th><th className="!text-right">Amount</th><th className="!text-right">Held</th><th className="!text-right">Balance</th></tr></thead>
    <tbody>{rows.map(row => {
      const kind = kinds[row.kind] ?? { label: row.kind, icon: Coins, tone: 'text-muted' };
      const Icon = kind.icon;
      return <tr key={row.id}>
        <td><div className="flex items-center gap-2.5"><span className={cn('grid h-7 w-7 place-items-center rounded-lg bg-raised', kind.tone)}><Icon size={14} /></span>
          <div><strong className="text-[13px] font-semibold">{kind.label}</strong>{row.note && <small>{row.note}{row.ref_type === 'job' && row.ref_id ? <> · <a href={'#/jobs/' + row.ref_id}>job {row.ref_id.slice(0, 8)}</a></> : null}</small>}</div></div></td>
        <td>{date(row.at)}</td>
        <td className={cn('text-right font-semibold', row.amount_cents > 0 ? 'text-success' : row.amount_cents < 0 ? 'text-danger' : 'text-muted')}>{row.amount_cents > 0 ? '+' : ''}{row.amount_cents ? credits(row.amount_cents) : '—'}</td>
        <td className="text-right text-muted">{row.held_delta_cents ? (row.held_delta_cents > 0 ? '+' : '') + credits(row.held_delta_cents) : '—'}</td>
        <td className="text-right tabular-nums">{credits(row.balance_after_cents)}</td>
      </tr>;
    })}</tbody></table></div>;
}

function GrantForm({ onDone }: { onDone: () => void }) {
  const [amount, setAmount] = useState('10');
  const [note, setNote] = useState('TA top-up');
  const [busy, setBusy] = useState(false);
  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    try {
      const result = await post<{ wallets: unknown[] }>('/credits/grants', { credits: Number(amount), note });
      toast.success(`Granted ${amount} credits to ${result.wallets.length} student wallet${result.wallets.length === 1 ? '' : 's'}`);
      onDone();
    } catch (failure) { toast.error(message(failure)); }
    finally { setBusy(false); }
  }
  return <form className="grid gap-3 sm:grid-cols-[120px_1fr_auto] sm:items-end" onSubmit={submit}>
    <label>Credits<input type="number" min={0.01} max={10000} step={0.01} value={amount} required onChange={e => setAmount(e.target.value)} /></label>
    <label>Note<input value={note} maxLength={200} onChange={e => setNote(e.target.value)} /></label>
    <Button variant="primary" type="submit" disabled={busy}><Gift size={15} />{busy ? 'Granting…' : 'Grant to all students'}</Button>
  </form>;
}

export function Credits({ user }: { user: User }) {
  const [wallet, setWallet] = useState<WalletView | null>(null);
  const [space, setSpace] = useState<WorkspaceView | null>(null);
  const [error, setError] = useState('');
  const manager = ['admin', 'operator', 'producer'].includes(user.role);
  const load = useCallback(async () => {
    try {
      setWallet(await api<WalletView>('/credits/wallet'));
      if (manager) setSpace(await api<WorkspaceView>('/credits/workspace'));
      setError('');
    } catch (failure) { setError(message(failure)); }
  }, [manager]);
  useEffect(() => { void load(); }, [load]);
  return <Page title="Credits" subtitle="Campus credits are numbers only — no real money. Students receive a weekly grant; bookings hold the maximum charge and settle to actual GPU usage when the job ends.">
    {error && <RetryNotice onRetry={() => void load()}>{error}</RetryNotice>}
    {!wallet ? <div className="grid gap-3 md:grid-cols-3">{[0, 1, 2].map(i => <Skeleton key={i} className="h-32" />)}</div> : <>
      <div className="grid gap-3 md:grid-cols-3">
        <Stat accent label="Available to spend" value={credits(wallet.available_cents)} hint="Balance minus credits held for open bookings" icon={WalletIcon} />
        <Stat label="Held for bookings" value={credits(wallet.held_cents)} hint="Released or charged when each job finishes" icon={Lock} />
        <Stat label="Weekly grant" value={credits(wallet.weekly_grant_cents)} hint="Added automatically at the start of every ISO week" icon={Gift} />
      </div>
      <Panel title="Your ledger" subtitle="Every grant, hold, charge and payout, newest first. Each row is written once and never edited.">
        <Ledger rows={wallet.entries} />
      </Panel>
    </>}
    {manager && space && <div className="content-grid">
      <Panel title="Workspace treasury" subtitle="Credits this workspace earned by serving GPU-hours.">
        <div className="mb-4 flex items-center gap-3"><span className="grid h-10 w-10 place-items-center rounded-xl bg-accent-soft text-accent"><Landmark size={18} /></span>
          <div><div className="text-2xl font-semibold tabular-nums">{credits(space.treasury?.balance_cents ?? 0)} <span className="text-sm font-medium text-muted">cr earned</span></div>
            <small>{space.wallets.length} member wallet{space.wallets.length === 1 ? '' : 's'} in this workspace</small></div></div>
        {space.treasury && <Ledger rows={space.treasury.entries} />}
      </Panel>
      <Panel title="Member wallets" subtitle={['admin', 'operator'].includes(user.role) ? 'Top up every student wallet, for example a TA grant before a deadline week.' : 'Balances in this workspace.'}>
        {['admin', 'operator'].includes(user.role) && <div className="mb-4"><GrantForm onDone={() => void load()} /></div>}
        {space.wallets.length ? <div className="table-wrap"><table><thead><tr><th>Member</th><th className="!text-right">Available</th><th className="!text-right">Held</th></tr></thead>
          <tbody>{space.wallets.map(w => <tr key={w.id}><td>{w.username ?? w.member_id}</td><td className="text-right tabular-nums">{credits(w.available_cents)}</td><td className="text-right tabular-nums text-muted">{credits(w.held_cents)}</td></tr>)}</tbody></table></div>
          : <Empty title="No wallets yet">Wallets open the first time a member signs in.</Empty>}
      </Panel>
    </div>}
  </Page>;
}
