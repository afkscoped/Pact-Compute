// Plain-English explanations for every page, panel, chart and term in the console.
// Pure data (no React) so a node test can check that every page and panel has an entry.

export type Role = 'admin' | 'operator' | 'reviewer' | 'researcher' | 'producer' | 'consumer' | 'submitter';
export type Origin = 'real' | 'modelled' | 'generated' | 'live';

export type PageHelp = {
  /** One or two sentences: what this page is for. */
  what: string;
  /** Steps to follow. A role-specific list wins over `default`. */
  steps: Partial<Record<Role | 'default', string[]>>;
  /** How to read what is on the page. */
  read?: string;
  /** Where the numbers come from. */
  data?: string;
};

export type PanelHelp = {
  /** What this box shows, without jargon. */
  plain: string;
  /** How to interpret it: axes, colours, what a good or bad value looks like. */
  read?: string;
  /** Where the numbers come from. */
  data?: string;
  origin?: Origin;
  /** Glossary words used in this box; shown with hover definitions. */
  terms?: string[];
};

export const GLOSSARY: Record<string, string> = {
  'GPU': 'Graphics processing unit: the chip that runs AI and graphics work much faster than a normal processor. Here it is the shared resource students book.',
  'Runner': 'A small program on the GPU machine. It asks the website for authorised work, runs it on the GPU and sends the result back.',
  'Producer': 'A GPU owner (for example a lab) that offers GPU time to others.',
  'Consumer': 'Someone who books GPU time, usually a student.',
  'Reviewer': 'A person (faculty or TA) who checks and approves the rules a consumer wrote before they can be used.',
  'Workspace': 'An organisation inside the platform, such as a lab or a student group. People only see their own workspace\'s private data.',
  'Agreement': 'A short text that states what a job needs and may cost, such as GPU memory, deadline and maximum charge.',
  'Policy': 'The checked, machine-readable version of an agreement: a list of rules the system enforces.',
  'Rule': 'One condition the system checks automatically, for example "needs at least 4 GiB of GPU memory".',
  'Source span': 'The exact words in the original text that a rule came from, so a person can check it.',
  'Finding': 'Something the system could not settle on its own, such as a vague sentence. A reviewer must resolve it.',
  'Admission': 'The check made before a job is accepted: can an approved rule set and an available GPU satisfy it?',
  'Dispatch': 'The moment a waiting job is handed to a GPU runner to start.',
  'Lease': 'A short, time-limited permission for a runner to work on one job. If the runner goes silent, the lease expires.',
  'Fence': 'A number attached to each lease. Results carrying an old number are refused, so a stale runner cannot overwrite newer work.',
  'Shadow job': 'A dry run: the system records where a job would have gone without using any GPU.',
  'Embedding': 'A list of numbers that summarises an image. The live job turns each image into 960 numbers that other programs can compare.',
  'SHA-256': 'A fingerprint of a file. If even one byte changes, the fingerprint changes, so it proves the file was not altered.',
  'HMAC': 'A signature made with a secret key. It proves an evidence file came from this installation and was not edited.',
  'Offer': 'A producer\'s advertisement: this GPU, during this time window, at this price per hour.',
  'Quote': 'A short-lived price proposal for one booking. It does not reserve anything until you confirm it.',
  'Booking': 'A confirmed reservation of GPU time for one job.',
  'Receipt': 'The shared record of a booking that both producer and consumer can download.',
  'Credits': 'Campus currency with no real money. 100 credit cents = 1 credit.',
  'Hold': 'Credits set aside when you book, equal to the most the booking could cost. They are released when the job ends.',
  'Settlement': 'When a job ends: the hold is released, only the GPU time actually used is charged and the producer is paid.',
  'Treasury': 'A workspace\'s shared wallet that receives what its GPUs earn.',
  'Ledger': 'The list of every credit movement. Rows are added, never edited, like a bank statement.',
  'Weekly grant': 'Credits added to every student wallet at the start of each week.',
  'Idempotent': 'Doing the same step twice has the same effect as doing it once, so retries cannot double-charge.',
  'Incident': 'A problem that needs a person, for example a GPU that stopped answering in the middle of a job.',
  'Protocol': 'The required order of events for a booking: quote, confirm, lease, run, settle. The monitor checks it was followed.',
  'Monitor': 'A small checking machine that reads events as they happen and says whether a rule is still kept or broken.',
  'Automaton': 'A state machine: a set of states joined by arrows. Each event moves it along an arrow. Used both for rules and for learned bot behaviour.',
  'State': 'One situation an automaton can be in, such as "price is high" or "rule broken".',
  'Transition': 'An arrow between two states, followed when a particular event happens.',
  'LTLf': 'Linear temporal logic on finite traces: a precise maths language for rules about sequences of events, such as "always", "eventually" or "never twice within 4 hours".',
  'Pattern': 'A common shape of rule (price cap, cooldown, quota, time window). Each English sentence is matched to one pattern.',
  'Slot': 'A value inside a pattern, such as the 1.6 in "price at most 1.6 credits".',
  'Pricing bot': 'A program that sets a GPU owner\'s price automatically every hour.',
  'Q-learning': 'A trial-and-error learning method: the bot tries prices, remembers which earned more and slowly prefers them.',
  'Q-table': 'The Q-learning bot\'s memory: for each situation, a score for each possible price. The highest score is the price it picks.',
  'Collusion': 'Competitors keeping prices high together instead of competing, here without any explicit agreement.',
  'Reward-punishment': 'The collusion strategy: keep prices high, and if a rival cuts its price, cut yours hard for a while to punish it, then go back to high prices.',
  'Hard negative': 'A test case that looks guilty but is innocent, such as a bot with legitimately high prices because GPUs are scarce. It catches detectors that only look at price.',
  'Counterfactual probe': 'A "what if" test: replay the same situation with one change (the rival cuts its price) and compare what the bot does.',
  'Motif score': 'From 0 to 1: how strongly a learned automaton shows the punish-then-return collusion pattern. 0.5 or more is flagged.',
  'Mealy machine': 'An automaton that outputs something on every step. Here: input = what the rival did, output = the bot\'s price.',
  'L*': 'Angluin\'s active learning algorithm. It asks the bot questions through the simulator and builds the smallest state machine that answers the same way.',
  'RPNI': 'A passive learning algorithm: builds a state machine from logs only, without asking the bot anything.',
  'IOAlergia': 'A passive learning algorithm that builds a probabilistic state machine from logs.',
  'Conformance check': 'Running the learned bot machine and the rule machine together to find a sequence of events that would make the bot break the rule.',
  'Counterexample': 'The shortest event sequence found by the conformance check that leads to a rule break.',
  'Enforcement': 'Blocking a price change that would break a rule before it happens, instead of only reporting it afterwards.',
  'Price index': '0 means prices at the competitive level, 1 means prices at the level a monopoly would pick. In between is partly raised.',
  'Nash price': 'The competitive benchmark: the price where neither owner can earn more by changing only its own price.',
  'Monopoly price': 'The price that maximises the two owners\' combined profit, as if they were one company.',
  'Deadline week': 'A simulated week with assignment deadlines. Demand and students\' willingness to pay are higher.',
  'Seed': 'A number that fixes all the random choices in a simulation, so the same seed always gives exactly the same result.',
  'Held-out': 'Data kept aside and never used while building a method, then used only to test it. It shows how the method does on new cases.',
  'Precision': 'Of the cases the method flagged, the share that were truly positive. High precision = few false alarms.',
  'Recall': 'Of the truly positive cases, the share the method caught. High recall = few misses.',
  'F1': 'One score that balances precision and recall, from 0 (useless) to 1 (perfect).',
  'False-alarm rate': 'Of the innocent cases, the share wrongly flagged. Lower is better.',
  '95% CI': 'Confidence interval: the range the true value very likely lies in, given the test size. Narrow is more certain.',
  'Accuracy': 'The share of predictions that were right.',
  'Baseline': 'A simple method used for comparison. A new method is only interesting if it beats the baseline.',
  'Bootstrap': 'A way to estimate uncertainty by re-sampling the test results many times.',
  'Monte Carlo': 'Estimating something by running a random model thousands of times and looking at the spread of results.',
  'Provenance': 'Where a number came from: observed (published), derived (calculated from published data) or estimated (modelled).',
  'Roofline': 'A quick speed estimate from a GPU\'s compute power and memory speed, whichever limits the job first.',
  'Carbon intensity': 'Grams of CO₂ released per kWh of electricity. It changes during the day with the energy mix.',
  'CP-SAT': 'Google OR-Tools\' constraint solver. It searches for the best schedule that obeys every rule.',
  'FCFS': 'First come, first served: jobs start in arrival order.',
  'EDF': 'Earliest deadline first: the job with the closest deadline starts first.',
  'p95': 'The 95th percentile: 95% of values are below it. Shows the bad-but-not-worst case.',
  'Pinball loss': 'An error score for upper-bound estimates. It punishes estimates that are too low, and also ones that are needlessly high.',
  'Paired comparison': 'Comparing two methods on exactly the same inputs (same seed), so any difference comes from the method, not luck.',
  'Alibaba GPU trace': 'A public record of 8,152 real jobs (7,064 using GPUs) from an Alibaba production GPU cluster, published for research.',
  'NESO': 'Great Britain\'s National Energy System Operator. Publishes the real grid carbon intensity every half hour.',
  'Load-matched': 'Scaled so the total GPU work demanded is the same as in the comparison setting. The comparison then tests the shape of demand, not its size.',
  'Burstiness': 'How uneven arrivals are. 1 means steady random arrivals; higher means quiet stretches broken by rushes.',
  'LLM': 'Large language model: an AI that reads and writes text, used here to compile rules and to act as a pricing bot.',
  'Paraphrase': 'The same meaning in different words. Used to test whether the rule compiler works on wording it was not written for.',
  'Verifier': 'A check that every value an LLM extracted really appears in the original text. Unsupported values go to a reviewer.',
};

