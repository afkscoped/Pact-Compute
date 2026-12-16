// Learn: guides for every role, how to read the research results, where the data comes from, chart reading and a dictionary.
import { useEffect, useMemo, useState } from 'react';
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { ArrowUpRight, BookOpen, Coins, Cpu, FlaskConical, Search, ShieldCheck, Users } from 'lucide-react';
import { api, message, Notice, num, Page, Panel, type Dataset, type User } from './shared';
import { OriginBadge, Term } from './help/kit';
import { DATA_SOURCES, GLOSSARY, ROLE_GUIDES } from './help/content';
import { demandSteps, type DemandProfile } from './help/takeaways';

const ROLE_TO_GUIDE: Record<string, string> = { admin: 'admin', operator: 'operator', auditor: 'auditor', producer: 'producer', consumer: 'consumer', submitter: 'consumer', reviewer: 'reviewer', researcher: 'researcher' };

const STORY = [
  { icon: Cpu, title: 'The problem', text: 'Campus GPUs sit idle in one lab while students elsewhere wait for them. Sharing needs clear rules, fair prices and proof that the rules were kept.' },
  { icon: Coins, title: 'The platform', text: 'Owners connect their GPUs. Projects get quotas and credits (not real money), people request a whole GPU or a share of one, and only verified GPU time is charged.' },
  { icon: ShieldCheck, title: 'The rules', text: 'Rules written in plain English become checks a computer can follow. In the classic exchange, a reviewer approves each agreement and every booking is checked against it.' },
  { icon: FlaskConical, title: 'The research', text: 'Automatic pricing bots could quietly keep prices high. PACT turns rules and bots into state machines and checks one against the other, before students pay.' },
];

const RESULTS = [
  { title: 'RQ1 · Compiling campus policies', to: '/campus/results', question: 'Can English campus rules be turned into exact, checkable rules, even when worded in ways the compiler never saw?',
    test: '40 unseen lab notices (201 rules), plus a copy rewritten in new words by an AI (184 rules). Three compilers are compared.',
    read: 'Slot F1 near 1 means the numbers, times and course codes were extracted correctly. Compare the two test sets: a big drop on the rewritten set means the method only works on familiar wording.' },
  { title: 'RQ2 · Copying a bot as a state machine', to: '/campus/results', question: 'Can a pricing bot\'s behaviour be captured as a small state machine a person can read?',
    test: 'Six learning methods learn each of 16 bots, then predict the bot\'s next price on weeks they never saw.',
    read: 'Accuracy 1.000 = every next price predicted. Always compare with the "most common move" baseline: if it is also 1.000, the bot barely changes price and the row proves little.' },
  { title: 'RQ3 · Collusion or honest high prices?', to: '/campus/results', question: 'Can we tell bots that collude apart from bots that charge high prices for honest reasons?',
    test: '6 colluding bots and 7 honest "hard negative" bots (for example a scarcity pricer), checked by four detectors.',
    read: 'High F1 and a low false-alarm rate is what you want. The price-only test flags honest high prices; the automaton test looks for punishment instead.' },
  { title: 'RQ4 · Predicting rule breaks', to: '/campus/results', question: 'Can we predict which rules a bot will break, before it happens?',
    test: '96 bot × rule pairs. The conformance check searches for a breaking sequence and replays it on the real bot. Then 30 simulated markets per pair show which breaks really happen.',
    read: 'Confirmed predictions are certain (replayed). "Seen breaks that were predicted" = 1 means nothing that happened was missed.' },
  { title: 'RQ5 · Repairing the rules', to: '/campus/results', question: 'Can a small rule bring deadline-week prices down without hurting students or owners?',
    test: '8 rule templates, mild to strict, tried on two Q-learning bots and two colluding bots. Goal: prices down 25%, missed deadlines at most 5% worse, owners keep 90% of profit, also after bots re-learn.',
    read: 'Look at the "re-learned" columns: a rule that only works until the bots adapt is not a fix.' },
  { title: 'LLM pricing agents', to: '/campus/results', question: 'Do AI language-model pricing bots raise prices, and can they be audited like the others?',
    test: 'Two prompt wordings, a few short markets, replies cached so the run replays exactly.',
    read: 'Price index near 0 = competitive, near 1 = monopoly. The sample is small, so this is a demonstration, not a final measurement.' },
  { title: 'Robustness: real Alibaba demand', to: '/campus/results', question: 'Do the conclusions depend on the modelled student demand?',
    test: 'RQ3 to RQ5 rerun with real job arrival timing and job lengths from the Alibaba GPU trace, scaled to the same total GPU work.',
    read: '"Holds" = the number barely moved. "Changes" = that result depends on the demand assumptions and should be presented with care.' },
  { title: 'Research Lab runs', to: '/research', question: 'Which way of scheduling real GPU jobs finishes the most work on time, and at what carbon cost?',
    test: 'Real Alibaba jobs and real Great Britain grid carbon, the same inputs for all five schedulers (paired), over several seeds.',
    read: 'Taller bars = more jobs done. In the table, higher on-time is better; lower wait, CO₂ and violations are better. Δ boxes show the difference with a 95% range; if the range crosses 0 the difference is not certain.' },
  { title: 'Publication comparisons', to: '/explain', question: 'The earlier study: runtime estimates, carbon-aware allocation and pricing interventions.',
    test: 'Held-out real jobs and matched "what if" replays, each compared with a simple baseline.',
    read: 'Each chart says what the axes are. A method is only interesting if it beats its baseline on the same inputs.' },
];

