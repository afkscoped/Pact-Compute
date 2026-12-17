// Explainable-AI kit used on top of help/kit.tsx: where each number comes from, why each decision was made, what would
// have changed it, how to reproduce a result, and what to look at next. Every component renders the data it is given;
// none of them invents text, so an explanation is only as good as the decision record behind it.
import type { ReactNode } from 'react';
import { ArrowRight, FlaskConical, GitBranch, HelpCircle, Sigma } from 'lucide-react';
import { GLOSSARY } from './content';
import { Term, Tip, useHelp } from './kit';

export type Provenance = 'measured' | 'real-trace' | 'calibrated' | 'modelled' | 'simulated';

export const PROVENANCE: Record<Provenance, { label: string; tip: string; tone: string }> = {
  measured: { label: 'Measured', tip: 'Read from a real GPU (NVML sensors, signed receipts) while the job ran.', tone: 'text-success border-[var(--success-line)] bg-success-soft' },
  'real-trace': { label: 'Real trace', tip: 'Taken from a published real-world dataset (Alibaba GPU cluster trace, NESO grid data), checked by SHA-256.', tone: 'text-success border-[var(--success-line)] bg-success-soft' },
  calibrated: { label: 'Calibrated', tip: 'Simulated, but from a model fitted to our real GPU measurements; its validation error is reported.', tone: 'text-accent border-border bg-accent-soft' },
  modelled: { label: 'Modelled', tip: 'Computed from a stated assumption or formula; same inputs, same result.', tone: 'text-warning border-[var(--warning-line)] bg-warning-soft' },
  simulated: { label: 'Simulated', tip: 'Produced by a seeded simulation of hardware we do not own. Never mixed with measurements.', tone: 'text-warning border-[var(--warning-line)] bg-warning-soft' },
};

/** Small chip saying where a number comes from. */
export function ProvenanceChip({ kind, detail }: { kind: Provenance; detail?: string }) {
  const p = PROVENANCE[kind];
  return <Tip text={p.tip + (detail ? ' ' + detail : '')}>
    <span tabIndex={0} className={'inline-flex items-center rounded-full border px-2 py-0.5 text-[11px] font-semibold ' + p.tone}>{p.label}</span>
  </Tip>;
}

export type Reason = { label: string; value?: ReactNode; ok?: boolean; detail?: ReactNode };

/** "Why?" panel for one decision: the outcome, each reason with its number, and what would have changed it. */
export function WhyPanel({ title = 'Why?', outcome, reasons, counterfactual, provenance, children }: {
  title?: string; outcome: ReactNode; reasons: Reason[]; counterfactual?: ReactNode; provenance?: Provenance; children?: ReactNode;
}) {
  return <section className="rounded-[var(--radius)] border border-border bg-panel-2 px-4 py-3 text-[13px] leading-relaxed" aria-label={title}>
    <div className="flex flex-wrap items-center gap-2">
      <HelpCircle size={15} className="text-primary" /><strong className="text-text">{title}</strong>
      {provenance && <ProvenanceChip kind={provenance} />}
    </div>
    <p className="mt-1 text-text">{outcome}</p>
    {reasons.length > 0 && <ol className="mt-2 space-y-1">{reasons.map((r, i) =>
      <li key={i} className="flex flex-wrap gap-x-2">
        <span aria-hidden className={r.ok === undefined ? 'text-muted' : r.ok ? 'text-success' : 'text-danger'}>{r.ok === undefined ? '•' : r.ok ? '✓' : '✗'}</span>
        <span className="sr-only">{r.ok === undefined ? '' : r.ok ? 'passed: ' : 'failed: '}</span>
        <span className="text-text-2">{r.label}</span>
        {r.value !== undefined && <strong className="tabular-nums text-text">{r.value}</strong>}
        {r.detail && <span className="w-full pl-5 text-xs text-muted">{r.detail}</span>}
      </li>)}</ol>}
    {counterfactual && <p className="mt-2 border-t border-border pt-2 text-text-2"><strong className="text-text">What would have changed it: </strong>{counterfactual}</p>}
    {children}
  </section>;
}