/** Help for each page, keyed by the page title (or the `help` key the page passes). */
export const PAGE_HELP: Record<string, PageHelp> = {
  'Operations overview': {
    what: 'The control room. It shows whether the GPU is connected, the latest jobs, agreements waiting for approval and recent experiments.',
    steps: { default: ['Check the top bar: a green "GPU connected" means the real GPU runner is reporting in.', 'Look at Policy approval: approve agreements that are waiting, or open them to read their findings.', 'Use Submit job to send a test job, or open Job queue to follow existing ones.', 'Open Research Lab for experiments, or Learn for step-by-step guides.'] },
    read: 'Each box summarises one area and has a button that opens the full page.',
  },
  'Home': {
    what: 'Your starting point as a student. It shows the one next thing to do and your recent bookings.',
    steps: { default: ['Follow the highlighted next step: it always tells you exactly what to do now.', 'Make sure you have an approved agreement (Agreements). A reviewer must approve it.', 'Go to GPU exchange, request a quote on an offer and confirm it.', 'Follow your booking in Bookings, and check your balance in Credits.'] },
  },
  'GPU exchange': {
    what: 'The marketplace. GPU owners publish time on their GPUs; students request a price quote and book it.',
    steps: {
      producer: ['Click Publish capacity.', 'Pick your GPU (runner), give the offer a clear name, choose the time window and a price in credits per GPU-hour.', 'Click Publish offer. Students can now see it.', 'Pause an offer to stop new quotes. Existing bookings keep their terms.'],
      consumer: ['Browse the offers: each card shows the GPU, its memory, the time window and the price per hour.', 'Click Request quote on one, pick your approved agreement and click Get quote.', 'Read the quote: maximum charge and expiry time. Nothing is reserved yet.', 'Click Confirm reservation. Credits for the maximum charge are held, and the job starts in the window.'],
      default: ['Producers publish offers here; consumers request quotes and confirm them.', 'Admins can see every offer.'],
    },
    read: 'Prices are in credits per GPU-hour. The quote\'s maximum charge assumes the job uses its full time; you only pay for the time actually used.',
  },
  'Producer exchange': {
    what: 'Your GPU\'s shop window. Publish when your GPU is free and at what price; students book it from their side.',
    steps: { default: ['Click Publish capacity.', 'Pick your GPU, name the offer, set the window and a price per GPU-hour.', 'Click Publish offer, then watch bookings arrive in Bookings.', 'Your earnings appear in Credits, under Workspace treasury.'] },
  },
  'Bookings': {
    what: 'Every reservation from your side of the market, with live status.',
    steps: { default: ['Find your booking in the list; the status updates live.', 'Open it to see the receipt, the protocol check and the timeline.', 'A booking goes reserved, then running, then succeeded (or failed, cancelled, expired).'] },
    read: 'Producers see a generic job name and no files: the student\'s data stays private. Both sides see the same status and charge.',
  },
  'Booking detail': {
    what: 'One booking in full: what was agreed, what happened and the proof.',
    steps: { default: ['Check the status at the top.', 'Shared usage receipt: the agreed maximum and the actual charge.', 'Executable protocol: each required step and whether it happened in the right order.', 'Click Explain for a step-by-step story of this booking.'] },
  },
  'Job queue': {
    what: 'Every GPU job and where it is in its life: admitted, leased, running, finished.',
    steps: { default: ['Find a job in the list. Live jobs used the GPU; shadow jobs were dry runs.', 'Open a job to see its timeline, output and evidence.', 'Use Submit job to send a new one.'] },
    read: 'The status badge shows the latest step. Green is finished successfully; red needs attention.',
  },
  'Job detail': {
    what: 'One job from start to finish, with its output and the proof that the rules were followed.',
    steps: { default: ['Execution evidence: when each step happened and how long the GPU took.', 'Download the output file (image embeddings) and the signed evidence.', 'Policy audit: each rule of the agreement, checked against what actually happened.', 'Placement candidates: the GPUs that were considered and why one was picked.'] },
    read: 'A rule marked passed was checked from the recorded events, not just assumed.',
  },
  'Submit GPU job': {
    what: 'Send a real job to the GPU under an approved agreement.',
    steps: { default: ['Give the job a name and pick an approved agreement.', 'Keep the four built-in images, or upload up to 16 PNG, JPEG or WebP files.', 'Click Preview placement: the system checks your rules against the available GPUs.', 'If a GPU is eligible, click Submit live job. If none is, the preview tells you which rule blocked it.'] },
    read: 'Preview changes nothing. Shadow recommendation records a decision without using the GPU.',
  },
  'Agreements': {
    what: 'Turn plain-English service terms into rules the system can check, and approve them.',
    steps: {
      consumer: ['Write each condition on its own line (or click Load example).', 'Click Extract rules. Each rule shows the words it came from.', 'If something is vague, a finding appears: rewrite the sentence.', 'Ask your reviewer to approve it. Only approved agreements can be used to book.'],
      reviewer: ['Open the Review queue: drafts wait there, oldest first.', 'Read each rule next to the words it came from.', 'If there are open findings, reject or ask for a revision; otherwise click Approve.'],
      admin: ['Click Load example, then Extract rules: six rules appear, each linked to its sentence.', 'Check the values (for example 4 GiB becomes 4096 MiB) and click Approve policy.', 'Try "Jobs must finish by 17:00." to see a vague rule blocked: it has no date or timezone.'],
      default: ['Write conditions one per line, extract rules, check each against its source words, then approve.'],
    },
    read: 'Approved means the rule is understood. It can still be impossible to meet, for example 32 GiB on a 6 GiB GPU; that is caught at booking.',
  },
  'Agreement detail': {
    what: 'One agreement version: the original text, the rules extracted from it and any open findings.',
    steps: { default: ['Read the original text on the left.', 'Check each rule and the words it was taken from.', 'Resolve findings in a new revision, then approve.', 'Use "What would make this feasible?" to try other deadlines or budgets safely.'] },
  },
  'Compute capacity': {
    what: 'The GPUs (runners) in your workspace and their health.',
    steps: { default: ['Check that your runner says online and ready.', 'Pause a runner to stop new jobs from starting on it; running jobs finish normally.', 'Producers and admins can enroll a new GPU machine; its secret token is shown only once.'] },
    read: 'Last seen shows when the runner last reported in. More than a minute or two usually means it is offline.',
  },
  'Credits': {
    what: 'Your wallet. Credits are not money: students get a weekly grant, bookings hold the maximum charge, and only the GPU time used is paid.',
    steps: {
      consumer: ['Check Available to spend before booking.', 'After you confirm a booking, the maximum charge moves to Held.', 'When the job ends, Held drops and only the actual usage appears as a charge.'],
      producer: ['Workspace treasury shows what your GPUs have earned.', 'Each payout row links to the job that paid it.'],
      admin: ['Use Grant to all students to top up every student wallet, for example before a deadline week.', 'Member wallets shows each person\'s balance.'],
      default: ['Read the ledger: every grant, hold, charge and payout, newest first.'],
    },
    read: 'Available = balance minus held. A booking is refused if available is less than its maximum charge.',
  },
  'Team': {
    what: 'Bring people into your workspace or join another one.',
    steps: { default: ['Create an invitation code for a role, for example a reviewer.', 'Send the code privately. It is shown only once.', 'The other person picks "I have an invitation code" on the sign-in page.', 'To join another workspace while signed in, paste a code under Join a workspace.'] },
  },
  'Incident queue': {
    what: 'Problems that need a person to decide, such as a GPU that went silent mid-job.',
    steps: { default: ['Open an incident to see what happened and the evidence.', 'Pick one of the allowed actions. Each decision and its reason are recorded.', 'Switch the filter to Resolved to see past decisions.'] },
  },
  'Explainable AI': {
    what: 'Step-by-step explanations of how decisions are made, and the measured results of the earlier research study.',
    steps: { default: ['Pick a guide (workspace, contracts, pricing, allocation) and click through its steps.', 'Use Open related screen to jump to the place each step describes.', 'Type a question in Find a relevant step to search the guides.', 'Scroll to Publication comparisons for the research results, and use the buttons to switch topic.'] },
  },
  'Campus overview': {
    what: 'The campus research idea in one page, and a realistic estimate of how many GPUs a college could share.',
    steps: { default: ['Read the six-step loop: rules and pricing bots are both turned into automata and checked against each other.', 'Pick an institution to see its estimated GPU supply.', 'Look at the badges: observed (published), derived (calculated) or estimated (modelled).', 'Use the buttons to try the Policy studio, Audit lab or Simulation lab.'] },
    data: 'Central cluster counts come from institute and national-mission web pages (links shown). Lab, workstation and laptop numbers are a Monte Carlo estimate; laptop GPU models follow the Steam Hardware Survey mix.',
  },
  'Policy studio': {
    what: 'Type a campus rule in English and watch it become a checking machine (automaton).',
    steps: { default: ['Keep the example lab notice, or paste your own.', 'Choose Deterministic (no AI) or LLM-guided + verifier.', 'Click Compile policy.', 'Click a compiled rule to see its formula and its automaton graph.', 'Click Use in simulation to test the owner rules in the Simulation lab.'] },
    read: 'Green states mean the rule is kept; the red state means it was broken. Sentences with no checkable rule are flagged, never guessed.',
  },
  'Audit lab': {
    what: 'Audit a pricing bot: learn its behaviour as a state machine, test it for collusion, and predict which rules it will break.',
    steps: { default: ['Pick a bot, for example Reward-punishment or Competitive.', 'Tick the rules to check.', 'Click Learn and check (a few seconds).', 'Read the three results: the learned machine, the "what if the rival cuts" probe, and the rule check.', 'Compare a colluding bot with an honest high-price bot such as Scarcity pricer.'] },
    read: 'A motif score of 0.5 or more means the punish-then-return collusion pattern was found. A confirmed violation was replayed on the real bot, so it is not a guess.',
  },
  'Simulation lab': {
    what: 'Run a fake but repeatable semester: two GPU owners set prices every hour while students arrive with deadlines and budgets.',
    steps: { default: ['Pick a pricing bot for Owner A and for Owner B.', 'Choose the number of weeks and a seed (same seed = same result).', 'Choose the student demand: Modelled, or Real trace (from the Alibaba GPU cluster).', 'Pick the rules to monitor and optionally tick Enforce.', 'Click Run semester slice and read the price chart and the rule monitors.'] },
    read: 'Shaded bands are deadline weeks. The dashed lines mark the competitive and monopoly price levels; prices sitting on the top line all the time suggest collusion.',
  },
  'Study results': {
    what: 'The answers to the five research questions, plus the LLM bot study and a robustness check on real demand.',
    steps: { default: ['Read the "In plain words" summary under each question first.', 'Hover over column names for their meaning.', 'Compare each new method with its baseline row.', 'Check the robustness panel: do the conclusions still hold with real Alibaba demand?'] },
    data: 'Every number is read from seeded result files under .local/evaluations. LLM replies are cached, so runs replay exactly.',
  },
  'Research Lab': {
    what: 'Replay real GPU cluster demand to compare five ways of scheduling jobs and to audit pricing bots.',
    steps: { default: ['Pick the imported dataset snapshot.', 'Set jobs per seed (45 for a quick run) and the number of seeds.', 'Choose pricing strategies and how much weight to give carbon.', 'Click Run experiment, then open the result when it finishes.'] },
    data: 'Job arrivals and sizes come from the real Alibaba GPU trace, and grid carbon from NESO\'s real Great Britain history. Offers and prices are configured, so they are modelled.',
  },
  'Research run': {
    what: 'The result of one Research Lab experiment.',
    steps: { default: ['Read the four headline numbers.', 'Compare the schedulers in the bar chart and the table.', 'Move the Market round slider to see the grid signal, the offers and the jobs placed at that moment.', 'Open Provider strategy audit to see the learned pricing behaviour.', 'Download the CSV or evidence for your report.'] },
    data: 'Same real inputs for every scheduler (paired), so differences come from the scheduler, not luck.',
  },
  'Data sources': {
    what: 'The real datasets behind the research, with their fingerprints and how they were used.',
    steps: { default: ['Click Import to verify each file\'s SHA-256 fingerprint and build the snapshot.', 'Read Snapshot provenance: how many real jobs and carbon readings were loaded.', 'Open Learn, then "Where the data comes from", for how each dataset is used.'] },
  },
  'Learn': {
    what: 'Guides for every role, how to read the research results, where the data comes from, and a dictionary.',
    steps: { default: ['Start with "What PACT does".', 'Open the guide for your role and follow its steps.', 'Use the dictionary whenever a word is unclear.'] },
  },
};

