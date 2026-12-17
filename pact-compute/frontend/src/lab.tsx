// Lab: the research side of PACT in one place (automata, integrity, the digital twin, energy and carbon) and the
// classic exchange that the platform grew from.
import { ArrowUpRight, Boxes, FileSignature, BarChart3, FlaskConical, GraduationCap, Leaf, Network, Play, ScanSearch, ShieldAlert, Siren, Store, Wand2, type LucideIcon } from 'lucide-react';
import { Page, Panel } from './shared';
import { Card } from './ui';
import { SectionTitle } from './ui/kit';
import { GridCarbon, type CarbonFeed } from './platform';
import { READ_ALL, useV2 } from './v2';

type Area = { to: string; title: string; text: string; icon: LucideIcon; roles?: string[]; hide?: string[] };
const RESEARCH: Area[] = [
  { to: '/campus', title: 'Automata research', icon: GraduationCap, text: 'Written lab rules become temporal-logic monitors; pricing bots are learned as automata and checked against them.' },
  { to: '/campus/policies', title: 'Policy studio', icon: Wand2, text: 'Compile a plain-English rule into an automaton and see each state and the words it came from.' },
  { to: '/campus/audit', title: 'Audit lab', icon: ScanSearch, text: 'Learn a behaviour automaton from a bot\'s actions and find reward-and-punishment patterns.' },
  { to: '/campus/simulate', title: 'Simulation lab', icon: Play, text: 'Competitive, reward-punishment and Q-learning bots on modelled or real demand.' },
  { to: '/lab/collusion', title: 'Live collusion watch', icon: Siren, text: 'Prices stream hour by hour; learned automata and live probes catch producers who punish each other\'s price cuts, side by side with price-only tests.' },
  { to: '/campus/results', title: 'Study results', icon: BarChart3, text: 'The reproduced RQ1 and agent-study numbers, with their seeds.' },
  { to: '/platform/agreements', title: 'Contract agreements', icon: FileSignature, text: 'The Phase-1 governance loop on the platform: plain-English agreements compiled clause by clause, a protocol automaton, a clause-level audit and producers\' pricing automata.' },
  { to: '/platform/integrity', title: 'Integrity', icon: ShieldAlert, roles: ['admin', 'auditor'], text: 'Hoarding, self-dealing, credit rings, challenge gaming and duplicate GPUs, with the evidence behind each finding.' },
  { to: '/platform/twin', title: 'Digital twin', icon: Network, roles: READ_ALL, text: 'Replay the Alibaba GPU trace or our own fleet and compare scheduling policies before changing them.' },
  { to: '/platform/twin3d', title: '3D digital twin', icon: Boxes, roles: [...READ_ALL, 'researcher'], text: 'The fleet as racks of GPUs coloured by state, live or replayed from a twin run: arrivals, queues, borrowing and reclaim, GPU by GPU.' },
  { to: '/lab/carbon', title: 'Energy and carbon', icon: Leaf, text: 'Live GB grid intensity and how carbon-aware scheduling shifts work to cleaner hours.' },
  { to: '/research', title: 'Research Lab', icon: FlaskConical, hide: ['producer', 'consumer'], text: 'Scheduling experiments on the real-trace datasets: FCFS, EDF, CP-SAT and carbon-aware placement.' },
  { to: '/market', title: 'Classic GPU exchange', icon: Store, text: 'The original marketplace: offers, quotes and bookings with policy-checked agreements.' },
];

export function LabHome({ role }: { role: string }) {
  const areas = RESEARCH.filter(a => (!a.roles || a.roles.includes(role)) && !(a.hide ?? []).includes(role));
  return <Page title="Lab" subtitle="What makes PACT more than a scheduler: formal rules as automata, learned behaviour checked against them, verified compute, integrity detection, and energy-aware simulation.">
    <SectionTitle count={areas.length}>Research areas</SectionTitle>
    <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">{areas.map(({ to, title, text, icon: Icon }) =>
      <a key={to} href={'#' + to} className="group block text-text">
        <Card className="h-full p-4 transition-colors group-hover:border-primary-line">
          <div className="flex items-center justify-between"><span className="grid h-9 w-9 place-items-center rounded-lg bg-primary-soft text-primary"><Icon size={17} /></span>
            <ArrowUpRight size={16} className="text-muted transition-transform group-hover:-translate-y-0.5 group-hover:translate-x-0.5 group-hover:text-primary" /></div>
          <strong className="mt-3 block text-[14px]">{title}</strong><p className="mt-1 text-[12.5px] leading-snug text-muted">{text}</p></Card></a>)}</div>
    <Panel title="How the pieces fit" subtitle="One loop: rules are compiled, behaviour is observed and learned, the two are compared, and the rules are repaired.">
      <ol className="grid gap-2 text-[13px] md:grid-cols-4">{[
        ['Specify', 'A written rule becomes an automaton (Policy studio, platform rules).'],
        ['Observe', 'Every 10 s of GPU work is metered, verified and signed; agents\' actions are logged.'],
        ['Learn and compare', 'Behaviour automata are learned (AALpy) and checked against the rules (Audit lab, Integrity).'],
        ['Repair and replay', 'Changed rules and policies are tried in the digital twin before they go live.'],
      ].map(([title, text], i) => <li key={title} className="rounded-xl border border-border bg-panel-2 p-3"><span className="text-[11px] font-semibold text-primary">STEP {i + 1}</span>
        <strong className="mt-1 block">{title}</strong><span className="text-[12.5px] text-muted">{text}</span></li>)}</ol>
    </Panel>
  </Page>;
}

export function CarbonPage() {
  const { data: grid } = useV2<CarbonFeed>('/carbon', 300000);
  return <Page title="Energy and carbon" subtitle="How much CO₂ each kWh of GPU power causes right now, when the cleanest hours are, and how the platform uses that.">
    <GridCarbon feed={grid} />
    <Panel title="Carbon-aware scheduling" subtitle="Batch and training work that can wait is held for cleaner hours, within its deadline; interactive work never waits.">
      <ul className="stack text-[13px]">
        <li>Metered energy: each 10-second line records the GPU's measured joules; usage reports turn them into kWh and kg CO₂.</li>
        <li>Try it safely in the digital twin: tick <strong>Carbon-aware batch and training</strong> and compare against the baseline on the same trace and seed.</li>
        <li>The live series is GB data from NESO. Teams elsewhere set their grid's figure under settings (energy.grid_g_per_kwh).</li>
      </ul>
    </Panel>
  </Page>;
}
