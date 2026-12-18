# PACT-Compute demo guide (the only one you need)

Updated 18 December 2026. Simple steps, in order. `→` means "then".

Contents: 1 Before you start · 2 The idea · 3 Logins · 4 Real vs simulated GPUs · 5 The demo, step by step ·
6 Every tab explained · 7 Admin command line · 8 Numbers to quote · 9 Methodology and novelty · 10 If something goes wrong ·
11 Appendix: three-laptop setup and sign-off

---

## 1. Before you start (10 minutes)

1. Sohan's laptop: plugged in → Tailscale connected → server running.
2. Check the server is up: open `http://127.0.0.1:8767` (on Sohan's laptop) or `https://sohlappy77.taila1eba6.ts.net`
   (any team laptop on Tailscale).
3. If it is not running: Docker Desktop on (for KWOK) → open PowerShell in `pact-compute` → set the GPU limit and the
   cluster address → start:

   ```powershell
   $env:PACT_OWNER_TEMP_C = '75'; $env:PACT_ALLOW_PRIVATE_FILES = '1'; $env:KUBECONFIG = "$HOME\.pact\pact-dev.kubeconfig"
   ```

   ```powershell
   .\.venv\Scripts\python.exe scripts\demo.py --no-browser
   ```

   Without the first line, Sohan's RTX 4050 accepts no jobs (safety rule), and pool `kwok` cannot reach Kubernetes.
   Check KWOK after starting: `kubectl get nodes` (with the same `KUBECONFIG`) lists `kwok-a`. Stop with
   `.\.venv\Scripts\python.exe scripts\demo.py --stop`. Data and accounts are kept.
4. Passwords: double-click `demo-accounts.cmd`, or open `pact-compute\.local\faculty-demo\PASSWORDS.md` on Sohan's
   laptop. **Never on the projector, never in a chat.**
5. Open one browser window per login (separate browser profiles, or Edge + Chrome). Switching login → sign out first.
6. Keep **Plain English: on** (top bar). Every page then opens with **How to use this page** (purpose → numbered steps
   for your role → how to read it → where the numbers come from), and every panel has **In plain words**.
7. Light theme (sun icon) reads better on a projector.

## 2. The idea in plain words

- Problem → labs have GPUs sitting idle, students have none before deadlines.
- PACT → a college GPU-sharing platform that runs on **credits** (not money):
  - owners **lend** GPUs → a **fair scheduler** shares them between projects →
  - every job is **verified** (was the GPU work real?) → only verified time is **billed** → the owner is **paid**.
- Safety → the owner's laptop is protected: jobs slow down as the GPU warms and stop at the owner's temperature limit.
- Rules → plain-English agreements become checkable rules; pricing bots are checked for **collusion**.
- One sentence: *"PACT shares a college's GPUs fairly, proves the work was real before charging for it, and checks the
  rules and the pricing bots automatically."*

## 3. Logins: who sees what

Each role sees only what it needs (the menu and the pages are limited per role; the server checks every request too).

| Login | Role | Pick at sign-in | Sees | Use it to show |
|---|---|---|---|---|
| `admin` | Administrator | Operations and research | Everything: My compute, My machines, Control room, Lab | Running the platform, people, credits, research |
| `sashank`, `nithesh` | Researcher, **RTX Lab** | Operations and research | My compute + research pages; no Control room, no People | A student running work on **real** GPUs |
| `asha`, `meera` | Researcher, Vision lab | Operations and research | Same, but only Vision lab's jobs | Projects are kept apart (simulated GPUs) |
| `ravi` | Researcher, NLP lab | Operations and research | Only NLP lab's jobs | Same, second lab |
| `priya` | Student (consumer), Vision lab | Consumer | My compute + the classic exchange | A student with credits but no GPU |
| `demo-producer` | GPU owner | Producer | My machines + exchange pages they sell on | Lending a GPU, setting a price, getting paid |
| `demo-consumer`, `demo-consumer-2` | Buyers (a separate organisation) | Consumer | Classic exchange only | Booking GPU time; two people racing for one slot |
| `demo-reviewer`, `demo-reviewer-2` | Faculty or TA | Operations and research | Exchange approvals + research pages | Approving agreements |

Notes
- `demo-producer` is the registered owner of the real GPUs (`Lab RTX`, Nithesh's GTX 1650) and the simulated machines
  `dgx-a`, `dgx-b` → it publishes offers for both pools and payouts for jobs on them go to its wallet.
- `demo-consumer`, `demo-reviewer` belong to a separate buyer organisation → they never see the platform's projects.
- Platform GPU offers (published on My machines → Offers and agreements) are seen by logins in the GPU owner's
  organisation → use `priya`, `asha` or `ravi` to consume them. `demo-consumer` sees the classic exchange's offers
  instead → Lab → tab **GPU exchange**.
- `sashank`, `nithesh` have temporary passwords → they must change them at first sign-in.
- Typing the address of a page outside your role → "This page is not part of the … role".

**Two credit pots (not a bug)**
- Coin chip in the top bar (e.g. **150.00 cr** for admin) → your personal wallet in the classic exchange.
- "Credits available" on My compute (e.g. **1,605** for admin) → the credits of your **projects** on the platform.

## 4. Real vs simulated GPUs

**What exists**
- **Real** → pool `campus`: Sohan's RTX 4050 (`Lab RTX`), Sashank's RTX 3060, Nithesh's GTX 1650 (plus a test machine
  `Sashank (CPU impostor)` with no GPU: it exists to show that a fake GPU is caught).
- **Simulated, run by real Kubernetes** → pool `kwok`: 8 × A100 on `kwok-a`, a **KWOK node in a real Kubernetes
  cluster** (k3s in Docker on Sohan's laptop). The real **KAI Scheduler** (NVIDIA's GPU scheduler, as in Run:ai)
  places each job as a pod; PACT does the billing, verification and readings as for any simulated GPU.
- **Simulated** → pool `twin`: 12 GPUs (8 × A100, 4 × H100) on two machines, `dgx-a` and `dgx-b`. They are
  **KWOK-style** nodes: machines with no real hardware behind them. With the Kubernetes backend switched on, the
  platform creates them as KWOK nodes in a real cluster and the real KAI scheduler places work on them. On the demo
  laptop the platform's own scheduler places the work; nothing else changes.
- Owner of all of them → `demo-producer`. It earns the payouts, sets prices and publishes offers for both pools.

**Where the simulated GPUs show up (everywhere a GPU or pool can be chosen or watched)**

| Tab | What you see or do |
|---|---|
| Control room, GPU fleet, Whole fleet, 3D digital twin | Their tiles: load, temperature, power, trust, labelled "sim" |
| My GPUs (`demo-producer`) | `dgx-a`, `dgx-b` with their jobs and earnings |
| Request a GPU | **Pool** dropdown → `twin · 12 simulated (KWOK) GPUs`; **Machine** dropdown → pin `dgx-a` or `dgx-b` |
| Cluster and slicing | Pool dropdown → split a batch over simulated GPUs |
| Grants and quotas, Request GPUs | Pool dropdown includes `twin` |
| Offers and agreements | `demo-producer` picks `twin` as the pool of an offer; students book it |
| Private images | Listed but greyed out: a simulated GPU cannot read real pictures, so it would invent results |
| Workloads, Usage and budgets, Scheduler internals | Their jobs, charges and decisions, labelled simulated |

**How a job gets a real or a simulated GPU**
1. Every project has a default pool:
   - RTX Lab (`sashank`, `nithesh`) → `campus` (real)
   - Vision lab, NLP lab (`asha`, `meera`, `ravi`, `priya`) → `twin` (simulated)
2. On Request a GPU, keep "Project's default pool" or pick another pool from the dropdown (each entry says real or
   simulated and how many GPUs).
3. The scheduler looks only at machines in that pool → picks a free GPU that is big enough.
4. A real GPU is used only if → it is online → its owner is lending it → it is not too hot.
5. Each job is labelled where it actually ran: **real**, **simulated** or **mixed**, on the job list, the job page and
   every result.

**Offering GPU time, with the owner's own rules (real or simulated)**
1. **Login** `demo-producer` (Producer) → sidebar **My machines** → tab **Offers and agreements** → panel **Offer GPUs**.
2. **Pool** → pick `twin` (simulated) or `campus` (real). Share `whole`, GPUs `4`, price `2.0`, available for `720` hours.
3. **Terms and rules** → the example is already filled in:
   `Spare time on a lab GPU; the owner can take it back when needed. All workloads must finish within 4 hours. Jobs must use 1 GPU.`
   - "All workloads must finish within 4 hours." → every booking is at most **4 hours**.
   - "Jobs must use 1 GPU." → every booking takes at most **1 GPU**.
   - Other sentences stay as notes. Nothing is guessed.
4. **Publish offer** → the offer shows "Owner's rules: at most 4 h per booking, at most 1 GPU(s) per booking" and
   "Free: all 4 GPU(s)".
5. **Where it shows up after publishing**
   - Owner (`demo-producer`) → My machines → **Offers and agreements** → panel **GPU offers** → the new row: pool, price, GPUs,
     "until …", the owner's rules, "Free: all N GPU(s)".
   - Students, researchers and admins → **My compute → Contract agreements** → same **GPU offers** panel, and the offer is in the **Offer** dropdown of **Write an agreement**.
   - Admin → **Control room → Contract agreements** (same page) and **Integrity** (price changes are audited).
6. Already live on the demo server → an offer on `twin` at 2.0 credits per GPU-hour, 4 GPUs (its terms do not set a
   per-booking limit; publish a new one as above to show the rules).

**Using (consuming) an offer, and no double booking**
1. Any project member can book an offer: students (`priya`), researchers (`asha`, `sashank`, …). Owners publish,
   admins can do both. You need a project; `demo-consumer` has none (it is the classic exchange's buyer) and is told so.
2. **Login** `priya` (Consumer) → sidebar **My compute** → tab **Contract agreements** → panel **Write an agreement** → pick the offer and the project → hours `2` → text, for example:
   `Jobs must use 1 GPU. Jobs require at least 40 GiB VRAM. Maximum rate is 3 credits per GPU-hour. Total charge must not exceed 20 compute credits. All workloads must finish within 4 hours.`
3. **Check clauses** → each sentence green or red, and the checks against the offer:
   - asking for more hours than the owner's limit → red: "The owner allows at most 4 h per booking".
   - the offer's GPUs already booked in those hours → red: "1 of the offer's 1 GPU(s) are already booked in this
     window (project vision-lab until 18 Dec 11:00); 0 left". Pick a later start or fewer GPUs.
4. **Propose to the owner** → look:
   - Student → same page → panel **Your agreements** → the row says "Clauses compiled, awaiting the producer".
   - Owner → **Offers and agreements** → **Your agreements** → the same row → **Open** → **Accept** / **Decline**.
5. Owner → **Open** → **Accept** → look:
   - **Your agreements** → "Active: the grant is running"; open it → **Agreement protocol** (Drafted → Compiled →
     Accepted → Activated) and **Clause compliance** (each clause kept or broken).
   - **GPU offers** → "Booked: 1 GPU(s) by vision-lab until …; N of M free now".
   - Student → **Grants and quotas** → panel **Time-bound grants** → a new active grant on that pool.
6. Student runs work on it → **Request a GPU** → template → **Next: Size** → Pool = the offer's pool → **Next: Time and project** → project → **Next: Review** → **Submit workload** → look:
   - **Workloads** → panel **Workload list** → the job, its machine (`dgx-a`/`dgx-b` for `twin`), "simulated" or "real".
   - Open the job → **Placement and progress**, **Live metrics**, **Verification**, **Metering lines** (charged at the
     offer's price).
   - Student → **Overview** → panel **Credits by project** → credits go down.
   - Owner → **My GPUs** → "earned …" goes up; admin → **Usage and budgets** → **Project credits** and **GPU usage by
     project**.
7. Two people cannot hold the same GPUs at the same time:
   - while one booking holds them, a second proposal for the same hours is refused;
   - if two were proposed before either was accepted, the owner can accept only the first; the second is refused
     with who holds the GPUs and until when.
8. The offer list always shows "Booked: 1 GPU(s) by vision-lab until …; 3 of 4 free now".
9. Already live on the demo server → `priya` has an active agreement on the `twin` offer, and an embeddings job ran
   under it.

**How the simulated numbers are made (and why they are believable)**

| Number | Comes from |
|---|---|
| Speed of an A100/H100 vs our RTX 3060 (3.6× and 11.8×) | NVIDIA spec sheets: FP32 speed and memory bandwidth, against our **measured** RTX 3060 |
| Job length | If you give none: the length of a **real Alibaba `openb` job of the same kind** (training, inference, batch) within the template's range, picked the same way every time; the job page shows "length from: Alibaba openb trace …". Then ÷ the GPU's speed (an 18-minute inference job takes about 5 minutes on an A100). If you give a length, yours is used |
| Load, power, clock, temperature every second | A model **fitted to our own measured runs** on the RTX 4050 and GTX 1650, checked on separate runs (**Why these simulated numbers** shows the errors) |
| Credits | Verified run time × rate: 1 credit per RTX 3060 hour × the GPU's speed × share (A100 ≈ 3.56 credits/h, H100 ≈ 11.75 credits/h), or the offer's agreed price. So a simulated job's credits follow real Alibaba job lengths |
| Energy and CO₂ of each job | Modelled power × time × **NESO** grid carbon for that half hour (**Energy and carbon**). Shown next to credits; it does not change the price |
| Demand and waiting times in the digital twin | The real Alibaba GPU-cluster trace (`openb`) |
| Carbon | Real NESO grid carbon history |

Not from a dataset → the jobs on the live `twin` pool are the ones people submit (plus long demo jobs so the
simulated tiles are busy: `bert-finetune-long-demo` on 2 GPUs and `llm-inference-all-day-demo` on 1, on Workloads).

**How to read the results**

| | Real GPU job | Simulated GPU job |
|---|---|---|
| Work | Really runs on the laptop's GPU (e.g. the image classifier) | No GPU runs it; progress follows the GPU's speed |
| Temperature, power, load | Measured every second | Modelled from our measured GPUs |
| Output | Real results (labels, embeddings) with fingerprints | None; simulated jobs never produce result files |
| Verification | Real checks: signed receipts, timed GPU challenge, power physics, process check | Same checks on modelled readings |
| Credits | Charged for verified time, paid to the owner | Charged and paid the same way |
| Say | "This happened on a real GPU." | "College-scale capacity, labelled simulation, modelled from our real GPUs." |

Large-cluster research results (digital twin, fairness, waiting times) are simulations too, and are labelled so. The
simulator was checked against our real GPUs (**Why these simulated numbers**), including where it is wrong.

## 5. The demo, step by step (about 20 minutes)

How to read each step:
- **Login** → who to sign in as. The Workspace on the sign-in form is only a hint: a wrong choice still opens the
  account's own workspace.
- **Go to** → sidebar workspace (the four big buttons at the top of the left sidebar: My compute, My machines,
  Control room, Lab) → tab (the link in the sidebar list) → panel (the box on the page, by its title).
- **Do** → the buttons and fields, in order. **See** → what appears and where. **Say** → one line for the teacher.

**Step 1: the fleet (3 min)**
1. **Login** `admin` (Operations and research) → opens on **Control room** by itself.
2. **Go to** Control room → tab **Control room** → the GPU tiles at the top.
   **See** → three real laptops marked "real" + simulated `dgx-a`, `dgx-b` marked "sim". Click a tile → its load,
   temperature, power.
3. **Go to** Control room → tab **GPU fleet** → panel **Nodes and GPUs**.
   **See** → each machine: real or simulated, Ready/Offline, temperature, power, trust, speed (Perf).
4. **Say** → "Three real laptops over a private network; the rest is clearly labelled simulation."

**Step 2: a real job on a real GPU (4 min)**
1. **Login** `sashank` (Operations and research).
2. **Go to** My compute → tab **Private images** → panel **Add images**.
   **Do** → **Use sample drawings** (or choose a phone photo in **Images**).
3. **Go to** same page → panel **Choose machines**.
   **Do** → tick `Lab RTX` (simulated `dgx-a`/`dgx-b` are listed but greyed out, with the reason) → tick the consent box →
   **Run on 1 machine**.
4. **See** (about 20 s) → same page → panel **Image results**: each picture beside the model's top 3 labels with
   percentages, which machine did it, duplicates found → **Download result** (signed JSON).
5. **Go to** My compute → tab **Workloads** → panel **Workload list** → click the newest job.
   **See** → panel **Placement and progress** (row **Heat and pacing**: temperature, batch size, normal / paced /
   cooldown) → panel **Verification** → panel **Metering lines**.
6. **Do** → back on **Private images** → panel **Your image sets** → click the set ("4 images, …") → **Delete images**.
7. **Say** → "The owner set a 75 °C stop. Jobs slow down as the card warms and stop at the limit."

**Step 2b: a job on Sashank's or Nithesh's GPU (3 min)**
Before → the owner is running the PACT agent on their laptop → **Login** `admin` → Control room → tab **GPU fleet** →
panel **Nodes and GPUs** → `sashank-rtx3060` or `nithesh-gtx1650` shows **Ready** (Offline = not lending right now).
1. **Login** `sashank` or `nithesh` (Operations and research; project RTX Lab, pool `campus`).
2. Pictures on their GPU → **Go to** My compute → tab **Private images** → panel **Add images** → **Use sample
   drawings** → panel **Choose machines** → tick `Sashank RTX 3060` / `nithesh-gtx1650` (needs "Ready for private
   files") → consent → **Run on 1 machine** → panel **Image results**.
3. Any other job on their GPU → **Go to** My compute → tab **Request a GPU**:
   - panel **What do you want to run?** → **GEMM burn-in benchmark** (short GPU load test) or **LLM inference service
     with load generator**;
   - **Next: Size** → panel **How much GPU?** → whole, 1 GPU → **Pool** `campus · … real GPUs` → **Machine** → pick
     `Sashank RTX 3060 · campus · real · …` or `nithesh-gtx1650 · campus · real · …`;
   - **Next: Time and project** → panel **For how long, and on whose credits?** → `0.25` hours, project RTX Lab → read
     **Live quote** → **Next: Review** → **Submit workload**.
4. **See** → My compute → tab **Workloads** → open the job → **Placement and progress** (placed on that machine;
   on the GTX 1650 the row **Heat and pacing** shows normal / paced / cooldown) → **Live metrics** (its real
   temperature, power, load) → **Verification** → **Metering lines**.
5. Owner's view → **Login** `demo-producer` → My machines → tab **My GPUs** → that machine's jobs and "earned".
6. **Say** → "Same website, a different person's laptop over the private network; the work and the readings are real."
7. If it stays waiting → open the job: the reason says why (machine offline, too hot, owner using it). The GTX 1650
   takes work only when Nithesh's agent runs with the 70 °C limit.

**Step 3: who can do what (2 min)**
1. **Login** `sashank` → **See** → the sidebar has My compute and Lab only: no Control room, no People and access.
2. **Login** `admin` → **Go to** Control room → tab **People and access**.
   - panel **Directory** → every account, its role and status.
   - panel **Add a person** → username (e.g. `student1`), full name, role → **Create** → a one-time password appears.
   - panel **Project membership** → pick the project and the person → **Add project member**.
3. **Say** → "Everyone has their own login and role; only the admin manages people."

**Step 4: fair sharing (3 min)**
1. **Login** `asha` (Operations and research).
2. **Go to** My compute → tab **Request a GPU**.
   **Do** → panel **What do you want to run?** → pick a template → panel **How much GPU?** → share and GPUs → panel
   **For how long, and on whose credits?** → hours, project, **Pool** (`twin` = simulated, `campus` = real).
   **See** → panel **Live quote** on the right: "Starts now / Will queue / Cannot run here", the maximum cost.
3. **Go to** Lab → tab **Scheduler internals** → panel **Step through a scheduling cycle**.
   (As `admin` the same tab is under Control room.)
   **Do** → **Load demo scenario** → **Next action** (one step at a time) or **Run the whole cycle** → **Next cycle**.
   **See** → each action's "why": cycle 1 borrows idle GPUs → cycle 2 takes one back → cycle 3 preempts by priority.
4. **Go to** My compute → tab **Grants and quotas** → panel **Quota tree**.
   **Say** → "Quota is guaranteed; above it you borrow idle GPUs that can be taken back."

**Step 5: credits, who pays and who earns (3 min)**
1. **Login** `admin` → **Go to** Control room → tab **Usage and budgets**.
   **See** → panel **GPU usage by project** (hours allocated vs busy vs verified, energy) → panel **Project credits**
   (balance, burn per hour, when it runs out) → panel **Open disputes** → panel **Ledger check** (charges = payouts).
2. Explain the rule:
   - 1 credit = 1 hour of an RTX 3060 laptop GPU, × the GPU's speed and share (A100 ≈ 3.56/h, H100 ≈ 11.75/h).
   - Each job is metered in **10-second slices of real run time** → only **verified** slices are charged → the rest
     goes to a **dispute** for a person to decide (**Charge (work was real)** or **Waive** in **Open disputes**).
   - Every charge → an equal **payout** to the GPU's owner, so the totals always balance.
   - A 20-second job costs about 0.005 credits → shows as 0.00. Longer jobs show real charges.
3. **Login** `demo-producer` (Producer) → **Go to** My machines → tab **My GPUs**.
   **See** → each machine (real and simulated) with "earned …".

**Step 6: trust and cheating (2 min)**
1. **Login** `admin` → **Go to** Control room → tab **GPU reputation** (also under Lab).
   **Do** → panel **GPUs** → click a GPU (two simulated ones are preloaded: one honest, one cheating) → panel
   **Reputation and check rate, with the numbers** → read the formula → panel **Chance of catching a cheater** → move
   the **Cheat rate** slider.
2. **Go to** Lab → tab **Integrity** → panel **Findings** → open one → its evidence.
3. **Say** → "A GPU that slows itself down because it is hot is marked **inconclusive**, not cheating."

**Step 7: offer simulated GPUs and book them (4 min)**
1. **Login** `demo-producer` (Producer) → **Go to** My machines → tab **Offers and agreements** → panel **Offer GPUs**.
   **Do** → **Pool** `twin` → share `whole` → GPUs `1` → keep the price, hours and the example **Terms and rules** →
   **Publish offer**.
   **See** → same page → panel **GPU offers** → the new row: "Owner's rules: at most 4 h per booking" and "Free: all 1".
2. **Login** `priya` (Consumer) → **Go to** My compute → tab **Contract agreements** → panel **Write an agreement**.
   **Do** → **Offer** = the new `twin` offer → **Project** `vision-lab` → hours `2` → keep the example text →
   **Check clauses**. **See** → each sentence green, the checks against the offer.
3. **Do** → add "Please be nice with the GPU." → **Check clauses** → that sentence is red ("nothing is guessed") →
   remove it.
4. **Do** → hours `6` → **Check clauses** → red: "The owner allows at most 4 h per booking" → hours back to `2`.
5. **Do** → in the text change "within 2 hours" to "within 100 hours" → **Check clauses** → red: the clause lets a job
   run 100 h, but the owner allows at most 4 h → change it back to "within 2 hours" → **Check clauses** (all green).
6. **Do** → **Propose to the owner** (the button shows "Sending…" and works once). **See** → panel **Your agreements** →
   one row, "Compiled" (awaiting the owner). Proposing again for the same hours → refused: "Your project already has
   an agreement on this offer for these hours".
7. **Login** `demo-producer` → **Go to** My machines → tab **Offers and agreements** → panel **Your agreements** →
   **Open** on the row → **Accept**. **See** → "Active: the grant is running"; panel **GPU offers** → "Booked: 1 GPU(s) by vision-lab …
   0 of 1 free now".
8. **Login** `ravi` (Operations and research) → **Go to** My compute → tab **Contract agreements** → panel **Write an
   agreement** → same offer, hours `2` → **Check clauses** → red: "already booked in this window (project vision-lab
   until …)". (Before the owner accepts, it says "awaiting the owner": first come, first served.) **Say** → "Two
   people can't hold the same GPU at the same time."
9. **Login** `priya` → **Go to** My compute → tab **Grants and quotas** → panel **Time-bound grants** → the new grant.
   Then tab **Request a GPU** → template → **Next: Size** → **Pool** `twin` → **Next** → project vision-lab → **Next: Review** → **Submit workload** → tab **Workloads** → panel **Workload list** → the job on
   `dgx-a`/`dgx-b`, labelled simulated; open it → **Metering lines** at the agreed price (10-second slices).
10. **See** who pays and who earns → `priya` → My compute → tab **Workloads** → column **Charged**, or open the job → **Credits** "held · charged" (vision-lab
   project credits, per slice; Lab → Credits is the separate classic-exchange wallet); `demo-producer` →
   My machines → tab **My GPUs** → "earned" goes up by the same amount. Nothing is charged for time not run.

**Step 8: research results (3 min)** (`admin`, or any researcher such as `asha`)
1. **Go to** Lab → tab **Four objectives and results** → open an objective → under a number click
   **Reproduce this result** → see **Command**, **Seeds**, **Data** (file and fingerprint).
2. **Go to** Lab → tab **3D digital twin** → **Mode** → **Replay a twin run** → **Twin run** = the first in the list → **Play** → click a GPU → panel
   **Selected GPU** (gold diamond = real GPU). If it says "This run has no replay" (a server restart stops a run in progress),
   start a new one: Lab → tab **Digital twin** → **Simulate** (takes ~5 s), then pick it here.
3. **Go to** Lab → tab **Live collusion watch** → let it run (it is preloaded) → panel **Market controls** →
   **Switch B to competitive** (the alert clears) → **Show a false alarm** → panel **Detectors side by side**.
4. **Go to** Lab → tab **Energy and carbon** → panel **Carbon-aware vs carbon-agnostic, evaluated** → "about 4.65 %
   less CO₂, but deadline misses double; we report both." Optional: panel **Deferral what-if** → **Plan this job**.

**Step 8b: KWOK and the real KAI scheduler (2 min, no typing)**
1. **Login** `admin` → **Go to** Control room → tab **Command console** → panel **KWOK and the KAI scheduler**.
2. **Do** → press **1. Cluster status** → **See** in **Output**: "mode hybrid · kubernetes pools kwok · cluster v1.35…".
3. **Do** → press **2. Run a job on KWOK** → **See**: the job is submitted to pool `kwok`.
4. **Do** → press **3. See it placed** → **See**: the job on `kwok-a:N`. (One is already running: `kwok-kai-demo`.)
5. **Go to** Control room → tab **Workloads** → open the job → panel **Placement and progress** → "Placed on kwok-a:N
   (KAI Scheduler)".
6. Optional → Control room → tab **Cluster builder** → pool `kwok` → scheduler "Kubernetes (KAI Scheduler)".
7. **Say** → "The cluster is real Kubernetes with NVIDIA's KAI scheduler; only the GPU nodes are simulated with KWOK.
   The same pool would run on real GPU nodes."
8. Don't cancel a `kwok` job while it is still waiting in KAI (it can start later without PACT knowing).

**Step 9: classic exchange (optional, 3 min)**
1. **Login** `demo-consumer` (Consumer) → **Go to** Lab → tab **GPU exchange** → panel **Capacity offers** → the
   offer "Lab RTX: open now until …" (it starts at once; dated slots start at 09:00) → **Request quote** → panel **Request quote**: pick the agreement → **Get quote** (maximum charge and expiry)
   → **Confirm reservation** (the maximum is held).
2. **See** → Lab → tab **Bookings** → panel **Booking history** → open the booking → **Shared usage receipt**; tab
   **Job queue** → the job on the real GPU; tab **Credits** → the hold, then the final charge.
3. Seller side → **Login** `demo-producer` → Lab → tab **GPU exchange** → button **Publish capacity** → panel **Publish capacity** → **Publish offer** (where
   classic-exchange slots are published; buyers then see them in **Capacity offers**).
   Earnings → `demo-producer` → Lab → tab **Credits** → panel **Workspace treasury** (classic-exchange charges are paid
   to the producer organisation's treasury; GPU-platform jobs pay the machine owner, on My machines → My GPUs).
   Example: a 10 s image batch at 2.50/GPU-h held 0.07, charged 0.01, released the rest.
4. **Say** → "The booking holds the maximum; only the time used is paid."

## 6. Every tab explained

Each row: what it shows → what to do → what to say. The page's own **How to use this page** box has the same steps.

**After an action, where to look**

| You did | Look here next |
|---|---|
| Published an offer (owner) | Offers and agreements → **GPU offers**; students see it in Contract agreements → **GPU offers** and the **Offer** dropdown |
| Proposed an agreement (student) | Contract agreements → **Your agreements** (student and owner) |
| Accepted it (owner) | **Your agreements** → Active; **GPU offers** → Booked; student's **Grants and quotas → Time-bound grants** |
| Submitted a job | **Workloads → Workload list** → open it: **Placement and progress**, **Live metrics**, **Verification**, **Metering lines** |
| Job charged | Student: **Overview → Credits by project**; owner: **My GPUs** "earned"; admin: **Usage and budgets** |
| Ran private images | Private images → **Image results**; then Workloads for the job |
| Added a person / put them in a project | People and access → **Directory** / **Project membership**; their own login then shows the project |
| Granted GPUs (admin) | **Grants and quotas → Time-bound grants**; Control room queue and **Allocation timeline** |
| Booked on the classic exchange | **Bookings → Booking history** → receipt; **Job queue**; **Credits** (hold, then charge) |
| Published classic-exchange capacity (owner) | **GPU exchange → Publish capacity**; buyers see it on **GPU exchange → Capacity offers** |
| Started GPU lending on a laptop | **Whole fleet** / **GPU fleet** → the machine Ready; **Private images → Choose machines** → "Ready for private files" |

### Top bar

| Item | Means | Do |
|---|---|---|
| **Live: waiting for events** | Live updates are on; new events (job placed, finished, alert) appear here | Nothing ("polling" also works) |
| **Plain English: on** | Shows the explanation boxes | Keep on |
| Search (Ctrl K) | Jump to any page | Type "images", "fleet" |
| **GPU connected** | The classic exchange's GPU runner on Sohan's laptop is reporting | Offline → the server's runner stopped |
| **SQLite** | Database type | Nothing |
| Coin chip | Your classic-exchange wallet | Click → Credits |
| Name chip | Who is signed in | Sign out here |

### My compute (researchers, students, admin)

| Tab | Shows | Do | Say |
|---|---|---|---|
| **Overview** | Running and waiting jobs (with reason), credits per project, spending rate, how long credits last | Read the four numbers → **Request a GPU** | "Everything a student needs on one page." |
| **Cluster and slicing** | One batch split over several workers; one GPU shared in slices | Pick project → **Preview** → read row ranges and holds → submit | "Split one job over machines, or share one GPU between small jobs." |
| **Private images** | Classify your own pictures on machines you name | Sample drawings or upload → tick machine → consent → **Run** → read → **Delete images** | "Pictures only go to the machine you name." |
| **Request a GPU** | 4 steps: what, how much, how long, which project; live quote | Template → share → project → pool (real `campus` or simulated `twin`) → time → read quote → submit | "Honest before you commit." |
| **Workloads** | Every job: status, GPU, progress, charge, real/simulated | Open a job → progress, heat and pacing, live chart, logs, verification, metering | "Where it ran, proof it was real, billing slices." |
| **Grants and quotas** | Guaranteed GPU per project; time-bound grants | Read the tree; admin approves grants | "Quota guaranteed; borrowing above it." |
| **Contract agreements** | English terms → checkable clauses against an owner's offer | Check clauses → green/red → propose | "Each sentence becomes a rule that is checked." |

### My machines (GPU owners, admin)

| Tab | Shows | Do | Say |
|---|---|---|---|
| **My GPUs** | Your machines: online, load, temperature, power, trust, jobs, earnings | Point at temperature and trust | "The owner sees and controls their GPU." |
| **Whole fleet** | Every GPU, real and simulated | Find the real ones | "Real vs simulated, always labelled." |
| **Offers and agreements** | Your price offers (pool is pre-selected from your machines) | Pick a pool (real or simulated) → terms with rules → publish → read "Booked … free now" | "Owners set the price and the rules; one booking per GPU at a time." |

### Control room (admin, operator, auditor)

| Tab | Shows | Do | Say |
|---|---|---|---|
| **Control room** | Whole platform: GPU tiles, queue with reasons, alerts, budgets at risk | Scan the top numbers → click a busy (coloured) tile in **Fleet map** | "Every GPU and every waiting job, with the reason." |
| **Allocation timeline** | Who has which GPU when | Pick 24 h → hover a bar | "The red line is now." |
| **GPU fleet** | Live state of every GPU | Check real nodes are Ready | "Trust = verification record; Perf = speed vs RTX 3060." |
| **Cluster builder** | Pools, sharing modes, project quotas | Read a preview; don't apply in the demo | "Before/after shown; all or nothing." |
| **Alerts and health** | Health checks: heartbeat, temperature, errors, throttling | Read Problems (HARD = confirmed) | "A monitor for the GPUs." |
| **Incidents** | Problems a person must decide | Open → evidence → allowed actions | "A person decides; recorded." |
| **Scheduler internals** | How GPUs are split, with arithmetic | **Next action** → read "Why" | "A reason for every decision." |
| **Quotas and grants** | Same as Grants and quotas | | |
| **GPU reputation** | Trust and re-check rate per GPU | Move the cheat rate | "Cheaters get checked more often." |
| **Usage and budgets** | Hours allocated vs busy vs verified, energy, charges, disputes | Pick a period | "Only verified time is charged." |
| **People and access** | Accounts, roles, status; add people; project membership | Show the list | "Only the admin manages people." |
| **Team and invitations** | Invitation codes for the classic exchange | Usually skip | |

### Lab (research pages: admin, researchers, reviewers, auditors; exchange pages: its participants)

| Tab | Shows | Do | Say |
|---|---|---|---|
| **Lab home** | How the research parts fit | Read it | |
| **Four objectives and results** | Fair scheduling, rules checked, billing verified, misuse detected: how, live link, numbers, limits | Open one → **Reproduce this result** | "Every number says where it comes from." |
| **Demo walkthrough** | One request through placement, verification, a bill; image explained on the processor | Change accepted/refunded rows → watch the charge | "Only accepted work is billed." |
| **Checks and studies** | Rule and check decisions; research question progress | Type a rule → see what was understood | |
| **Digital twin** (admin) | Simulator on a real Alibaba cluster trace | Run → read the table | "Test a policy before using it." |
| **3D digital twin** | Fleet as racks; replay of a simulated run | Replay → Play → click a GPU | "Colour = state, height = use, gold = real." |
| **Integrity** (admin) | Abuse checks: hoarding, self-payment, credit rings, sybil GPUs | Open a finding | "Findings go to a person." |
| **Energy and carbon** | CO₂ per job; waiting for cleaner hours | Read the timeline; try the what-if | "4.65 % less CO₂, more missed deadlines." |
| **Why these simulated numbers** | Each simulated number, its model, how well it predicts a real GPU | Read the validation table | "Errors shown, including the bad ones." |
| **Campus overview / Policy studio / Audit lab / Simulation lab / Study results** | Automata research: English rules → checking machines; pricing bots learned and tested | Policy studio → **Compile policy**; Audit lab → **Learn and check** | "We judge bots by their strategy, not by high prices." |
| **Live collusion watch** | Two scripted colluding sellers caught live | Switch B to competitive; Show a false alarm | "The pair is scripted." |
| **Research Lab / Data sources** | Experiments on real cluster demand; datasets with fingerprints | Data sources → SHA-256 | "Real data, fingerprinted." |
| **Explainable AI** | Step-by-step guides of how decisions are made | Pick a guide → click through | |
| **Exchange overview, GPU exchange, Bookings, Job queue, Agreements, Compute capacity, Credits, Team** | The classic exchange | See step 9 | "Hold the maximum, pay for the time used." |
| **Learn** | Guides per role and a dictionary | Open your role's guide | |

## 7. Admin command line (CLI), in the website

- **Where** → **Login** `admin` → Control room → tab **Command console**. Administrators only.
- **Do** → click a quick command (for example `fleet`), or type one in **Command** → **Run** → read **Output**.
- Every command → panel **All commands** (click one, fill in the words in CAPITALS, **Run**). **Help for it** shows a
  command's options.
- Refused here (use a terminal for these): `login`, `logout`, `top`, `monitor`, `logs -f`, `--server`.
- It runs on the server as you, with a 15-minute token that is revoked straight after. The audit chain records each
  command.
- Same commands in PowerShell, if ever needed: `.\scripts\pact.ps1 login --server http://127.0.0.1:8767 -u admin`,
  then `.\scripts\pact.ps1 fleet`.

| Command | Does |
|---|---|
| `whoami`, `projects` | Who you are; each project's quota, credits, hours left |
| `fleet`, `k8s` | Every GPU's state; Kubernetes / KWOK status |
| `jobs --all`, `job ID`, `logs ID` | Jobs, one job, its log |
| `submit TEMPLATE --project P --hours H` | Submit, e.g. `submit llm-inference --project rtx-lab --hours 1` |
| `verify ID` | Re-checks a job's signed receipts on the server |
| `verify node NODE` | Sends a timed proof-of-GPU challenge now |
| `credits PROJECT`, `usage --days 1` | Credit history; usage per project |
| `users list`, `audit --verify` | Accounts; checks the tamper-evident audit chain |
| `integrity --days 1` | Abuse checks |

- Demo moment → Command console → `fleet` → `verify <job id>` on the RTX 4050 job → "scriptable, and the receipts are
  re-checked here, not trusted."

## 8. Numbers to quote, honestly

All 62 published numbers point to a source file whose fingerprint matches: 4 measured on a real GPU, 6 calibrated,
8 modelled, 44 simulated. Say which kind each is.

| Claim | Value | Kind |
|---|---|---|
| Fake work paid for, without → with verification | 29.8 % → 0.3 % | simulated, 5 seeds |
| Inference wait when borrowed GPUs are taken back | about −45 % (not −71 %) | simulated, 10 seeds |
| Fairness across projects (Jain index) | 0.98 to 1.00 | simulated, real KAI scheduler on simulated GPUs |
| Carbon-aware scheduling | 4.65 % less CO₂, deadline misses 5.8 % → 12.3 % | simulated, 20 seeds |
| Collusion detection F1 | 0.91 automaton motif, 0 false alarms (markup test 0.63) | simulated, scripted collusion |
| GTX 1650 GEMM throughput and power | 0.287 TFLOPS, 23 W | measured, 3 runs |
| Sample images on the RTX 4050 | 4 images in about 20 s, peak 41 °C | measured, 18 Dec |

"Is this real?" → the GPUs, jobs, temperatures, verification and credits are real; the large-cluster results are
simulations, labelled as such, checked against real runs.

## 9. Methodology and novelty (if asked)

**What was built**
- React + TypeScript website → FastAPI server → SQL database (SQLite here, PostgreSQL in the cloud).
- A **node agent** on each GPU laptop → connects out over HTTPS → reports readings every second → runs only built-in
  job types → signs its results.
- **Scheduler** → quotas per project, borrowing idle GPUs, taking them back, priorities (compared with the real KAI
  scheduler on Kubernetes).
- **Verification** → signed receipts, timed GPU challenges (a processor cannot answer in time), power physics,
  workload fingerprints, process checks.
- **Credits** → append-only ledger: hold the maximum → charge verified 10-second slices → pay the owner.
- **Rules** → English sentences → typed clauses or temporal-logic automata; vague sentences are rejected, not guessed.

**Research**
- Rules → LTLf temporal logic → automata that check events.
- Pricing bots → learned as state machines (L\*, RPNI, IOAlergia) → probed with a price cut → collusion is the
  punish-then-return pattern, not just high prices.
- Digital twin → replays a real Alibaba GPU-cluster trace → compared with the real KAI scheduler.

**What is new**
1. One loop: English rule → automaton; pricing bot → learned automaton; together → predicted rule breaks → confirmed.
2. Collusion found by structure, not by price level → fewer false alarms on honest high prices.
3. Applied to a working system with real GPUs, real verification, real billing, and honest labels on what is simulated.

**Not claimed** → real money, proof of collusion in a real market, running arbitrary student code.

## 10. If something goes wrong

| Problem | Do |
|---|---|
| A GPU says "The owner has not switched on private file jobs" | That owner isn't lending → use `Lab RTX`, or ask them to start their agent |
| Sohan's GPU takes no jobs after a restart | The limit wasn't set → stop → set the two settings → start (section 1) |
| "Owner thermal stop" | The card got too hot → the safety feature worked → show it as such |
| Late challenge while hot → "inconclusive" | Not cheating; checked again later |
| Pool `kwok` jobs stay waiting | Docker Desktop on? Server started with `KUBECONFIG` set (section 1)? `.\scripts\pact.ps1 k8s` shows the last error |
| Simulated GPUs look idle | Nothing is running on them → Request a GPU, Pool `twin`, or check the two long demo jobs on Workloads |
| "Already booked in this window" | Another booking holds the offer's GPUs → pick a later start or fewer GPUs |
| A dropdown is empty | You are probably signed in with a role that has no project → the page says which login to use |
| "This page is not part of the … role" | Use the menu; sign in with the right login |
| Login refused | The password is wrong (copy it from `PASSWORDS.md`; no spaces). 5 wrong passwords lock the account for a while → admin unlocks on People and access. The Workspace choice no longer matters |
| Site down | `reports/sohan/2026-12-18/brief.html` and `cpu-demo.html` → recorded results |
| Not enough credits | admin → Usage and budgets / Credits → grant credits |

---

## 11. Appendix: three-laptop setup, backup and sign-off (from the former DEMO_MASTER_GUIDE.md; not needed for the demo itself)

Every presenter uses the same checkout and their own local state. A shared host is optional for the local examination. Never project a credential file, a private address or an enrollment screen.

### Install once on each Windows laptop

1. Install Python 3.12 with the py launcher and Node 24 with npm. Use a short writable checkout path. Keep the repository root, reports, paper/data and PACT-Compute-data-preflight together.
2. Double-click **pact-demo.cmd** and choose **8** with connectivity available. This installs locked dependencies in the demo environment and builds the browser assets. Repeat after dependency or frontend changes. No paid model key is needed.
3. Run option **5** to check tooling, driver visibility, memory and temperature. Tailscale is required only for shared access. Docker and Kubernetes are optional for archived replays.
4. Rehearse **1** and **4** before disconnecting. A fresh seed can take several minutes. Keep the terminal open during setup. The sign-in screen opens when initialization finishes. Subsequent starts reuse the database. Open a separate browser profile for each simultaneous localhost session because cookies can span ports.

5. After starting each of **1** and **4**, open the launcher again and select **9**. Enter `independent` or `replay`. It checks the registered loopback process, five local sign-ins, workloads, rules, agreements, research entries, archived series, simulated slicing and the balanced example journal. Save only the final JSON line with the presenter and commit in your rehearsal notes. A failure requires checking the active profile, assets and seeded accounts. Never use a shared password to repair a local profile. This check does not certify UI navigation, physical execution, migration or a disconnected network.

| Choice | Purpose | Loopback port | State under pact-compute/.local |
|---|---|---:|---|
| 1 | Independent classroom platform | 8771 | independent |
| 2 | Start a separate host for a shared classroom cluster | 8772 | shared |
| 3 | Open the designated private server in the browser | Host HTTPS | No local server |
| 4 | Offline console with recordings and simulation | 8773 | replay |
| 5 | Diagnose dependencies and GPU | — | Read only |
| 6 | Stop the selected profile | — | Preserved |
| 7 | Stop and archive independent or replay | — | Timestamped sibling directory |
| 8 | Prepare for offline use | — | Local environment and web build |

The existing run-demo.cmd still owns the legacy faculty-demo profile on 8767. Never use that profile to reset a practice run. Do not share a checkout or generated databases between presenters. Open the selected private profile directory through Explorer. Admin uses the admin_password field of local-credentials.json. The exchange accounts use market-credentials.json. Platform students use platform-credentials.json. These are generated locally. Never commit, display or send these files.

### Real offline inference for every presenter

Option 8 also prepares checksum-verified MobileNetV2 weights in the current Windows user's Torch cache. Look for “MobileNetV2 CPU ready”. Sign in to an independent or replay profile, select Demo walkthrough and run Classify sample clock. Inspect the heatmap, try a permitted image and clear it. This uses the CPU on the server. The private GPU workflow still requires separate authorization. [Presenter notes](EVALUATION.md) cover the timing, explanation and limitations.

For an automated local check, run both isolated profiles, install the frontend development dependencies and use Microsoft Edge. From pact-compute/frontend run `node check-cpu.mjs`. This signs in with the five local identities in an isolated browser, blocks requests to other origins, runs a sample and exercises file upload. It prints only measurements for generated drawings. It does not contact the shared host.

### Independent walkthrough

1. Start option 1. Press Enter at the temperature prompt for simulated practice. With owner clearance and exclusive use, a supported RTX owner may enter their agreed stop temperature. Stop the other agent for this GPU after draining its leases first. A shared worker and native runner cannot safely reserve the same device independently.
2. Sign in as admin. In Control, inspect the two simulated machines and twelve GPU slots. Open Scheduler internals and explain a quota, queued request and placement filter. In Cluster builder use simulated capacity only. In Compute request a half GPU from the twin pool, then compare a whole request. A fractional reservation cannot demonstrate physical memory isolation or MIG.
3. Open Contract agreements and inspect the seeded one-GPU proposal, price ceiling and terms. As priya use vision-lab and Request a GPU to preview a small job. Check maximum hold, placement and cancellation. The v2 embeddings benchmark generates synthetic input. Use the exchange for real files.
4. In separate sessions use demo-producer to inspect Capacity, demo-consumer to open the exchange and demo-reviewer to inspect the buyer workspace. Use an approved policy and one small public sample first. Check the runner is ready before confirming a real job. Check artifact rows and model identity after completion. A simulation cannot produce evidence of physical inference.
5. The native path needs the NVIDIA driver, compatible runtime and verified MobileNetV3 weights. Perform initial model preparation online with clearance, then retain the profile torch cache. Option 8 prepares MobileNetV2 for CPU use only. Native MobileNetV3 weights remain separate. If setup fails, simulation remains available. Never stress hardware for a demonstration.
6. In Lab use Policy studio to change one threshold and follow the refusal. Open Live collusion watch with synthetic participants and compare competition and a demand shock before interpreting a flag. Show GPU reputation, prior and posterior. A flag requires review.
7. Show Four objectives and results, the source checksums, replay player and field report. Open Digital twin and 3D digital twin for the same simulated run. Use the table when WebGL is unavailable.

### Shared three-device procedure

Use option 3 for the existing server. Type the private HTTPS origin directly and authenticate with your own authorized web account. Confirm the RTX Lab project, campus pool, remaining balance and limit in the UI. The initial project has 10 credits and a two-GPU concurrency limit. Three connected nodes do not authorize three concurrent GPU jobs. Never use the host's admin token.

| Worker | Operating boundary |
|---|---|
| Sohan, 4050 | Ask Sohan before every run for approval and a stop temperature. Verify both guards first |
| Sashank, 3060 | Prior 87 C event. Owner clearance and local protection required |
| Nithesh, 1650 | Prior 86 C and throttling. Monitor only. No GPU execution |

Use a matching reviewed revision on host and workers. Keep each existing PACT_AGENT_HOME and node key. Check no other agent or native runner controls the parent. For a cleared worker only, in its existing PowerShell environment from pact-compute run

~~~powershell
$env:PACT_OWNER_TEMP_C = Read-Host 'Owner-approved stop temperature in C'
.\scripts\pact-agent.ps1 run --interval 1
~~~

Verify heartbeat, temperature freshness, throttle flags, clock offset, free storage, model cache and available VRAM. Inspect alerts in the host browser. A stale reading, thermal warning, reclaim or missing sensor requires immediate cancellation. Keep a person at the worker. The local guard covers workload processes, not an already running challenge. Its physical stop latency needs validation. Do not run unattended. Use a single pinned short probe before considering paired work. Confirm job ID, physical placement, distinct parent, fence, signed receipt, terminal status, charge and hold release. Separate bookings do not establish synchronous training. Do not claim five-device overlap from three machines.

#### Reconcile a sandbox close

After upgrading the isolated demo, submit a 12-row simulated embedding batch with one worker. As admin, open its successful job and expand Work journal sandbox. Record the close once and refund the first five rows. Reload and check 70,000 millicents net, 56,000 for the producer and 14,000 for the platform. The journal assumes all synthetic rows succeed. It is separate from the actual time tariff. Refund targets are cumulative. Repeating a target cannot add another credit. Check the original statement and each signed amount in the sandbox. A digest detects accidental changes but does not authenticate the parties.

PostgreSQL deployment requires the host to back up and migrate through 0014 before starting this revision. Downgrade to 0010 refuses to discard existing journal rows. Never perform that rehearsal on the hub.

#### Show the checks and studies

Open Lab, then Checks and studies. Open RQ1 to RQ5 and read the "Still missing" line aloud with each answer. In Try a rule, the sentence "Students should be nice" must come back as not supported. Every number on this page is simulated, modelled or archived.

#### Private images

Open My compute, then Private images. Choose Use sample drawings. Each machine shows why it can or cannot take the images. Without a cleared machine whose owner has opted in, the rows stay Not done, and that is the correct result. Delete the images at the end.

#### Split a batch

Open My compute, choose Cluster and slicing, select Vision lab and expand Distribute a synthetic embedding batch. Reopen the whole batch from any shard in Batch activity. Compare the OpenB snapshots and recorded timelines below the builder. Preview 16 rows on two simulated workers in twin. Check the row ranges, holds and pending reasons before submitting. Follow each link for progress, verification and the posted charge. Use one worker to rehearse half-share placement on the fractional simulated machine. Only capacity is simulated. Reservations use the selected demo wallet.

The platform agent starts in monitor-only mode on the 1650, or on the 3060 and 4050 without an approved temperature limit. A missing throttle reading can also prevent activation. Inspect the driver and restart only after owner review. Never run standalone benchmarks during a demo.

Open Simulated time sharing on one GPU. Compare 100, 250 and 500 ms under both weight settings. With a 100 ms target a 170 ms row must run 70 ms past its target. The next choice uses cumulative service divided by weight. Check that service plus switches and idle time equals 10,000 ms. These durations are illustrative. They have no billing effect.

For physical synthetic batches each cleared owner must explicitly set $env:PACT_ALLOW_EMBEDDING_GROUPS = '1' in the same guarded worker shell before startup. Opt in only after a local stop drill. Each machine must report a unique GPU, whole mode, fresh heartbeat and temperature, no throttling, and free VRAM including reserve. A 1650 is excluded. Select physical and the correct pool, then inspect every selected owner. There is no fallback to simulation. With this opt-in the worker forwards generated embedding outputs to the hub. Each physical batch shard requests an independent replay. Use two eligible guarded workers at minimum to obtain verified files. An administrator or the submitting user can open a shard and download the assembled NumPy array from the batch panel after matching full-file commitments. Different file digests require review even when summaries agree. A missing or malformed output blocks delivery. The controller waits up to 30 seconds for all original workers to obtain placements and signal readiness on their current attempt. Both workers must poll within five seconds of release and receive their start commands within eight seconds. Actual execution starts may differ between machines. Check the BatchReady events and measured timestamps separately. This test uses generated data with seeded weights. It cannot classify uploaded files or establish synchronized training.

#### Designate a different host

Option 2 starts a separate SQLite classroom server on loopback and detects the host's private origin. It does not publish anything itself. On a designated fresh host only, check tailscale serve status for an existing upstream. When clear, use tailscale serve --bg 8772 and confirm private Serve, the intended upstream and Funnel disabled. Do not redirect an existing host during service. Create individual member accounts, a funded project and scoped memberships through People and access. Never seed over a production database.

For migration, freeze admissions, drain all jobs and pending bookings, reconcile holds and record last fences. Stop agents and the old controller before snapshotting. Follow [backup and restore](BACKUP_RESTORE.md) for the original backend. A PostgreSQL deployment stays PostgreSQL and uses its deployment procedure, not a fresh SQLite seed. For classroom SQLite, stop option 6 and transfer the entire encrypted shared profile to a fresh host with identical code, excluding processes.json. Never transfer owner agent homes. Keep the old host offline. Verify hashes, migrations, artifact access and the node public keys before enabling dispatch. Preserve the private endpoint when possible. If the origin changes, owners must verify the destination with the host and update only the server field in their stopped agent's private config, retaining their original key and token. Never re-enroll to work around a failed restore. Confirm one heartbeat per original node and no duplicate execution. If the restored host accepted work, reconcile its newer state before any rollback. Otherwise stop it, restore the original upstream and restart only the former host.

### Offline backup and emergency recovery

Start option 4 without internet. It uses a separate local database, simulated capacity and recorded GB data. Under Lab → Four objectives and results, select a measured historical NVML trace or an archived KAI schedule on simulated GPU capacity. Play, pause and seek by record. The elapsed time is the archived timestamp. Playback speed does not indicate sampling frequency. Missing values stay unavailable. No new physical GPU job is needed. Keep the static physical-study.html file in the frontend folder as a last-resort dated report.

If startup fails, check the selected profile's api.log and worker.log privately. Port occupied means inspect the owner first. Use option 6 for the correct profile. Avoid killing unrelated Python processes. For a broken practice seed, option 7 archives the stopped folder before a clean launch. To restore, stop the profile and move the newer folder aside before restoring the archived name. Preserve the thermal-stop marker until the owner has inspected the device and authorized reuse. Do not use reset to bypass the stop. If the network fails during a job, confirm process exit locally and reconcile the old lease before retrying.

### Billing and verification viva

A hold reduces available credits. The existing meter accumulates ten-second windows in millicents and posts whole cents per workload. In the field report compare rows 15 and 16. A 231-millicent window can contribute zero posted cents. A shared process weakens attribution. Never call a zero activity field proof of cheating. Compare the job's actual journal against the verified windows and release. Never add an experimental unit quote to the posted time bill.

| Layer | What to show | Limitation |
|---|---|---|
| L1 | Hardware passport against catalogue | A hot device may need a retest |
| L2 | Timed challenge, deadline and response | Covers a particular time |
| L3 | Power, clocks and process attribution | Shared activity can be ambiguous |
| L4 | Workload fingerprint and model coverage | Missing or unfamiliar profiles can be inconclusive |
| L5 | Hash chain, workload, fence and signature | Authentic progress can be zero |
| L6 | Independent replay with matched inputs and count | An unmatched prefix cannot prove the full batch |

| Presentation question | Evidence to open | What remains uncertain |
|---|---|---|
| RQ1 verification cost | Verifier cases and physical controls | Field error rates and per-unit overhead |
| RQ2 cost of rules | Policy studio and counterexample | Paired eligible wait penalty |
| RQ3 coordinated pricing | Active and passive audit | Group-level false alarms under common shocks |
| RQ4 emissions | Carbon scenarios, delays and missed deadlines | Recorded GB factors cannot measure Indian campus emissions |
| RQ5 twin fidelity | S2, calibration and 3D timeline | Scheduler agreement cannot prove GPU physics |

**Why can allocation be high while a GPU is idle?** Allocation records a reservation. Utilization requires activity measurements.

**Can two simulations prove a physical speedup?** No. Compare matched physical runs with owner consent, complete timing and verified output.

**What is the SDG 9 contribution?** Track access to shared research infrastructure, useful output per measured kWh and reproducible projects. Avoid procurement or emissions claims without a measured counterfactual.

### Required independent signoff

Each person records commit, UTC range, OS, browser, role checks, local start/restart, offline rehearsal, accessible keyboard walkthrough, slicing, replay, journal reconciliation, hosting rehearsal and any authorized inference evidence. Mark unavailable hardware pending. Keep private data out of the report.

| Presenter | Full local walkthrough | Offline | Host migration | Physical validation |
|---|---|---|---|---|
| Sashank | Pending | Pending | Pending | Pending clearance |
| Nithesh | Pending | Pending | Pending | Monitoring only |
| Sohan | Pending | Pending | Pending | Pending guarded run |

### T20 timing review

Keep the separate three-device and five-device runs blocked. The current project has a two-GPU limit. A six-second compute smoke probe cannot establish ten seconds of common service. A new duration, thermal checks, sufficient project capacity, independently cleared owners and provenance-checked evidence are prerequisites. The existing administrative helper requires explicit agent opt-in via PACT_ALLOW_RESEARCH_MIX and a temperature limit. It checks aggregate affordability and requests cancellation of known jobs after partial submission. A lost response can still leave an unknown job. Inspect leases and held balances before any retry. Use only the authorized web interface for shared experiments.

From pact-compute, run `python scripts/check_t20.py PRIVATE_REDACTED_RECORD.json` offline. The top-level jobs array must contain three or five jobs. Each needs a distinct pseudonymous parent, job and lease, a unique role (compute, memory, training, inference or idle), provenance, status, chain_valid, telemetry_complete, cancelled, start_ms, end_ms, uncertainty_ms, progress, charged_mc and windows. Use nonnegative integer times in a common UTC reference frame. Each window contains start_ms, end_ms, a unique receipt pseudonym and status. Keep raw evidence private. See tests/test_mixed_protocol.py for synthetic schema fixtures.

The checker requires contiguous verified ten-second windows, subtracts each clock uncertainty from its usable end and adds it to the start. It reports the conservative common span, sum of reported charges and input hash. An exit code of zero establishes the timing condition on supplied records only. It cannot authenticate input attestations, certify hardware or validate the bill independently.