/** Help for each panel, keyed by the panel title (or the `help` key the panel passes). */
export const PANEL_HELP: Record<string, PanelHelp> = {
  // overview and jobs
  'Recent jobs': { plain: 'The latest GPU jobs and their status.', read: 'Open the queue for the full list.' },
  'Policy approval': { plain: 'Agreements waiting for a reviewer, and how many are approved.', read: 'A job can only use an approved agreement.', terms: ['Agreement', 'Reviewer'] },
  'Latest experiments': { plain: 'The newest Research Lab runs.', read: 'Open one to see its comparison.' },
  'Submissions': { plain: 'All jobs in this workspace, newest first.', read: 'Live jobs used the GPU; shadow jobs were dry runs. The filter switches between them.', terms: ['Shadow job'] },
  'Workload': { plain: 'What the job will do and on which images.', read: 'The built-in images always work. Uploads must be PNG, JPEG or WebP, up to 16 files.', terms: ['Embedding'] },
  'Admission preview': { plain: 'A safe check of whether any GPU can run this job under your rules, before anything is reserved.', read: '"An eligible reservation is available" means you can submit. Otherwise the reason names the rule that blocked it.', terms: ['Admission'] },
  'Execution evidence': { plain: 'What happened to this job, step by step, and how long the GPU took.', read: 'Times are recorded by the runner. The output and signed evidence can be downloaded here.', terms: ['SHA-256', 'HMAC'], origin: 'live' },
  'Workload specification': { plain: 'The exact job settings, frozen when you submitted.', read: 'Stage timings show where the time went: loading, preprocessing, GPU work, upload.' },
  'Policy audit': { plain: 'Each rule of the agreement, checked against what really happened during the run.', read: 'Passed = the recorded events prove the rule was kept. Anything else needs a reviewer.', terms: ['Rule', 'Finding'] },
  'Placement candidates': { plain: 'Every GPU the system considered for this job and why one was picked.', read: 'Reasons list the rules that ruled a GPU out.' },
  'Runner': { plain: 'One GPU machine: its device, memory, price and health.', read: 'Online means it reported in recently; ready means it can take work; paused means no new jobs.', terms: ['Runner'] },
  'Enroll a GPU host': { plain: 'Register a new GPU machine. You get a secret token to put on that machine.', read: 'The token is shown once. Store it safely.' },
  'Compute capacity': { plain: 'The GPU machines enrolled in this workspace.', read: 'Green means online and ready.', terms: ['Runner'] },
  // agreements
  'Review queue': { plain: 'Draft agreements waiting for a decision, oldest first.', read: 'Approve only when there are no open findings. Each rule shows the words it came from.', terms: ['Finding', 'Source span'] },
  'New agreement': { plain: 'Write conditions in English, one per line, and turn them into rules.', read: 'Load example fills in a complete agreement. Extract rules shows each rule with its source words.', terms: ['Agreement', 'Rule'] },
  'Policy versions': { plain: 'Every saved version of every agreement.', read: 'Jobs are pinned to the version they used, so later edits never change old jobs.' },
  'Original agreement': { plain: 'The exact text the rules were extracted from.' },
  'Rule review': { plain: 'The rules extracted from the text, each linked to its words.', read: 'Open findings must be resolved in a new revision before approval.', terms: ['Source span', 'Finding'] },
  'What would make this feasible?': { plain: 'Try other deadlines, budgets or regions to see which would let the job run. Nothing changes until you accept.', read: 'Each option is checked with the same rules engine as a real booking.' },
  // exchange
  'Publish capacity': { plain: 'Advertise your GPU time: which GPU, when, and the price per hour.', read: 'Prices are credits per GPU-hour. You can pause an offer later; existing bookings keep their terms.', terms: ['Offer'] },
  'Capacity offers': { plain: 'All GPU offers open for booking.', read: 'Each card shows the GPU, its memory, the time window and the price per hour.', terms: ['Offer'] },
  'Request quote': { plain: 'Get a price for this offer under one of your approved agreements.', read: 'Maximum charge = price × the longest the job may run. The quote expires quickly and reserves nothing until you confirm.', terms: ['Quote', 'Hold'] },
  'Booking history': { plain: 'Your bookings and their live status.', read: 'Open one to see its receipt and protocol check.', terms: ['Booking'] },
  'Shared usage receipt': { plain: 'What both sides agreed and what was actually charged.', read: 'Usage is the real GPU time × the price, never more than the maximum charge.', terms: ['Receipt', 'Settlement'] },
  'Executable protocol': { plain: 'The steps every booking must go through, and whether each happened in the right order.', read: 'Each step lists the recorded event that proves it. A pass verdict means the whole order was correct.', terms: ['Protocol', 'Monitor'] },
  'Estimate versus actual': { plain: 'How long the quote expected the job to take, and how long it really took.', read: 'The estimate was fixed before the job ran, so this is an honest check of the estimate.' },
  'Scheduling evidence': { plain: 'A replay, using real historical grid carbon, of when this booking could have run.', read: 'Lower carbon usually means waiting longer.', terms: ['Carbon intensity'], origin: 'real' },
  // home, team, incidents, credits
  'Your progress': { plain: 'The steps from agreement to booking, and which ones you have done.', read: 'Do them in order: agreement, approval, quote, booking.' },
  'Recent bookings': { plain: 'Your latest bookings.', terms: ['Booking'] },
  'Invite a colleague': { plain: 'Create a one-time code that lets someone join this workspace in a chosen role.', read: 'Students need a reviewer to approve their agreements.', terms: ['Reviewer'] },
  'Join a workspace': { plain: 'Paste a code someone sent you to join their workspace.' },
  'Invitations': { plain: 'Codes you created and whether they were used.', read: 'Codes are shown only once, when created.' },
  'Incidents list': { plain: 'Problems waiting for a decision (or already resolved).', read: 'Each incident offers only the actions that are safe in its situation.', terms: ['Incident', 'Lease'] },
  'Your ledger': { plain: 'Every credit movement in your wallet, newest first.', read: 'Grant and Earned add credits; Hold sets them aside; Hold released returns them; GPU usage is what you paid.', terms: ['Ledger', 'Hold', 'Settlement', 'Idempotent'] },
  'Workspace treasury': { plain: 'What this workspace\'s GPUs have earned.', terms: ['Treasury'] },
  'Member wallets': { plain: 'Each member\'s available and held credits.', read: 'Admins can top up all students at once with the grant form.', terms: ['Weekly grant'] },
  // research lab
  'Experiment setup': { plain: 'Choose the settings for a scheduling and pricing experiment.', read: 'Jobs per seed sets the size; more seeds give more reliable averages. Carbon weight sets how much the carbon-aware scheduler cares about emissions.', terms: ['Seed', 'CP-SAT'], origin: 'real' },
  'Run history': { plain: 'Past experiments. Open one to see its results.' },
  'Run progress': { plain: 'The experiment is running in the background worker.', read: 'The page updates on its own.' },
  'Scheduler comparison': { plain: 'Five ways of scheduling the same real jobs, compared side by side.', read: 'Taller bars = more jobs completed. In the table, higher On time is better and lower Wait p95, g CO₂ and Violations are better. Δ boxes show the carbon-aware scheduler minus the policy-only one, with a 95% interval.', terms: ['FCFS', 'EDF', 'CP-SAT', 'p95', 'Paired comparison', '95% CI'], data: 'Jobs come from the real Alibaba trace; carbon from real NESO history.', origin: 'real' },
  'Grid signal and schedule': { plain: 'The real grid carbon over time, and what the scheduler believed when it planned.', read: 'X axis = market round. Actual is the published reading; the planning signal is what was known in advance. Move the slider to inspect one moment.', terms: ['Carbon intensity', 'NESO'], origin: 'real' },
  'Market offers': { plain: 'The prices each provider posted, round by round.', read: 'Each line is one provider. Sudden matching drops and recoveries can be a sign of reward-punishment.', terms: ['Offer'], origin: 'modelled' },
  'Provider strategy audit': { plain: 'A state machine learned from each provider\'s price responses.', read: 'Click an arrow to jump to the round where it happened. Precision and recall show how well the auditor separated scripted responses from normal pricing.', terms: ['Automaton', 'Precision', 'Recall'] },
  'Schedule and allocation evidence': { plain: 'Which real jobs were running on which GPU pool at the selected round.', read: 'Source pod is the job\'s ID in the Alibaba trace.', terms: ['Alibaba GPU trace'], origin: 'real' },
  'Local source preflight': { plain: 'No dataset has been imported yet.', read: 'Import checks every file\'s fingerprint first.' },
  'Snapshot provenance': { plain: 'What was loaded from the real datasets and their fingerprints.', read: 'Each source file\'s SHA-256 must match the download manifest, otherwise import stops.', terms: ['SHA-256', 'Alibaba GPU trace', 'NESO'], origin: 'real' },
  // explainable AI
  'Guides and decision trace': { plain: 'Step-by-step explanations. Pick a topic and click through the steps.', read: 'Each step links to the screen it describes and, where possible, to the recorded evidence.' },
  'Publication comparisons': { plain: 'Results of the earlier research study on held-out tests.', read: 'Each table compares a new method with a simple baseline on the same test cases.', terms: ['Held-out', 'Baseline'] },
  'Training progress': { plain: 'How much each Q-learning seller earned per training episode.', read: 'Lines rising then flattening mean the bots learned a stable pricing habit.', terms: ['Q-learning', 'Q-table'], origin: 'modelled' },
  'Matched pricing interventions': { plain: 'The same market replayed three ways: no change (sham), one seller cuts, one seller raises. The rival\'s reaction is compared.', read: 'If the rival drops its price only after a cut, it is punishing. The slider shows one round in detail.', terms: ['Counterfactual probe', 'Reward-punishment'] },
  'Learned pricing states': { plain: 'A state machine summarising how the trained bots price.', read: 'Accuracy is how often it predicts the bot\'s next action on unseen episodes; compare it with the majority baseline.', terms: ['Automaton', 'Accuracy', 'Baseline'] },
  'Held-out runtime estimates': { plain: 'Real job durations compared with three ways of estimating them in advance.', read: 'X axis = test job; Y axis = seconds. A good estimate sits just above the observed line, not far above it.', terms: ['Held-out', 'Pinball loss'], origin: 'real' },
  'Paired allocation comparison': { plain: 'Estimated emissions of each scheduler on the same jobs, grid and offers.', read: 'Lower bars = less CO₂. Switch the runtime model to see how the estimate method changes the picture.', terms: ['Paired comparison'], origin: 'real' },
  // campus
  'GPUs offered to the market (median estimate)': { plain: 'How many GPUs of each model a campus could offer, at the middle of the estimate.', read: 'Longer bar = more GPUs. Old cards that current AI software cannot use are left out.', terms: ['Monte Carlo'], origin: 'modelled' },
  'Observed central HPC': { plain: 'Published GPU clusters of the institute, with links to the source pages.', read: 'Badge: observed = published count; derived = calculated from published data; estimated = modelled.', terms: ['Provenance'], origin: 'real' },
  'When GPUs are online': { plain: 'The chance a GPU of each kind is available at each hour of a weekday.', read: 'X axis = hour (0 to 23); Y axis = probability from 0 to 1. Labs are free at night; laptops in the evening.', origin: 'modelled' },
  'Grid carbon intensity': { plain: 'How much CO₂ each kWh of electricity causes at each hour, for the Indian grid.', read: 'Lower is cleaner. The dip around midday is solar power. This curve is a labelled assumption.', terms: ['Carbon intensity'], origin: 'modelled' },
  'Relative speed by job type': { plain: 'How fast each GPU is for different jobs, compared with an RTX 3060.', read: '2.00× = twice as fast as an RTX 3060; "no fit" = not enough memory for that job.', terms: ['Roofline'], origin: 'real' },
  'Policy text': { plain: 'The rule text to compile. Each sentence is treated separately.', read: 'Deterministic uses fixed patterns; LLM-guided asks an AI and then checks every value against the text.', terms: ['Pattern', 'Verifier', 'LLM'] },
  'Evidence': { plain: 'Your text with each compiled rule highlighted, plus anything flagged for a reviewer.', read: 'A flagged sentence had no checkable rule. A person must rewrite or dismiss it.', terms: ['Source span', 'Finding'] },
  'Compiled rules': { plain: 'The rules found in the text. Click one to see its checking machine.', read: 'Each shows its pattern, its values (slots) and its formula.', terms: ['Pattern', 'Slot', 'LTLf'] },
  'Monitor automaton': { plain: 'The checking machine for the selected rule, drawn as a graph.', read: 'Circles are states; arrows are events. Green states = rule kept; the red state = rule broken (it never leaves).', terms: ['Automaton', 'State', 'Transition', 'Monitor'] },
  'Agent under audit': { plain: 'Pick the pricing bot to audit and the rules to check it against.', read: 'Reward-punishment colludes by design; Scarcity pricer and Fixed premium charge high prices honestly. They are the hard test.', terms: ['Pricing bot', 'Hard negative'] },
  'Learned behaviour automaton': { plain: 'The bot\'s behaviour, learned as a state machine by asking it questions through the simulator.', read: 'Amber states = the bot is charging the monopoly price or more. Red arrows = price cuts. A short red detour that returns to amber is the punish-then-return pattern.', terms: ['L*', 'Mealy machine', 'Monopoly price'] },
  'Counterfactual probe': { plain: 'What the bot does if its rival cuts its price once, compared with a replay where the rival does not.', read: 'If the bot cuts too, then goes back up, it is punishing. The score from 0 to 1 says how strongly; 0.5 or more is flagged.', terms: ['Counterfactual probe', 'Motif score', 'Reward-punishment'] },
  'Conformance check': { plain: 'For each rule: will this bot ever break it? The answer is found by search, then confirmed on the real bot.', read: 'Violation + confirmed = the bot really breaks the rule after the event sequence shown. No violation = the search found no way to break it.', terms: ['Conformance check', 'Counterexample'] },
  'Scenario': { plain: 'Set up the simulated semester: the two bots, length, seed, demand and rules.', read: 'Real trace demand replays real Alibaba GPU job timing and lengths (load-matched); Modelled uses the designed demand curve.', terms: ['Seed', 'Enforcement', 'Load-matched'] },
  'Posted prices': { plain: 'The price each owner posted every hour.', read: 'Y axis = credits per GPU-hour. Shaded bands = deadline weeks. Dashed lines = competitive (lower) and monopoly (upper) levels. Hugging the upper line all the time suggests collusion.', terms: ['Nash price', 'Monopoly price', 'Deadline week'] },
  'Rule monitors': { plain: 'Each rule and how many times it was broken in this run.', read: '0 = kept all semester. Witnesses show the hour and reason of the first breaks.', terms: ['Monitor'] },
  'RQ1 · Compiling campus policies': { plain: 'How accurately three methods turn English rules into checkable rules, on wording they had never seen.', read: 'Slot F1 near 1 = values extracted correctly. Compare "template held-out" (familiar style) with "paraphrased held-out" (rewritten by an AI).', terms: ['F1', '95% CI', 'Held-out', 'Paraphrase', 'Verifier'], origin: 'generated' },
  'RQ2 · How faithful are learned behaviour automata?': { plain: 'How well each learning method copies each bot, tested on weeks it never saw.', read: '1.000 = predicted every next price. The number in brackets is the machine\'s size; smaller is easier to read. Majority is the baseline.', terms: ['L*', 'RPNI', 'IOAlergia', 'Accuracy', 'Baseline'], origin: 'modelled' },
  'RQ3 · Separating collusion from legitimate high prices': { plain: 'Which detector tells colluding bots apart from honest bots that charge high prices.', read: 'Higher F1 and a lower false-alarm rate are better. The price-only test flags honest high prices; the automaton test looks for punishment instead.', terms: ['Precision', 'Recall', 'F1', 'False-alarm rate', 'Hard negative'], origin: 'modelled' },
  'RQ4 · Predicting rule breaks before they happen': { plain: 'Whether the conformance check predicts the rule breaks that later appear in simulated markets.', read: 'Every predicted break is replayed on the real bot (confirmed). Recall of observed = the share of breaks seen in 30 market runs per pair that were predicted.', terms: ['Conformance check', 'Recall'], origin: 'modelled' },
  'RQ5 · Repairing the rules': { plain: 'Rule versions tried as fixes, from mild to strict, and whether any meets all three goals.', read: 'Goal: deadline-week prices down at least 25%, missed deadlines no more than 5% worse, owners keeping at least 90% of competitive profit. "Re-learned" = after the Q-learning bots adapt to the rule.', terms: ['Enforcement', 'Price index', 'Q-learning'], origin: 'modelled' },
  'LLM pricing agents (Groq)': { plain: 'An AI language model set the prices. Two prompt wordings were tried, then audited like the other bots.', read: 'Price index near 0 = competitive, near 1 = monopoly. The punishment score is from logs only (passive).', terms: ['LLM', 'Price index', 'Motif score'], origin: 'live' },
  'Robustness: real Alibaba demand': { plain: 'The collusion and rule-break tests run again with real GPU cluster demand instead of the modelled demand.', read: 'If the numbers barely move, the conclusions do not depend on the modelled demand. The left column is modelled, the right column real-trace.', terms: ['Alibaba GPU trace', 'Load-matched', 'Burstiness'], origin: 'real' },
  // learn
  'What PACT does': { plain: 'The short story of the platform: the problem, the market, the rules and the research.' },
  'Guides by role': { plain: 'Step-by-step instructions for each kind of account. Your own role is selected first.', read: 'Do the steps in order; each "Go there" button opens the right page.' },
  'How to read the research results': { plain: 'For every study: what question it answers, how it was tested and how to read its numbers.', terms: ['Held-out', 'Baseline', 'F1'] },
  'How the real Alibaba data was used': { plain: 'The exact steps that turn the real Alibaba GPU trace into the demand used by the robustness check and the Simulation lab.', terms: ['Alibaba GPU trace', 'SHA-256', 'Burstiness', 'Load-matched'], origin: 'real' },
  'Real job lengths': { plain: 'How long real GPU jobs ran in the Alibaba cluster.', read: 'X axis = running time in whole hours; Y axis = share of jobs. Most jobs are short.', origin: 'real' },
  'How to read charts and tables': { plain: 'The conventions every chart and table in PACT follows.' },
  'Dictionary': { plain: 'Every technical word used in PACT, explained simply. Type to search.' },
  'Where the data comes from': { plain: 'Every dataset and model input used by the research, whether it is real, modelled or generated, and how it was used.', terms: ['Provenance'] },
};

