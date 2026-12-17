# Every tab of PACT-Compute, explained simply (18 December 2026)

For each tab: **what it shows**, **what to do** and **what to say** to the teacher. The order follows the menu on the
left. Every page also opens with its own "How to use this page" box (keep **Plain English: on** in the top bar) and
every panel has an "In plain words" box, so you can always read the explanation off the screen.

The step-by-step demo script is [DEMO_TODAY.md](DEMO_TODAY.md). Logins and passwords: `demo-accounts.cmd`, or the
private `pact-compute/.local/faculty-demo/PASSWORDS.md` on Sohan's laptop.

## Two systems in one website

| | GPU platform (the main project) | Classic exchange (where it started) |
|---|---|---|
| Idea | A college shares its GPUs: projects get quotas and credits, a scheduler places jobs, every job is verified and billed | A marketplace: an owner publishes GPU time at a price, a buyer books it under an approved agreement |
| Menus | My compute, My machines, Control room, most of Lab | Lab → Classic exchange (Exchange overview, GPU exchange, Bookings, Job queue, Agreements, Compute capacity, Credits, Team) |
| Logins | `admin`, researchers (`sashank`, `nithesh`, `asha`, `ravi`, `meera`), `priya`, `demo-producer` as GPU owner | `demo-producer` (seller), `demo-consumer`, `demo-consumer-2` (buyers), `demo-reviewer`, `demo-reviewer-2` (approvers), `admin` |
| Credits | Project credits (My compute shows 1,605 for admin's three projects) | Personal wallet: the **coin chip in the top bar** (150.00 cr for admin) |

So the two credit numbers on screen are different pots, not an error.

**Are `demo-producer` and `demo-consumer` separate?** Partly.
- `demo-consumer`, `demo-consumer-2`, `demo-reviewer` and `demo-reviewer-2` belong to a separate buyer organisation
  ("demo-vision") and only use the classic exchange.
- `demo-producer` is in the same organisation as the platform. It is the registered **owner** of the real GPUs `Lab RTX`
  and Nithesh's GTX 1650. When platform jobs run on them, the payout goes to `demo-producer`'s wallet (6 payouts so far).
  So `demo-producer` shows "a GPU owner gets paid" on the platform (**My machines**) as well as selling on the exchange.
- Use them only if there is time, for "lend a GPU and earn" and "book GPU time under an agreement". The main demo is the
  platform.

## The top bar

| Item | What it means | What to do |
|---|---|---|
| **Live: waiting for events** | Live updates are connected; it shows each new event (job placed, finished, alert) as it happens | Nothing. "Live updates off (polling)" also works, just slower |
| **Plain English: on** | Shows the explanation boxes on every page | Keep it on during the demo |
| Search (Ctrl K) | Jump to any page or action by typing | Type "images" or "fleet" to jump there |
| **GPU connected** | The classic exchange's GPU runner on Sohan's laptop is reporting in | If it says offline, the server's GPU runner has stopped |
| **SQLite** | The database type in use | Nothing |
| Coin chip (**150.00 cr**) | Your personal classic-exchange wallet | Click it to open Credits |
| Sun icon | Light or dark theme | Light theme is easier on a projector |
| Name chip (**admin**) | Who is signed in; sign out or switch workspace here | Sign out before switching login |

## My compute: a researcher's or student's view

| Tab | What it shows | What to do | What to say |
|---|---|---|---|
| **Overview** | Running and waiting jobs (with the reason for waiting), credits available per project, spending rate and how long the credits last | Point at the four numbers, then click **Request a GPU** | "Everything a student needs on one page: what runs, what waits and why, and how long the credits last." |
| **Cluster and slicing** | A batch of generated images split across several workers, each GPU shared in slices | Pick a funded project, **Preview**, read the row ranges and the credits held, then submit | "One job can be split across machines, and one GPU can be shared by several small jobs." |
| **Private images** | Classify your own pictures on machines you choose by name | **Use sample drawings** (or upload photos), tick `Lab RTX`, tick consent, **Run**; read each picture's label and which machine did it; **Delete images** after | "The pictures only go to the machine you name, and you can delete them. This ran on a real RTX 4050." |
| **Request a GPU** | A 4-step form: what to run, how much GPU, how long, which project; a live quote on the right | Pick a template (e.g. LLM inference), a share (whole, half, quarter), the project, a time limit; read "Starts now / Will queue / Cannot run here" and the maximum cost | "The quote is honest before you commit: whether it starts now and the most it can cost." |
| **Workloads** | Every job: status, GPU, progress, credits charged, real or simulated | Open a job: **Placement and progress** (with **Heat and pacing**), **Live metrics**, **Logs**, **Verification**, **Metering lines** | "Each job shows where it ran, the GPU readings, whether the work was proved real, and the 10-second billing slices." |
| **Grants and quotas** | How much GPU each project is guaranteed, and time-bound grants | Read the quota tree; as admin, approve or extend a grant | "Quota is guaranteed. Above it, a project can borrow idle GPUs that are taken back when the owner needs them." |
| **Contract agreements** | Plain-English service terms turned into checkable clauses, against a GPU owner's offer | Pick an offer and project, write one requirement per sentence, **Check clauses** (green = understood, red = rejected with reason), propose | "Each sentence becomes a rule the system checks against what actually ran." |

## My machines: a GPU owner's view (`admin`, `demo-producer`)

| Tab | What it shows | What to do | What to say |
|---|---|---|---|
| **My GPUs** | The machines you lend: online or not, live load, temperature, power, trust score, what runs on them, what they earned | Point at the temperature and trust; "reclaim on" on the machine takes the GPU back | "The owner sees what runs on their GPU and what it earns, and can take it back any time." |
| **Whole fleet** | Every GPU the platform can use, real and simulated | Find the three real laptops (gold or "real" label) | "Three real laptops; the rest is clearly labelled simulation." |
| **Offers and agreements** | The owner's prices and the agreements made against them | Show an offer and its price per GPU-hour | "Owners set their own price." |

## Control room: the administrator's view (`admin`)

| Tab | What it shows | What to do | What to say |
|---|---|---|---|
| **Control room** | The whole platform on one screen: GPU tiles, waiting queue with reasons, quotas, alerts, budgets at risk | Scan the five top numbers (amber or red needs a look); click a GPU tile to open its job | "The operator sees every GPU and every waiting job with its reason." |
| **Allocation timeline** | Who has which GPU when, on one time axis | Pick 24 h; hover a bar | "Grants and running jobs over time; the red line is now." |
| **GPU fleet** | Every node and GPU, live: utilisation, temperature, power, trust, speed | Check the real nodes are Ready and recently seen | "Trust is the verification record; Perf is the speed compared with an RTX 3060." |
| **Cluster builder** | Turns machines into a pool: which nodes, how GPUs are shared, project quotas | Open it and read a change preview; don't apply during the demo | "Every change shows before and after, and is applied all at once or not at all." |
| **Workloads** | Same as under My compute, for everyone's jobs | As above | |
| **Alerts and health** | Health checks per node and GPU: heartbeat, temperature, errors, throttling, power, idle allocations | Read Problems (HARD = confirmed, SOFT = still retrying) | "Like a hospital monitor for the GPUs." |
| **Incidents** | Problems a person must decide, such as a GPU going silent mid-job | Open one, read the evidence, pick an allowed action | "The system doesn't punish automatically; a person decides, and the reason is recorded." |
| **Scheduler internals** | How GPUs are split between projects, with the arithmetic | Press **Next action** and read each decision's "Why" (borrow, take back, preempt) | "Fair sharing with a reason for every decision." |
| **Quotas and grants** | Same as Grants and quotas | | |
| **GPU reputation** | How much each GPU is trusted and how often it is re-checked | Pick a GPU; read the formula with its numbers; move the cheat rate and see how fast a cheater is caught | "New or suspicious GPUs are checked more often; a failed check makes checks frequent again." |
| **Usage and budgets** | Per project: GPU hours allocated vs busy, verified hours, energy, credits charged, open disputes | Pick a period; compare allocated with busy; read Open disputes | "Only verified time is charged; unverified time waits for a person in a dispute." |
| **Contract agreements** | As above | | |
| **People and access** | Every account: role, status, MFA, last sign-in, failed attempts; **Add a person**, **Project membership** | Show the list; add a test person if asked, then suspend it | "Each person has their own login and role; only the admin manages people." |
| **Team and invitations** | Invitation codes for the classic exchange | Usually skip | |

## Lab: research, results and the classic exchange

| Tab | What it shows | What to do | What to say |
|---|---|---|---|
| **Lab home** | How the research pieces fit | Read "How the pieces fit" | |
| **Four objectives and results** | The four goals (fair scheduling, rules checked, billing verified, misuse detected), each with how, a live link, numbers and limits | Open one objective; click **Reproduce this result** under a number to show its file, fingerprint and command | "Every number says where it comes from: measured, real trace, calibrated, modelled or simulated." |
| **Demo walkthrough** | One request followed through placement, verification and a sample bill; an image classified on the server's processor with the regions that mattered | Open a step; change accepted or refunded rows and watch the charge | "The bill only counts accepted work; refunds reverse it." |
| **Checks and studies** | How rules, checks and sharing decide; progress on the five research questions | Type a rule and see which words were understood | |
| **Digital twin** | A simulator driven by a real Alibaba GPU-cluster trace, to compare policies | Pick a size, tick variants, run; read the table | "We test a policy on the simulator before using it. Labelled simulation." |
| **3D digital twin** | The fleet as racks of GPUs you can turn and click; replay of a simulated run | Pick Replay, press Play, click a GPU; gold diamond = real GPU | "Colour is state, height is how much of the GPU is used." |
| **Integrity** | Abuse checks: idle hoarding, paying your own GPU, credit rings, approving your own grants, GPUs that only work when checked, one GPU registered twice | Open a finding and read its evidence | "Findings go to a person; they are not automatic penalties." |
| **Scheduler internals**, **GPU reputation** | As in Control room | | |
| **Energy and carbon** | How each job's CO₂ is estimated (energy × PUE × grid intensity); flexible jobs waiting for cleaner hours | Read the timeline; try the deferral what-if | "It saves about 4.65 % CO₂ in simulation, but deadline misses double. We report both." |
| **Why these simulated numbers** | Each simulated GPU number, its model, the real measurements it was fitted to and how well it predicts another real GPU | Read the validation table | "The simulator was checked against our real GPUs; the errors are shown, including the bad ones." |
| **Campus overview** | The automata research idea and how many GPUs a college could share | Pick an institution | |
| **Policy studio** | An English rule turned into a checking machine (automaton) | Keep the example, **Compile policy**, click a rule, step through events until it is kept (green) or broken (red) | "A sentence becomes a machine that checks it; vague sentences are flagged, not guessed." |
| **Audit lab** | A pricing bot learned as a state machine and tested for collusion | Pick Reward-punishment, **Learn and check**; compare with Scarcity pricer (honest) | "We learn the bot's strategy and test it, instead of judging by high prices alone." |
| **Simulation lab** | A simulated semester: two owners set prices, students arrive with deadlines | Pick two bots, a seed, **Run semester slice**; read the price chart (shaded = deadline weeks) | |
| **Live collusion watch** | A live market where two sellers collude; the detector catches them | Let it run; open "How the detector decided"; click **Switch B to competitive** (alert clears) and **Show a false alarm** | "Only our automaton test needs both the learned strategy and a live probe, so honest high prices don't trigger it. The colluding pair is scripted." |
| **Study results** | Answers to the five research questions | Read the "In plain words" summary first; compare each method with its baseline row | |
| **Research Lab**, **Data sources** | Replays of real cluster demand; the real datasets with fingerprints | Show Data sources: each file's SHA-256 | "The data is real and fingerprinted." |
| **Explainable AI** | Step-by-step guides of how decisions are made | Pick a guide and click through; **Open related screen** jumps there | |
| **Exchange overview** … **Credits**, **Team** | The classic exchange (see "Two systems" above) | As `demo-consumer`: GPU exchange → request a quote → confirm → Bookings → Credits | "Booking holds the maximum charge; only the time used is paid." |
| **Learn** | Guides for every role and a dictionary of terms | Open your role's guide | |

## The admin command line (CLI)

There is a `pact` command line for **administrators only**; researchers are refused and use the website. It talks to
the same server. Checked on the live server on 18 December: sign-in, `whoami`, `projects`, `fleet`, `jobs`, `credits`,
`usage` and `integrity` all work.

On Sohan's laptop, in PowerShell from the `pact-compute` folder. Sign in once (it asks for the admin password and
saves a token in your user folder, `.pact\cli.json`):

