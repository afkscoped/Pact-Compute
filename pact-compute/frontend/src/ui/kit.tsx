// Control-room kit: small, dense building blocks shared by the workspaces. One accent colour for "yours / selected";
// green, amber and red are used only for status. Every visual carries a text equivalent for screen readers.
import type { ReactNode } from 'react';
import { cn } from '../lib/cn';
import { Card } from './index';

export type Tone = 'slate' | 'green' | 'gold' | 'red' | 'blue';

export function Stat({ label, value, hint, tone, icon }: { label: string; value: ReactNode; hint?: ReactNode; tone?: Tone; icon?: ReactNode }) {
  return <Card className="relative overflow-hidden p-4">
    {tone && tone !== 'slate' && <span aria-hidden="true" className={cn('absolute inset-y-0 left-0 w-[3px]', toneBg[tone])} />}
    <div className="flex items-center justify-between gap-2 text-[12px] font-medium text-text-2"><span>{label}</span>{icon && <span className="text-muted">{icon}</span>}</div>
    <div className="mt-1.5 text-[26px] font-semibold leading-none tracking-tight tabular-nums">{value}</div>
    {hint && <p className="mt-1.5 text-[11.5px] text-muted">{hint}</p>}
  </Card>;
}

const toneBg: Record<Tone, string> = { slate: 'bg-muted', green: 'bg-success', gold: 'bg-warning', red: 'bg-danger', blue: 'bg-primary' };
const toneSoft: Record<Tone, string> = { slate: 'bg-raised text-text-2', green: 'bg-success-soft text-success', gold: 'bg-warning-soft text-warning', red: 'bg-danger-soft text-danger', blue: 'bg-primary-soft text-primary' };

export function Meter({ value, warn = 0.8, wide = false }: { value: number; warn?: number; wide?: boolean }) {
  const v = Math.max(0, Math.min(1, value));
  return <span className={cn('inline-block h-1.5 overflow-hidden rounded-full bg-raised align-middle', wide ? 'w-full' : 'w-16')} role="img" aria-label={Math.round(v * 100) + '%'}>
    <span className={cn('block h-full rounded-full transition-[width] duration-500', v >= warn ? 'bg-warning' : 'bg-primary')} style={{ width: v * 100 + '%' }} /></span>;
}

export function Badge({ children, tone = 'slate' }: { children: ReactNode; tone?: Tone }) {
  return <span className={cn('inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-semibold', toneSoft[tone])}>{children}</span>;
}

export function StatusDot({ tone, pulse = false, label }: { tone: Tone; pulse?: boolean; label?: string }) {
  return <span className="relative inline-flex h-2 w-2 shrink-0" role={label ? 'img' : undefined} aria-label={label} aria-hidden={label ? undefined : true}>
    {pulse && <span className={cn('absolute inset-0 animate-ping rounded-full opacity-60', toneBg[tone])} />}
    <span className={cn('relative inline-flex h-2 w-2 rounded-full', toneBg[tone])} /></span>;
}

/** A progress ring with the percentage in the middle. */
export function Ring({ value, size = 44, label }: { value: number | null | undefined; size?: number; label: string }) {
  const v = value == null ? 0 : Math.max(0, Math.min(1, value));
  const r = size / 2 - 4;
  const c = 2 * Math.PI * r;
  return <span className="relative inline-grid shrink-0 place-items-center" style={{ width: size, height: size }} role="img" aria-label={`${label}: ${value == null ? 'unknown' : Math.round(v * 100) + '%'}`}>
    <svg width={size} height={size} className="-rotate-90"><circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke="var(--raised)" strokeWidth={4} />
      <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke="var(--primary)" strokeWidth={4} strokeLinecap="round" strokeDasharray={c} strokeDashoffset={c * (1 - v)} className="transition-[stroke-dashoffset] duration-700" /></svg>
    <span className="absolute text-[10.5px] font-semibold tabular-nums">{value == null ? '—' : Math.round(v * 100) + '%'}</span>
  </span>;
}

/** Quota, used and borrowed on one bar: the guaranteed part in the accent colour, borrowing beyond it in amber. */
export function QuotaBar({ quota, used, limit }: { quota: number; used: number; limit?: number }) {
  const scale = Math.max(quota > 0 ? quota : 0, used, limit && limit > 0 ? limit : 0, 1);
  const within = Math.min(used, quota > 0 ? quota : 0);
  const borrowed = Math.max(0, used - Math.max(quota, 0));
  return <div className="relative h-2.5 w-full overflow-hidden rounded-full bg-raised" role="img"
    aria-label={`${used.toFixed(2)} GPU in use of a ${quota < 0 ? 'unlimited' : quota.toFixed(2)} GPU quota${borrowed ? `, ${borrowed.toFixed(2)} borrowed` : ''}`}>
    <span className="absolute inset-y-0 left-0 bg-primary" style={{ width: (within / scale) * 100 + '%' }} />
    {borrowed > 0 && <span className="absolute inset-y-0 bg-warning" style={{ left: (within / scale) * 100 + '%', width: (borrowed / scale) * 100 + '%' }} />}
    {quota > 0 && <span className="absolute -inset-y-px w-0.5 bg-text" style={{ left: `calc(${(quota / scale) * 100}% - 1px)` }} />}
  </div>;
}

/** A tiny line chart (no axes) for live cards. */
export function Sparkline({ values, max = 100, height = 28, label }: { values: number[]; max?: number; height?: number; label: string }) {
  if (values.length < 2) return <span className="block text-[11px] text-muted" style={{ height }}>no samples yet</span>;
  const w = 120;
  const points = values.map((v, i) => `${(i / (values.length - 1)) * w},${height - (Math.min(max, Math.max(0, v)) / max) * (height - 2) - 1}`).join(' ');
  return <svg viewBox={`0 0 ${w} ${height}`} preserveAspectRatio="none" className="block w-full" style={{ height }} role="img" aria-label={label}>
    <polyline points={points} fill="none" stroke="var(--primary)" strokeWidth={1.5} vectorEffect="non-scaling-stroke" /></svg>;
}

/** Section heading inside a workspace page: a title, an optional count and a link or action on the right. */
export function SectionTitle({ children, count, action }: { children: ReactNode; count?: number; action?: ReactNode }) {
  return <div className="flex items-end justify-between gap-3">
    <h2 className="flex items-center gap-2 text-[13px] font-semibold uppercase tracking-[.07em] text-text-2">{children}{count != null && <span className="rounded-md bg-raised px-1.5 py-px text-[11px] tabular-nums text-muted">{count}</span>}</h2>
    {action}</div>;
}

export const tones = { toneBg, toneSoft };