export const ROLE_GUIDES: { id: string; title: string; who: string; login: string; steps: { title: string; detail: string; to: string }[] }[] = [
  { id: 'admin', title: 'Administrator', who: 'Runs the platform: sees everything, approves agreements, gives credits and runs research.', login: 'Workspace: Operations and research',
    steps: [
      { title: 'Check the system is healthy', detail: 'Top bar: "GPU connected". Overview: no failed jobs needing attention.', to: '/' },
      { title: 'Approve an agreement', detail: 'Agreements → Load example → Extract rules → check each rule\'s source words → Approve policy.', to: '/agreements' },
      { title: 'Run a test job', detail: 'Overview → Submit job → Preview placement → Submit live job. Open it to download the output and evidence.', to: '/jobs/new' },
      { title: 'Give students credits', detail: 'Credits → Grant to all students, for example 10 credits before a deadline week.', to: '/credits' },
      { title: 'Handle problems', detail: 'Incidents shows GPUs that stopped answering or outputs that were rejected. Choose an action; your reason is recorded.', to: '/incidents' },
      { title: 'Run research', detail: 'Research Lab for scheduling experiments; Campus research for the rule and pricing-bot studies.', to: '/research' },
    ] },
  { id: 'producer', title: 'GPU owner (producer)', who: 'A lab that owns a GPU and rents its time to students.', login: 'Workspace: Producer (GPU owner)',
    steps: [
      { title: 'Check your GPU', detail: 'Compute capacity: your runner should be online and ready.', to: '/capacity' },
      { title: 'Publish an offer', detail: 'GPU exchange → Publish capacity → pick the GPU, name, time window and price per GPU-hour → Publish offer.', to: '/market' },
      { title: 'Watch bookings', detail: 'Bookings shows each reservation live. You see the status and charge, but not the student\'s files.', to: '/bookings' },
      { title: 'Collect earnings', detail: 'Credits → Workspace treasury: each payout row is one finished job.', to: '/credits' },
    ] },
  { id: 'consumer', title: 'Student (consumer)', who: 'Books GPU time with weekly credits.', login: 'Workspace: Consumer (student)',
    steps: [
      { title: 'Check your credits', detail: 'Credits shows what is available. You get a weekly grant.', to: '/credits' },
      { title: 'Have an approved agreement', detail: 'Agreements: write what your job needs, extract rules and ask your reviewer to approve it. The demo account already has one.', to: '/agreements' },
      { title: 'Get a quote', detail: 'GPU exchange → Request quote on an offer → pick your agreement → Get quote. Check the maximum charge.', to: '/market' },
      { title: 'Book it', detail: 'Confirm reservation. The maximum charge is held from your wallet.', to: '/market' },
      { title: 'Follow the job', detail: 'Bookings: reserved → running → succeeded in about 10 seconds. Open it to see the receipt and the protocol check.', to: '/bookings' },
      { title: 'See what you paid', detail: 'Credits: the hold is released and only the GPU time actually used is charged.', to: '/credits' },
    ] },
  { id: 'reviewer', title: 'Reviewer (faculty or TA)', who: 'Approves the agreements students write.', login: 'Workspace: Operations and research',
    steps: [
      { title: 'Open the review queue', detail: 'Agreements → Review queue lists drafts, oldest first.', to: '/agreements' },
      { title: 'Check each rule', detail: 'Every rule shows the exact words it came from. Make sure the numbers and units are right.', to: '/agreements' },
      { title: 'Approve or reject', detail: 'Approve only when there are no open findings; otherwise reject with a note.', to: '/agreements' },
    ] },
  { id: 'research', title: 'Reading the research results', who: 'For anyone presenting or checking the results.', login: 'Any account',
    steps: [
      { title: 'Understand the idea', detail: 'Campus overview: rules and pricing bots are both turned into automata and checked against each other.', to: '/campus' },
      { title: 'See a rule become a machine', detail: 'Policy studio → Compile policy → click a rule to see its automaton.', to: '/campus/policies' },
      { title: 'Watch bots compete', detail: 'Simulation lab: compare Competitive, Reward-punishment and Q-learning bots, with modelled or real demand.', to: '/campus/simulate' },
      { title: 'Audit a bot', detail: 'Audit lab: learn a bot\'s state machine, run the "what if" probe and the rule check.', to: '/campus/audit' },
      { title: 'Read the numbers', detail: 'Study results: read the plain-words summary under each question, then the tables.', to: '/campus/results' },
      { title: 'Check the data', detail: 'Learn → Where the data comes from: what is real, what is modelled and what is generated.', to: '/learn' },
    ] },
];