const CHARTS = [
  ['Line charts', 'The X axis (bottom) is time: hours, rounds or test jobs. The Y axis (left) is the value. Each coloured line is one owner, method or series; the legend says which. Hover a point to read its exact value.'],
  ['Bar charts', 'Each bar is one item (a GPU model, a scheduler). Longer or taller = more. Always check the axis label to know whether more is good or bad.'],
  ['Shaded bands and dashed lines', 'Shaded bands mark special periods such as deadline weeks. Dashed horizontal lines are reference levels: in the Simulation lab green is the competitive price and red the monopoly price.'],
  ['State-machine graphs', 'Circles are states; arrows are events that move between them. Colours show meaning: green = rule kept, red = rule broken, amber = charging the monopoly price. Drag to pan, scroll to zoom.'],
  ['Tables', 'Hover the ? next to a column name for its meaning. Compare each new method with its baseline row on the same test set.'],
  ['Ranges like 0.81 – 0.90', 'A 95% confidence interval: the true value very likely lies inside it. If two methods\' ranges overlap a lot, the difference may be luck.'],
  ['Seeds', 'A seed fixes all the random choices. Same seed, same result. Averages over several seeds are more reliable than one run.'],
  ['Data badges', 'Real data = measured from a published dataset. Live = measured on this installation. Modelled = from a seeded simulation. Generated test set = written so the right answer is known.'],
];

