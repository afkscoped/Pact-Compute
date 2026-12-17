# PACT-Compute demo, 18 December 2026: what to do and show

The short version. **Every tab explained, the two credit pots and the admin command line: [DEMO_TABS.md](DEMO_TABS.md).** Every tab, the methodology and start-up details are in [DEMO_GUIDE.md](DEMO_GUIDE.md) and
[DEMO_CHEATSHEET.md](DEMO_CHEATSHEET.md). A simple script for showing the project to the teacher. About 15 to 20 minutes. Checked end to end at about 3:45 IST on
the shared server (port 8767, commit `369f323` plus this guide).

## Before you start (5 minutes)

1. **Your laptop**: plugged in, Tailscale connected, the shared server running. If you restart it, set the GPU limit first,
   in the same PowerShell window, from `pact-compute`:

   ```powershell
   $env:PACT_OWNER_TEMP_C = '75'; $env:PACT_ALLOW_PRIVATE_FILES = '1'
   ```

   ```powershell
   .\.venv\Scripts\python.exe scripts\demo.py --no-browser
   ```

2. **Open the site**: `http://127.0.0.1:8767` on your laptop, or `https://sohlappy77.taila1eba6.ts.net` on any team
   laptop. Use a separate browser profile or private window for each login, so you can switch quickly.
3. **Passwords**: double-click `demo-accounts.cmd` (never on the projector), or open the files in
   `pact-compute/.local/faculty-demo/` privately. Never paste them in a chat.

   | File | Logins |
   |---|---|
   | `local-credentials.json` (`admin_password`) | `admin` |
   | `platform-credentials.json` | `asha`, `ravi`, `meera` (researchers), `priya` (consumer) |
   | `market-credentials.json` | `demo-producer`, `demo-consumer`, `demo-consumer-2`, `demo-reviewer`, `demo-reviewer-2` |
   | `team-credentials.json` | `sashank`, `nithesh` (researchers in RTX Lab; temporary passwords, send each privately) |

4. **On the sign-in page** pick the matching workspace: **Operations and research** for `admin`, researchers and
   reviewers; **Producer** for `demo-producer`; **Consumer** for `demo-consumer` and `priya`.
5. **Every page has a help button.** It explains the page in plain words, what each number means and where it comes
   from. Open it whenever the teacher asks "what is this?".

## Who is who: the logins

Each login shows a different side of the same platform. Use a separate browser window (or a private window) per login.

| Login | Role | Sign-in workspace | What they see and do | Show it for |
|---|---|---|---|---|
| `admin` | Administrator | Operations and research | Everything: fleet, people, credits, rules, results | Running the platform, adding people |
| `sashank`, `nithesh` | Researcher, RTX Lab | Operations and research | Request GPUs, upload images, follow their own jobs; no People page | A real student using real GPUs |
| `asha`, `meera` | Researcher, Vision lab | Operations and research | Their lab's jobs, grants and credits only | Projects are kept apart |
| `ravi` | Researcher, NLP lab | Operations and research | A different lab's view | Same, second lab |
| `priya` | Student (consumer), Vision lab | Consumer | Requests GPUs and proposes contract agreements | A student with credits but no GPU |
| `demo-producer` | GPU owner | Producer | Their GPUs, offers and earnings | Lending a GPU and being paid |
| `demo-consumer`, `demo-consumer-2` | Buyers | Consumer | The GPU exchange: book capacity, see bookings and credits | Two people wanting the same slot |
| `demo-reviewer`, `demo-reviewer-2` | Faculty or TA reviewer | Operations and research | Approve agreements, check verification | Oversight |

A quick way to show the roles: log in as `asha` and open **My compute**, then as `ravi`. Each sees only their own lab.
Then log in as `admin`: they see both, plus **People and access**.

## Running the demo from Sashank's or Nithesh's laptop

The website always runs on Sohan's laptop. The others only need a browser and Tailscale.

1. Sohan's laptop: on, plugged in, server running, Tailscale connected. Leave it alone during the demo.
2. On the presenting laptop: connect Tailscale (same account as the team), then open
   `https://sohlappy77.taila1eba6.ts.net`.
3. Sign in with **your own** login (`sashank` or `nithesh`, workspace **Operations and research**). The first time,
   change the temporary password. Don't use the admin login on another laptop; if an admin step is needed, Sohan does it
   on his laptop or signs in himself.
4. Follow the same steps below. Everything happens on Sohan's server, so the results are the same from any laptop.
5. **To run work on your own GPU** (only if you want to lend it), start your agent in lending mode on that laptop before
   the demo:
   - Sashank, from `pact-compute`: `$env:PACT_OWNER_TEMP_C = '75'; $env:PACT_ALLOW_PRIVATE_FILES = '1'`, then
     `.\scripts\pact-agent.ps1 run --interval 1`.
   - Nithesh (GTX 1650), from `pact-compute`: `$env:PACT_OWNER_TEMP_C = '70'; $env:PACT_ALLOW_GTX1650 = '1'; $env:PACT_ALLOW_PRIVATE_FILES = '1'`,
     then `.\scripts\pact-agent.ps1 run --interval 1`. The limit must be 70 °C or lower, or the card stays monitor-only.
     Jobs slow down from 60 °C (smaller batches, pauses), wait to cool from 67 °C, and stop at 70 °C.
   - On **Private images**, your machine should then say "Ready for private files". Run the sample drawings first and
     watch the temperature on the job page (**Heat and pacing**).
6. If Tailscale or Sohan's laptop fails, open `reports/sohan/2026-12-18/brief.html` from your own copy of the repository.

## The story in one sentence

Students and labs have GPUs that sit idle while others have none. PACT lets them lend and borrow GPUs safely: a fair
scheduler shares them, every job is checked so nobody is paid for fake work, credits are charged and paid exactly, and
the owner's laptop is protected from overheating.