export type DataSource = { name: string; origin: Origin; what: string; how: string; where: string; link?: string };

export const DATA_SOURCES: DataSource[] = [
  { name: 'Alibaba GPU cluster trace (OpenB, 2023)', origin: 'real', link: 'https://github.com/alibaba/clusterdata/tree/master/cluster-trace-gpu-v2023',
    what: '8,152 real jobs (pods) from an Alibaba production GPU cluster, 7,064 of them using GPUs, with arrival time, start, end and GPU size.',
    how: 'Research Lab replays these jobs as the demand every scheduler must serve. The campus robustness check and the Simulation lab\'s "Real trace" option take the hourly arrival pattern (from the dense 34-day collection window) and real job lengths (rounded up to whole hours), scaled so the total GPU work equals the modelled market.',
    where: 'Research Lab, Data sources, Simulation lab (Real trace), Study results (robustness)' },
  { name: 'NESO Great Britain carbon intensity (October 2025)', origin: 'real', link: 'https://api.carbonintensity.org.uk/',
    what: '1,344 half-hour readings of real grid carbon intensity, with the forecast that was published in advance.',
    how: 'Research Lab scores every schedule with the actual readings, while the carbon-aware scheduler may only use what was known in advance.',
    where: 'Research Lab, booking Scheduling evidence' },
  { name: 'Campus GPU facilities and GPU specifications', origin: 'real',
    what: 'Published GPU counts for institute clusters (for example IIT Bombay PARAM Rudra, 60 × A100) and manufacturer specifications for each GPU model.',
    how: 'Shown with their source links in Campus overview; GPU power and speed feed the campus simulator and the speed table.',
    where: 'Campus overview, Simulation lab' },
  { name: 'Your own GPU (RTX 4050) and its jobs', origin: 'live',
    what: 'Every live job really runs on this laptop\'s GPU; timings, hashes and charges are measured, not simulated.',
    how: 'Execution evidence, receipts, the protocol check and credit settlement all use these measurements.',
    where: 'Job queue, Bookings, Credits' },
  { name: 'Campus GPU supply estimate', origin: 'modelled',
    what: 'How many lab desktops, research workstations and student laptops a campus could offer.',
    how: 'A seeded Monte Carlo model built on the observed facility counts; laptop GPU models follow the Steam Hardware Survey mix. Each figure is labelled estimated.',
    where: 'Campus overview' },
  { name: 'Campus market: prices, semester calendar, student budgets', origin: 'modelled',
    what: 'A fixed price list (0.6 to 4.0 credits/hour), a semester with deadline and exam weeks, and students\' willingness to pay and patience.',
    how: 'No real campus GPU market exists yet, so these are designed inputs. Every run is seeded, so it repeats exactly. The robustness check replaces the demand timing and job lengths with the real Alibaba trace to test whether the conclusions depend on these choices.',
    where: 'Simulation lab, Audit lab, Study results RQ2 to RQ5' },
  { name: 'Pricing bots', origin: 'modelled',
    what: 'Competitive, fixed premium, follower, scarcity, scripted reward-punishment and Q-learning bots, plus LLM bots through Groq.',
    how: 'Scripted bots have a known answer (colluding or honest), so detectors can be scored. Q-learning bots learn on their own, as in Calvano et al. (2020); LLM bots follow Fish et al. (2024).',
    where: 'Simulation lab, Audit lab, Study results' },
  { name: 'Campus rule corpus (RQ1)', origin: 'generated',
    what: 'Lab notices and course rules generated from templates in separate wording families, plus a copy rewritten by an LLM.',
    how: 'The compilers are tested on wording families they were not written for, and on the AI-rewritten copy. The numbers in each rewritten sentence are checked so the meaning is unchanged.',
    where: 'Study results RQ1, Policy studio' },
  { name: 'Contract datasets (CUAD, ContractNLI, LEDGAR)', origin: 'real',
    what: 'Public legal contract collections included in the source folder.',
    how: 'Kept for separate contract-extraction experiments; the live agreement extractor is tested on its own supported rule patterns.',
    where: 'Source folder only' },
];