```powershell
.\scripts\pact.ps1 login --server http://127.0.0.1:8767 -u admin
```

Then, for example (make the window wide, the tables are wide):

```powershell
.\scripts\pact.ps1 fleet
```

| Command | What it shows or does |
|---|---|
| `whoami`, `projects` | Who you are; each project's quota, credits, spending and hours left |
| `fleet`, `top` | Every GPU with state, utilisation, power, temperature (`top` refreshes live, like nvidia-smi for the whole fleet) |
| `jobs --all`, `job ID`, `logs ID -f` | All jobs; one job; its log as it runs |
| `submit TEMPLATE --project P --hours H` | Submit a job, e.g. `submit llm-inference --project rtx-lab --hours 1` |
| `verify ID` | Re-checks a job's signed receipts on your laptop: is the GPU time real? |
| `verify node NODE` | Sends a timed proof-of-GPU challenge to a machine now |
| `credits PROJECT`, `usage --days 1`, `budgets` | A project's credit history; usage per project; budgets |
| `users list`, `audit --verify` | Accounts; checks the tamper-evident audit chain |
| `integrity --days 1` | Abuse checks (hoarding, credit rings, ...) |
| `twin run`, `rules check`, `offers`, `agreements` | Simulator runs, rule checks, owners' offers, contract agreements |

Good moment to show it: after the website tour, run `fleet`, then `verify` on the job you ran on the RTX 4050. Say:
"The same platform is scriptable for administrators; the receipts are re-checked on this laptop, not just trusted."
Sign out afterwards with `.\scripts\pact.ps1 logout`.