## The demo, step by step

### 1. The problem and the real fleet (admin, 3 minutes)

Log in as `admin`.
- **Control room**: the GPUs online now. Point at the three real laptops: your RTX 4050 (`Lab RTX`), Sashank's RTX 3060
  and Nithesh's GTX 1650. Show the live temperature and memory.
- **GPU fleet**: real machines are labelled real; the larger fleet is simulated, and the label says so.
- Say: "Three real laptops are connected over a private network; the rest is simulation, clearly labelled."

### 2. A real job on a real GPU (researcher, 4 minutes)

Log in as `sashank` or `nithesh` (or ask them to log in on their own laptop).
- **My compute → Private images → Use sample drawings**, then choose `Lab RTX (real GPU)`, tick consent and run.
  It finishes in about 20 seconds. Show the results: each picture's label, which machine ran it, and that the
  duplicate drawing was spotted.
- Then upload one of your own photos (phone photos are shrunk automatically) and run it the same way.
- Open the job under **Workloads**: logs, temperature during the run, the verification result and the charge.
- Say: "The owner set a 75 °C stop. If the card gets that hot, the job stops by itself." On the job page,
  **Heat and pacing** shows the temperature, the batch size and whether the job is running normally, pacing itself or
  cooling down.
- Only use Sashank's or Nithesh's GPU if they have switched on lending (their handoff explains how) and are watching.

### 3. Who can do what (2 minutes)

- As a researcher, **People and access** is not in the menu. As `admin` it is: show **Add a person** and
  **Project membership**. Say: "Each person has their own login and role; only the admin manages people."
- If asked, create a test person to show it works, then suspend it.

### 4. Fair sharing and the scheduler (admin or researcher, 3 minutes)

- **Request a GPU**: preview a request; the page says which GPU would be chosen and why.
- **Scheduler internals** and **Quotas and grants**: how GPUs are shared between projects, and when borrowed GPUs are
  taken back.
- **Cluster and slicing**: one card shared between several small jobs.

### 5. Credits: who pays and who earns (3 minutes)

- As `admin`, **Usage and budgets**: each project's credits, what was spent and on what.
- Credits follow the work actually done: each job is metered in 10-second slices of real run time, priced by the GPU's
  speed and the job type, and **only slices with verified evidence are charged**; the rest goes to a dispute. Example:
  a 91-minute simulated training job was charged for 580 seconds, because only those were verified. Giving a project
  credits (a grant) is separate from charging for work.
- Rule: **1 credit = 1 hour of an RTX 3060 laptop GPU**. A 20-second job costs about 0.005 credits, which shows as 0;
  longer jobs show a real charge.
- Every charge is paired with an equal payout to the GPU's owner, so the totals always balance. (Checked: all 8 wallets
  match their ledger exactly, 228 charges and 228 payouts.)
- Log in as `demo-producer` (Producer workspace): what their GPU earned. As `demo-consumer` (Consumer workspace):
  **GPU exchange**, book capacity and see it on **Bookings** and **Credits**.

### 6. Trust: catching cheaters (2 minutes)

- `demo-reviewer` or `admin`: **GPU reputation** and **Integrity**: each GPU's verification record.
- **Live collusion watch**: a scripted pair of colluding sellers is detected. Say clearly that the pair is scripted.

### 7. Research results (3 minutes)

- **Lab → Four objectives and results**: every number shows where it comes from and whether it was measured, simulated,
  modelled or calibrated.
- **3D digital twin**: replay of the simulated cluster.
- **Energy and carbon**, and **Why these simulated numbers**: how the simulation was checked against real GPUs.

## Numbers to quote, honestly

All 62 published numbers point to a source file whose fingerprint matches. 4 are measured on a real GPU, 6 calibrated,
8 modelled, 44 simulated. Say which kind each is.

| Claim | Value | Kind |
|---|---|---|
| Fake work paid for, without and with verification | 29.8 % → 0.3 % | simulated, 5 seeds |
| Inference wait when borrowed GPUs are taken back | about −45 % (not −71 %) | simulated, 10 seeds |
| Fairness across projects (Jain index) | 0.98 to 1.00 | simulated, real KAI scheduler on simulated GPUs |
| Carbon-aware scheduling | 4.65 % less CO₂, but deadline misses rise from 5.8 % to 12.3 % | simulated, 20 seeds |
| Collusion detection F1 | 0.90 (impulse response) | simulated, scripted collusion |
| GTX 1650 GEMM throughput and power | 0.287 TFLOPS, 23 W | measured, 3 runs |
| Sample images on the RTX 4050 | 4 images in 19 s, peak 41 °C | measured, 18 Dec |

Don't call simulated numbers "real". If asked "is this real?": the GPUs, jobs, temperatures, verification and credits
are real; the large-cluster results are simulations, labelled as such, and the simulator was checked against real runs.

## If something goes wrong

| Problem | Do this |
|---|---|
| A GPU says "The owner has not switched on private file jobs" | That owner hasn't lent it. Use `Lab RTX`, or ask them to start lending. |
| Your own GPU takes no jobs after a restart | The limit wasn't set. Stop the server, set the two settings above, start it again. |
| A GPU is slow to answer a verification challenge while hot | Shown as **inconclusive**, not cheating: a GPU slowing itself down to stay cool is not fraud. It is checked again later. |
| A job stops with "Owner thermal stop" | The card got too hot. That is the safety feature working; show it as such. |
| The site is down | Open `reports/sohan/2026-12-18/brief.html` and `cpu-demo.html` by double-clicking; say they are recorded results. |
| A login is refused | Check the workspace chosen on the sign-in page. Five wrong passwords lock the account; the admin can unlock it under People and access. |