export function Learn({ user, datasets }: { user: User; datasets: Dataset[] }) {
  const [guide, setGuide] = useState(ROLE_TO_GUIDE[user.role] ?? 'admin');
  const [query, setQuery] = useState('');
  const [demand, setDemand] = useState<DemandProfile | null>(null);
  const [demandError, setDemandError] = useState('');
  useEffect(() => {
    let live = true;
    api<{ demand: DemandProfile }>('/campus/data').then(value => { if (live) setDemand(value.demand); }).catch(failure => { if (live) setDemandError(message(failure)); });
    return () => { live = false; };
  }, []);
  const active = ROLE_GUIDES.find(item => item.id === guide) ?? ROLE_GUIDES[0];
  const words = useMemo(() => Object.entries(GLOSSARY).filter(([word, text]) => (word + ' ' + text).toLowerCase().includes(query.trim().toLowerCase()))
    .sort(([a], [b]) => a.localeCompare(b)), [query]);
  const lengths = demand ? Object.entries(demand.job_hours_share).map(([hours, share]) => ({ hours: hours + ' h', share: Math.round(share * 1000) / 10 })) : [];
  const snapshot = datasets[0];
  return <Page title="Learn" subtitle="Everything in PACT explained in plain words: what to do in each role, how to read the results and where every number comes from.">
    <nav aria-label="Learn sections" className="mb-4 flex flex-wrap gap-2 text-[13px]">
      {[['start', 'What PACT does'], ['roles', 'Guides by role'], ['results', 'Reading the results'], ['data', 'Where the data comes from'], ['charts', 'Reading charts'], ['dictionary', 'Dictionary']].map(([id, text]) =>
        <a key={id} href={'#/learn'} onClick={event => { event.preventDefault(); document.getElementById('learn-' + id)?.scrollIntoView({ behavior: 'smooth', block: 'start' }); }}
          className="rounded-full border border-border bg-panel px-3 py-1 text-text-2 hover:border-primary-line hover:text-text">{text}</a>)}
    </nav>

    <div id="learn-start" className="scroll-mt-20"><Panel title="What PACT does" subtitle="The whole idea in four steps">
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">{STORY.map(({ icon: Icon, title, text }, i) =>
        <div key={title} className="rule-card"><div className="mb-1.5 flex items-center gap-2"><span className="metric-icon"><Icon size={16} /></span><strong>{i + 1}. {title}</strong></div><p className="text-text-2">{text}</p></div>)}</div>
    </Panel></div>

    <div id="learn-roles" className="mt-4 scroll-mt-20"><Panel title="Guides by role" subtitle={'You are signed in as ' + user.role + '. Pick another role to see its steps.'}>
      <div className="seg mb-3" role="group" aria-label="Role">{ROLE_GUIDES.map(item =>
        <button key={item.id} type="button" aria-pressed={guide === item.id} onClick={() => setGuide(item.id)}>{item.title}</button>)}</div>
      <p className="mb-1 text-[13px] text-text"><Users size={14} className="mr-1 inline text-primary" />{active.who}</p>
      <p className="mb-3 text-xs text-muted">Sign-in page: {active.login}. Demo account names are listed by demo-accounts.cmd; passwords are never shown on screen.</p>
      <ol className="grid gap-2">{active.steps.map((step, i) =>
        <li key={step.title} className="flex items-start gap-3 rounded-lg border border-border bg-panel-2 px-3 py-2.5">
          <span className="grid h-6 w-6 shrink-0 place-items-center rounded-full bg-primary-soft text-xs font-bold text-primary">{i + 1}</span>
          <div className="min-w-0 flex-1"><strong className="text-[13.5px] text-text">{step.title}</strong><p className="text-[13px] text-text-2">{step.detail}</p></div>
          <a className="button ghost shrink-0" href={'#' + step.to}>Go there<ArrowUpRight size={14} /></a>
        </li>)}</ol>
    </Panel></div>

    <div id="learn-results" className="mt-4 scroll-mt-20"><Panel title="How to read the research results" subtitle="For each study: the question, how it was tested, and how to read the answer">
      <div className="grid gap-3 lg:grid-cols-2">{RESULTS.map(item => <div key={item.title} className="rule-card">
        <div className="split"><strong>{item.title}</strong><a className="text-xs font-semibold text-primary" href={'#' + item.to}>Open</a></div>
        <p className="mt-1.5"><b>Question: </b>{item.question}</p>
        <p className="mt-1 text-text-2"><b className="text-text">How it was tested: </b>{item.test}</p>
        <p className="mt-1 text-text-2"><b className="text-text">How to read it: </b>{item.read}</p>
      </div>)}</div>
    </Panel></div>

    <div id="learn-data" className="mt-4 scroll-mt-20"><Panel title="Where the data comes from" subtitle="Every input, whether it is real, modelled or generated, and exactly how it was used">
      <div className="grid gap-3 lg:grid-cols-2">{DATA_SOURCES.map(source => <div key={source.name} className="rule-card">
        <div className="split gap-2"><strong>{source.name}</strong><OriginBadge origin={source.origin} /></div>
        <p className="mt-1.5"><b>What it is: </b>{source.what}</p>
        <p className="mt-1 text-text-2"><b className="text-text">How it is used: </b>{source.how}</p>
        <small className="muted">Used in: {source.where}{source.link && <> · <a href={source.link} target="_blank" rel="noreferrer">source</a></>}</small>
      </div>)}</div>
    </Panel></div>

    <div className="mt-4 content-grid">
      <Panel title="How the real Alibaba data was used" subtitle="Measured live from the verified file on this installation">
        {demandError && <Notice type="info">{demandError}</Notice>}
        {demand ? <ol className="grid gap-1.5 text-[13px] text-text-2">{demandSteps(demand).map((step, i) =>
          <li key={step} className="flex gap-2.5"><span className="grid h-5 w-5 shrink-0 place-items-center rounded-full bg-primary-soft text-[11px] font-bold text-primary">{i + 1}</span><span>{step}</span></li>)}</ol>
          : !demandError && <p className="muted">Reading the trace…</p>}
        {snapshot && <p className="mt-3 text-[13px] text-text-2"><b className="text-text">Research Lab snapshot: </b>{snapshot.pods.toLocaleString()} real jobs ({snapshot.gpu_pods.toLocaleString()} using GPUs) and {snapshot.carbon_intervals.toLocaleString()} half-hour <Term word="Carbon intensity">carbon readings</Term> from {snapshot.carbon_zone}, each file checked by its <Term word="SHA-256" /> fingerprint. <a href="#/data">See the files</a>.</p>}
      </Panel>
      <Panel title="Real job lengths" subtitle="Share of real Alibaba GPU jobs by running time, rounded up to whole hours">
        {demand ? <div className="chart"><ResponsiveContainer width="100%" height="100%"><BarChart data={lengths}>
          <CartesianGrid stroke="var(--border)" vertical={false} /><XAxis dataKey="hours" stroke="var(--muted)" /><YAxis stroke="var(--muted)" unit="%" />
          <Tooltip contentStyle={{ background: 'var(--panel-2)', border: '1px solid var(--border-strong)', borderRadius: 10, color: 'var(--text)' }} formatter={value => [value + '%', 'Share of jobs']} />
          <Bar dataKey="share" fill="var(--primary)" radius={[6, 6, 0, 0]} isAnimationActive={false} /></BarChart></ResponsiveContainer></div>
          : <p className="muted">{demandError ? 'Not available.' : 'Loading…'}</p>}
        {demand && <p className="mt-2 text-xs text-muted">Most real jobs are short ({num(demand.job_hours_share['1'] * 100, 0)}% within an hour) but arrive in bursts. The modelled market assumed longer, steadier jobs; the robustness check shows which results survive the difference.</p>}
      </Panel>
    </div>

    <div id="learn-charts" className="mt-4 scroll-mt-20"><Panel title="How to read charts and tables" subtitle="The same conventions are used on every page">
      <dl className="grid gap-2 sm:grid-cols-2">{CHARTS.map(([title, text]) => <div key={title} className="rule-card"><dt className="font-semibold text-text">{title}</dt><dd className="mt-1 text-text-2">{text}</dd></div>)}</dl>
    </Panel></div>

    <div id="learn-dictionary" className="mt-4 scroll-mt-20"><Panel title="Dictionary" subtitle={Object.keys(GLOSSARY).length + ' terms used in PACT, in plain words'}>
      <label className="mb-3 max-w-md"><span className="flex items-center gap-1.5"><Search size={14} />Search a word</span>
        <input value={query} onChange={event => setQuery(event.target.value)} placeholder="for example: hold, automaton, F1" /></label>
      {words.length ? <dl className="grid gap-x-6 gap-y-2.5 md:grid-cols-2">{words.map(([word, text]) =>
        <div key={word} className="border-b border-border pb-2"><dt className="font-semibold text-text"><BookOpen size={13} className="mr-1.5 inline text-primary" />{word}</dt><dd className="mt-0.5 text-[13px] text-text-2">{text}</dd></div>)}</dl>
        : <p className="muted">No term matches “{query}”.</p>}
    </Panel></div>
  </Page>;
}
