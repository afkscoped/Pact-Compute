// Explainer components shared by every page: the plain-English switch, the page guide, the
// "In plain words" box under each panel title, glossary terms and data-origin badges.
import { createContext, useContext, useState, type ReactNode } from 'react';
import * as TooltipPrimitive from '@radix-ui/react-tooltip';
import { BookOpen, CircleHelp, Lightbulb } from 'lucide-react';
import { GLOSSARY, PAGE_HELP, PANEL_HELP, type Origin, type PageHelp, type PanelHelp, type Role } from './content';

type HelpState = { plain: boolean; setPlain: (value: boolean) => void; role: string };
const HelpContext = createContext<HelpState>({ plain: true, setPlain: () => undefined, role: 'admin' });

function storedPlain() {
  try { return localStorage.getItem('pact-plain') !== 'off'; } catch { return true; }
}

export function HelpProvider({ role, children }: { role: string; children: ReactNode }) {
  const [plain, setPlainState] = useState(storedPlain());
  function setPlain(value: boolean) {
    try { localStorage.setItem('pact-plain', value ? 'on' : 'off'); } catch { /* storage unavailable */ }
    setPlainState(value);
  }
  return <HelpContext.Provider value={{ plain, setPlain, role }}>{children}</HelpContext.Provider>;
}

export const useHelp = () => useContext(HelpContext);

/** Header switch: shows or hides the plain-English guides on every page. */
export function PlainToggle() {
  const { plain, setPlain } = useHelp();
  return <button type="button" aria-pressed={plain} onClick={() => setPlain(!plain)}
    title={plain ? 'Hide the plain-English guides' : 'Show plain-English guides on every page'}
    className={'inline-flex h-8 items-center gap-1.5 whitespace-nowrap rounded-lg border px-2.5 text-xs font-semibold transition-colors '
      + (plain ? 'border-primary-line bg-primary-soft text-text' : 'border-border text-muted hover:text-text')}>
    <Lightbulb size={14} className={plain ? 'text-primary' : ''} /><span className="hidden sm:inline">Plain English</span><span>{plain ? 'on' : 'off'}</span>
  </button>;
}

const ORIGIN: Record<Origin, { label: string; tip: string; tone: string }> = {
  real: { label: 'Real data', tip: 'Measured from a real, published dataset with a verified fingerprint.', tone: 'text-success border-[var(--success-line)] bg-success-soft' },
  live: { label: 'Live measurement', tip: 'Measured on this installation as it ran (your GPU, your jobs, or real LLM replies).', tone: 'text-success border-[var(--success-line)] bg-success-soft' },
  modelled: { label: 'Modelled', tip: 'Produced by a seeded simulation with stated assumptions. Same seed, same result.', tone: 'text-warning border-[var(--warning-line)] bg-warning-soft' },
  generated: { label: 'Generated test set', tip: 'Test text written from templates (and rewritten by an LLM) so the right answer is known.', tone: 'text-accent border-border bg-accent-soft' },
};

export function OriginBadge({ origin }: { origin: Origin }) {
  const o = ORIGIN[origin];
  return <Tip text={o.tip}><span className={'inline-flex items-center rounded-full border px-2 py-0.5 text-[11px] font-semibold ' + o.tone}>{o.label}</span></Tip>;
}

/** Hover or keyboard-focus tooltip with a longer, wrapped text. */
export function Tip({ text, children }: { text: string; children: ReactNode }) {
  return <TooltipPrimitive.Root delayDuration={150}>
    <TooltipPrimitive.Trigger asChild>{children}</TooltipPrimitive.Trigger>
    <TooltipPrimitive.Portal><TooltipPrimitive.Content side="top" sideOffset={6} collisionPadding={10}
      className="z-50 max-w-[320px] animate-pop-in rounded-lg border border-border bg-raised px-3 py-2 text-[12.5px] font-normal leading-snug text-text shadow-card">{text}</TooltipPrimitive.Content></TooltipPrimitive.Portal>
  </TooltipPrimitive.Root>;
}

/** A word from the glossary, underlined, with its definition on hover or focus. */
export function Term({ word, children }: { word: string; children?: ReactNode }) {
  const definition = GLOSSARY[word];
  if (!definition) return <>{children ?? word}</>;
  return <Tip text={word + ': ' + definition}>
    <span tabIndex={0} className="cursor-help underline decoration-dotted decoration-muted underline-offset-[3px] outline-none focus-visible:decoration-primary">{children ?? word}</span>
  </Tip>;
}