/** A formula shown twice: symbolically, then with the live numbers substituted, then the result. */
export function Formula({ symbolic, filled, result, note }: { symbolic: string; filled?: string; result?: ReactNode; note?: ReactNode }) {
  return <div className="rounded-lg border border-border bg-panel px-3 py-2 font-mono text-[12.5px]">
    <div className="flex items-center gap-2 text-text"><Sigma size={13} className="text-primary" aria-hidden />{symbolic}</div>
    {filled && <div className="pl-5 text-text-2">= {filled}</div>}
    {result !== undefined && <div className="pl-5 font-semibold text-text">= {result}</div>}
    {note && <div className="mt-1 pl-5 font-sans text-xs text-muted">{note}</div>}
  </div>;
}

/** One-sentence verdict written from the numbers by the caller, coloured by how good it is. */
export function Verdict({ tone, children }: { tone: 'good' | 'mixed' | 'bad'; children: ReactNode }) {
  const cls = tone === 'good' ? 'border-[var(--success-line)] bg-success-soft' : tone === 'bad' ? 'border-[var(--danger-line,var(--border))] bg-danger-soft' : 'border-[var(--warning-line)] bg-warning-soft';
  return <p role="status" className={'rounded-lg border px-3 py-2 text-[13px] text-text ' + cls}>{children}</p>;
}

/** Numbered figure with a caption and, when plain English is on, a plain-words reading. */
export function Fig({ n, caption, plain, children }: { n: string | number; caption: ReactNode; plain?: ReactNode; children: ReactNode }) {
  const { plain: on } = useHelp();
  return <figure className="space-y-2">
    {children}
    <figcaption className="text-xs text-muted"><strong className="text-text-2">Figure {n}.</strong> {caption}</figcaption>
    {on && plain && <p className="rounded-lg border border-border bg-panel-2 px-3 py-1.5 text-[12.5px] text-text-2"><strong className="text-text">In plain words: </strong>{plain}</p>}
  </figure>;
}

/** "Go here next, because …" link. */
export function NextStep({ to, label, why }: { to: string; label: string; why: string }) {
  return <a href={'#' + to} className="group flex items-center gap-3 rounded-lg border border-primary-line bg-primary-soft px-3 py-2 text-[13px] no-underline hover:bg-[var(--primary-soft)]">
    <ArrowRight size={15} className="shrink-0 text-primary transition-transform group-hover:translate-x-0.5" aria-hidden />
    <span><strong className="text-text">Next: {label}</strong><span className="block text-text-2">{why}</span></span>
  </a>;
}

/** How to reproduce a result: command, seeds, data fingerprint and code version. */
export function Repro({ command, seeds, data, commit, generated }: { command: string; seeds?: string; data?: string; commit?: string; generated?: string }) {
  return <details className="rounded-lg border border-border bg-panel px-3 py-2 text-[12.5px]">
    <summary className="flex cursor-pointer items-center gap-2 font-semibold text-text"><FlaskConical size={14} className="text-primary" aria-hidden />Reproduce this result</summary>
    <dl className="mt-2 grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-text-2">
      <dt className="text-muted">Command</dt><dd><code className="break-all">{command}</code></dd>
      {seeds && <><dt className="text-muted">Seeds</dt><dd>{seeds}</dd></>}
      {data && <><dt className="text-muted">Data</dt><dd className="break-all">{data}</dd></>}
      {commit && <><dt className="text-muted">Code</dt><dd className="flex items-center gap-1"><GitBranch size={12} aria-hidden />{commit}</dd></>}
      {generated && <><dt className="text-muted">Produced</dt><dd>{generated}</dd></>}
    </dl>
  </details>;
}

/** A dictionary of the glossary words used on a page. */
export function Glossary({ words, title = 'Words used on this page' }: { words: string[]; title?: string }) {
  const known = words.filter(w => GLOSSARY[w]);
  if (!known.length) return null;
  return <details className="rounded-lg border border-border bg-panel px-3 py-2 text-[12.5px]">
    <summary className="cursor-pointer font-semibold text-text">{title}</summary>
    <dl className="mt-2 space-y-1.5">{known.map(w => <div key={w}><dt className="inline font-semibold text-text"><Term word={w} />: </dt><dd className="inline text-text-2">{GLOSSARY[w]}</dd></div>)}</dl>
  </details>;
}

/** Cited source, rendered the same way everywhere. */
export function Cite({ children }: { children: ReactNode }) {
  return <cite className="not-italic text-xs text-muted">[{children}]</cite>;
}