/** A small "?" icon with an explanation, for table columns, form fields and numbers. A span (not a button) so it can sit
 *  inside a <label> without becoming the label's control. */
export function Info({ text, label = 'What does this mean?' }: { text: string; label?: string }) {
  return <Tip text={text}><span role="img" tabIndex={0} aria-label={label + ' ' + text}
    className="ml-1 inline-flex cursor-help align-[-2px] text-muted outline-none hover:text-primary focus-visible:text-primary"><CircleHelp size={13} /></span></Tip>;
}

/** Table header cell with an explanation. */
export function Th({ children, tip }: { children: ReactNode; tip: string }) {
  return <th>{children}<Info text={tip} /></th>;
}

function stepsFor(help: PageHelp, role: string) {
  return help.steps[role as Role] ?? help.steps.default ?? Object.values(help.steps)[0] ?? [];
}

/** "How to use this page": purpose, numbered steps for the signed-in role, how to read it and where the data comes from. */
export function PageGuide({ help, name }: { help?: PageHelp; name?: string }) {
  const { plain, role } = useHelp();
  const entry = help ?? (name ? PAGE_HELP[name] : undefined);
  if (!entry) return null;
  const steps = stepsFor(entry, role);
  return <details key={String(plain)} open={plain} className="page-guide group mb-4 rounded-[var(--radius)] border border-primary-line bg-[linear-gradient(135deg,var(--primary-soft),transparent_70%)] px-4 py-3">
    <summary className="flex cursor-pointer list-none items-center gap-2 text-[13px] font-semibold text-text [&::-webkit-details-marker]:hidden">
      <BookOpen size={15} className="text-primary" />How to use this page
      <span className="ml-auto text-xs font-normal text-muted group-open:hidden">Show</span><span className="ml-auto hidden text-xs font-normal text-muted group-open:inline">Hide</span>
    </summary>
    <div className="mt-2 grid gap-3 text-[13px] leading-relaxed text-text-2 md:grid-cols-[1.1fr_1fr]">
      <div>
        <p className="text-text">{entry.what}</p>
        {steps.length > 0 && <ol className="mt-2 list-decimal space-y-1 pl-5">{steps.map(step => <li key={step}>{step}</li>)}</ol>}
      </div>
      <div className="space-y-2">
        {entry.read && <p><strong className="text-text">How to read it: </strong>{entry.read}</p>}
        {entry.data && <p><strong className="text-text">Where the numbers come from: </strong>{entry.data}</p>}
        {entry !== PAGE_HELP.Learn && <p><a href="#/learn" className="font-semibold text-primary">Open Learn</a> for the full step-by-step guide for your role and a dictionary of terms.</p>}
      </div>
    </div>
  </details>;
}

/** "In plain words" box under a panel title. Hidden when plain English is off. */
export function PanelPlain({ help }: { help?: PanelHelp }) {
  const { plain } = useHelp();
  if (!help || !plain) return null;
  const more = help.read || help.data || (help.terms && help.terms.length);
  return <div className="panel-plain mb-3 rounded-lg border border-border bg-panel-2 px-3 py-2 text-[12.5px] leading-relaxed text-text-2">
    <div className="flex flex-wrap items-start gap-x-2 gap-y-1">
      <Lightbulb size={14} className="mt-[3px] shrink-0 text-primary" />
      <p className="min-w-0 flex-1"><strong className="text-text">In plain words: </strong>{help.plain}</p>
      {help.origin && <OriginBadge origin={help.origin} />}
    </div>
    {more ? <details className="mt-1 pl-[22px]">
      <summary className="cursor-pointer text-xs font-semibold text-primary">How to read this</summary>
      <div className="mt-1 space-y-1">
        {help.read && <p>{help.read}</p>}
        {help.data && <p><strong className="text-text">Data: </strong>{help.data}</p>}
        {help.terms && help.terms.length > 0 && <p className="flex flex-wrap gap-1.5 pt-0.5"><span className="text-muted">Words used here:</span>
          {help.terms.map(word => <span key={word} className="rounded-md border border-border bg-panel px-1.5 py-px"><Term word={word} /></span>)}</p>}
      </div>
    </details> : null}
  </div>;
}

export function panelHelp(key: string) { return PANEL_HELP[key]; }
export function pageHelp(key: string) { return PAGE_HELP[key]; }
