# PACT Compute · implementation and evidence plan

## Mandatory three-laptop demo gate

Every subsequent handoff must carry this gate forward. Sashank, Nithesh and Sohan each run pact-demo.cmd independently. Follow [DEMO_MASTER_GUIDE.md](DEMO_MASTER_GUIDE.md). Record the revision, UTC interval, hardware, failures and redacted evidence separately per presenter. Shared access is web-only with individual accounts. Keep Nithesh's T07, T10 and T25 validation separate.

- [x] Added isolated local and replay profiles, a shared server profile, private browser join, diagnostics, profile stop and archive reset. Local API smoke on this development machine verified five sign-ins per profile, seven seeded workloads, one proposal and four archive series after restart.
- [ ] Each presenter verifies admin, producer, consumer and reviewer paths, GPU slicing and clustering, billing, verification, research replay and disconnected use.
- [ ] Rehearse host transfer with a single writer and original device identities. Validate eligible local file inference under owner limits. GTX 1650 remains monitor-only.


**Added feature proposal** · [Cluster and slicing lab](#12-cluster-and-slicing-lab) covers physical, simulated and hybrid modes, live telemetry, an OpenB placement experiment and T21–T27.
17 December 2026 · Release scope for the three-laptop lab and the independent scheduler study

**Decision.** Keep the hub usable for bookings. Treat new economic and enforcement rules as experiments until their paired controls pass. A teacher should be able to pick a job, identify the rule and machine that allowed it, see output, recompute the bill and challenge a doubtful decision.

Start with [the measured report](pact-compute/frontend/physical-study.html), [original 23 sections](EL_UPGRADE_PLAN.md), [earlier audit](EL_IMPLEMENTATION_AUDIT.md), [team roles](TEAM_EL_HANDOFF.md) and [3060 procedure](TEAMMATE_B_HANDOFF.md). Project paths below are relative to pact-compute unless marked as repository evidence. This document extends the original specifications. Where evidence conflicts, the narrower measured claim wins.

A checked item means the named artifact or observation exists. An unchecked item needs implementation or repeatable acceptance. For every closure attach commit, operator, UTC range, inputs, environment, commands, redacted outputs, counterexample, tests and rollback. Sohan owns host, experience, billing walkthrough and results. Nithesh leads thermal and sensor work. Sashank leads KAI and deployment. All three review replay, calibration and cross-device claims. These are proposed work assignments following the team handoff.

- [x] Offline implementation - Probe duration and owner guard. The quote and submit paths validate version 1 duration_s (1-60 seconds, default 12). The agent checks the allocation again. Set PACT_OWNER_TEMP_C only from the device owner's limit before starting the updated agent. Without it the optional temperature watchdog is off. With it, missing or stale readings during work, thermal slowdown or reaching the limit latch a stop until manual inspection and restart. Test with pytest tests/test_el_guard.py tests/test_platform_estimate.py. No physical acceptance yet. Keep new runs disabled until worker versions, stop latency and owner clearance are confirmed.

- [x] Offline implementation - Matched-demand diagnostics. Run python scripts/compare_s2.py from pact-compute. See reports/s2/2026-12-17.md for strict outcome counts and pending ages. The twin-validation study separately groups some failures with waits. No extra seed or binding data is inferred. Remote research uses the web console only. Test with pytest tests/test_el_replay.py tests/test_results_registry.py. T17, T18 and T20 remain partial.

- [x] Offline implementation - Integrated calibration and carbon scenarios. Merged the calibration-carbon branch into the local integration branch alongside the 3D timeline. Run pytest tests/test_calibration_carbon.py tests/test_results_registry.py. See reports/calibration/validation.md and reports/carbon/carbon-eval.md. The 20-seed GB scenario is distinct from the five-seed paper study. Device generalization, local emissions and T11 live validation remain open.

- [x] Offline implementation - Bill trace and replay compatibility. The authenticated job verification view now includes the submission quote, ledger entries, release, non-verified charges and dispute states. Embedding workers bind input order, model, precision, seed and batch size to signed results. Unmatched manifests or counts cannot clear a new physical embedding replay. Numeric comparison still samples the summary. Test with pytest tests/test_el_guard.py tests/test_platform_reexecution.py tests/test_platform_estimate.py. T06 physical validation and T01-T04 unit settlement remain open.

- [x] Offline implementation - Transactional synthetic batch admission. In Request a GPU preview row ranges and combined holds. The API rolls back all holds on partial failure and refuses repeated group IDs. Physical workers require local opt-in and a thermal guard. See DEMO_MASTER_GUIDE.md. Run pytest tests/test_platform_estimate.py. T23 remains open for signed aggregate outputs and measured overlap. No physical placement was attempted.

- [x] Offline implementation - Non-posting accepted-row tariff. Work tariff replay uses integer millicents and a versioned quote, deduplicates ranges and linked refund rows, and reports unbalanced inputs as errors. The results page shows the 120-row fixture and verification shows eligibility. Test with pytest tests/test_work_tariff.py. T01-T04 and T26 remain open for persistent signed contracts, fault injection and concurrent posting. Live wallet settlement remains time-based.

- [x] Offline implementation - T21 OpenB placement comparison. Results shows digest-checked admission snapshots and a disjoint chronological simulation with modelled memory. Run tests/test_slice_study.py. Physical slicing and throughput validation remain pending. Retest all three demo modes on each laptop.

- [x] Offline implementation - Batch coverage and cost rollup. Open a shard for ordered ranges, original-job charges and disputed amounts. Complete physical manifests require signed result references. These do not transfer files or prove independent verification. Test with tests/test_platform_estimate.py. Validate all three modes per presenter.

- [x] Offline implementation - Local rehearsal checks. Option 9 checks each running independent or replay demo. Both passed on one laptop. Each presenter must still run all three modes and record individual results. Added SQLite test teardown to release pooled files on Windows.

- [x] Offline implementation - Section 12 cluster workspace. My compute now links to Cluster and slicing with batch activity, quotes, shard links, OpenB scenarios and historical replay. Browser coverage submits two simulated half shares. Physical sharing, coordinated starts and same-demand live comparisons remain open. Rehearse all three modes on each laptop.

- [x] Offline implementation - Agent monitor-only gate. The platform agent skips warm-up, starts and challenge execution on GTX 1650 and defaults 3060 and 4050 to monitoring without an owner limit. Guarded starts require valid temperature and throttle telemetry. Nithesh must independently validate T07, T10 and T25. No hardware signoff. Validate all three modes per presenter.

- [x] Offline implementation - T22 cooperative time-sharing simulator. Cluster and slicing models two backlogged jobs with 1 to 1 and 3 to 1 weights. View per-quantum overruns, switching costs and normalized service. The browser rehearsal uses two simulated nodes for the separate half-share request. Physical enforcement and isolation tests remain open. Rehearse all three modes per presenter.

- [x] Offline implementation - Integration regression checkpoint. See [protocol status](EL_INTEGRATION_STATUS.md) for all 27 open acceptance gates. Backend pytest through 0418730 passed 1063 with 12 skipped and one Starlette deprecation warning. Frontend through d187c4a passed 89 unit tests and build. All 23 console browser tests passed before the final sharing control addition and the extended cluster test passed afterward. Launcher option 9 passed on both isolated profiles here. Each presenter still needs to validate all three modes.

- [x] Offline implementation - Persistent work journal sandbox. Migration 0011 adds append-only close and linked cumulative refund entries. Inspect an embedding job in Workloads. SQLite concurrency, interruption and tamper tests passed. Disposable PostgreSQL 16 upgrade, empty downgrade, upgrade and five integration tests passed. No wallet cutover or signed tariff agreement. Rehearse all three modes per presenter.

- [x] Offline implementation - T06 physical replay acceptance. Equivalent summaries with different file digests now abstain. Automatic embedding acceptance checks the manifest, summary hash, full artifact digest and unique agent keys, nodes and GPU UUIDs across all votes. Forty-four targeted tests passed. Worker claims still need artifact retrieval and hardware validation. Rehearse all three demos per member.

- [x] Offline implementation - Browser billing regression. All 24 console tests passed including a 12-row simulated job and a persistent five-row reversal after reload. The isolated backend run on the journal revision passed 1067 with 12 skipped. Repeat independent, shared and replay rehearsals on every laptop.

- [x] Offline implementation - T23 generated shard transport. Migration 0012 stores bounded synthetic embedding files by job and fence. The server validates digest, layout and numerical summary. The submitter or admin can download the ordered NPY after independent agreement. Four fixture tests include two signed synthetic reports, stale attempts and access denial. User-supplied inputs and live validation remain pending. Rehearse all three modes per member.

- [x] Offline implementation - Physical group readiness barrier. Original physical shards require admission, distinct pinned devices, fresh polls and rechecked eligibility before release. Unreleased batches time out after 30 seconds. Independent verification has its own scheduling path. Actual application start skew and overlapping service remain unmeasured. Retest all three modes per laptop.

- [x] Offline implementation - T20 offline overlap and mixed-load checks. Run python scripts/check_t20.py on a redacted evidence JSON as described in DEMO_MASTER_GUIDE.md. Duplicate identities, gaps, missing telemetry and short overlap cannot establish physical coverage. The short admin probe is insufficient for the study. No new physical results. Each presenter still validates independent, shared and replay modes.

- [x] Offline implementation - Regression and demo isolation. The full backend through 7c89000 passed 1076 tests with 12 skipped and one Starlette warning. The subsequent T20 and guard selection passed 38. PostgreSQL 16 passed five integration tests through migration 0012. The console passed 89 unit tests, build and 24 browser tests. Independent, replay and shared loopback profiles each passed five sign-ins with separate local secrets. Shared publication, actual host transfer and three individual laptop rehearsals remain pending.

## 1. Test register first

### 1.1 Freeze the reference before changes

- [x] Archive the initial RTX 3060 check, nine mixed jobs and eleven controls. Recompute chains against archived public keys. Keep full IDs, file contents, machine identifiers, process lists and credentials private. The public register joins by numbered row and truncated SHA-256 of the job ID.
- [x] Record failures as data. The 1650 cancellation, shared idle interval, final suspect decisions and the short simultaneous window stay in the denominator. The consolidated register covers 21 jobs, 97 receipts, 45 windows, 22 billable and 561 device samples.
- [x] Separate real GPUs, physical proxies, real scheduler on simulated capacity, fully modelled traces and archived literature. The desktop report is also available under Four objectives and results.
- [ ] Turn host extraction into a reproducible, allowlisted exporter with schema versions and a synthetic fixture. Derive every caption from input columns, pin the producer commit and show the capture date. Block duplicate job IDs, mismatched keys, missing inputs and unsorted or partial windows. Scan output for personal data before sharing. Retain raw manifests locally under access control.
- [ ] Capture fresh paired baseline and candidate on the same code except the studied switch. Keep old reports immutable. Record excluded seeds and failed trials. Default to 20 matched seeds for simulation, five independent sessions per condition for an exploratory hardware comparison when safe. Use pilot variance for a power calculation before a confirmatory claim. Never equate 561 correlated readings with 561 trials.
- [ ] Freeze device, session, workload and time splits before tuning. Report medians, p95, max, sample counts, completion fraction, failure causes and paired differences with 95% bootstrap intervals over sessions or seeds. For binary results supply numerator, denominator and Wilson bounds where independent. With one host per model describe individual machines only. Report censored pending jobs separately. Correct for multiple comparisons or label exploratory.

### 1.2 Ordered experiments and their stopping rules

Run the first six on isolated copies or synthetic fixtures before any new settlement code touches the hub. Reuse the earlier signed records for checks that do not require fresh compute. An observation from this host cannot stand in for a product-wide guarantee.

| ID | Pair or intervention | Evidence and release condition |
|---|---|---|
| T01 | Replay the zero-copy shared 3060 window alongside clean idle, active copy, low-rate decoder and unknown-sensor cases | Log process coverage, actual progress, wait and decision. No confirmed zero-use batch earns work credits. Defer uncertainty and report legitimate requests withheld. |
| T02 | Same 120 s as one, six and twelve jobs, plus jobs shorter than 10 s | Hold rate and accepted units fixed. Reconcile integer subunits, payouts and fees. Record legacy truncation separately. New grouping must conserve balances including carry. |
| T03 | End, cancel, retry, disconnect and resume around 9.9, 10.0 and 10.1 s | One terminal state per attempt, no duplicate units, no abandoned hold. No second attempt until prior execution is known stopped. |
| T04 | Deliver normal and duplicate lifecycle events, restart between debit and confirmation, concurrently resolve a review | One durable posting set per economic decision. Repeat in fresh SQLite and opt-in isolated PostgreSQL with fault injection. |
| T05 | Mutate a harmless copy of a rule fixture through accepted, refused, unknown and conflicting conditions | Replay the same trace through compiler, admission, runtime and UI. Check reason code, threshold, source span and first violating event. |
| T06 | Same input with two eligible machines, identical parameters and model digests, then a deliberately different row count | Accept only complete matching manifests. Refuse incompatible inputs before comparing the numeric summary. Preserve original and replay receipts. |
| T07 | Synthetic idle, stream, encoder, image batch, bursty decoder and mixed-use traces | Confusion matrix by device, workload and heat. Track abstention as its own outcome. Hold out whole sessions. Compare fixed verifier with shadow candidate. |
| T08 | Time-synchronized staged booking, second pinned booking on same GPU and independent third on a different GPU | No overlap of exclusive leases. Independent node remains usable. Compare occupancy snapshot, jobs ahead, admission reason, wait and actual start. Repeat with cancellation. |
| T09 | Guaranteed capacity vs borrowed capacity with identities and arrival order swapped | Compare reclaim latency, quota-normalized service, starvation, preemptions, resumed progress and deadline misses under FIFO, fair share and PACT. |
| T10 | Intermittent telemetry, stale agent, missing power, unsupported fan, real zero, counter reset and recovery | No fabricated zero measurements or duplicate credit. Compare event counts, last-good time and maximum gap against injected faults. |
| T11 | Same forecast arrival stream, immediate versus deadline-constrained dispatch | At decision time expose forecasts only. Score both schedules with actual GB intensity and identical work. Report failed deadlines, displacement, uncertainty and negative savings. |
| T12 | Single GPU throughput versus image batch sizes 1, 2, 4 and 8 | Fixed image order and weights. Separate cold start, transfer, preprocessing, kernel and return time. Record verified rows, peak VRAM, board joules and p95. |
| T13 | Decoder request rates 3 and 9/s with batch limits 1, 2, 4 | Same generated requests and token lengths. Collect arrival, first token, last token, backlog and unfinished counts. Compare J/completed token subject to an agreed p95 target. |
| T14 | Honest simultaneous price shocks, common scarcity and coordinated strategies | Compare markup, impulse, active motifs and passive logs on identical units. Hold out entire agent groups and seeds. Report review volume and false reports. |
| T15 | Reputation passes, temporary sensor loss, retest and successful recovery | Replay in sandbox. Show prior, event, weight, new value and next sampling rate. Unknown evidence cannot manufacture a pass. |
| T16 | Kill and restart a synthetic training worker at checkpoint boundaries | Compare committed steps, optimizer state, checkpoint hash, elapsed work lost and duplicate credit versus uninterrupted and no-checkpoint controls. |
| T17 | KWOK 2-node smoke, 20-node repeats and 100-node scale run | Require conservation of all jobs, no hidden pod errors, measured cleanup lag and placement decisions. Preserve source manifests and queue configuration. |
| T18 | Identical trace replay in embedded scheduler, real KAI and twin | Measure placement agreement, wait distribution, ordering, per-queue service, evictions and calibration error on held-out traces. Real GPU physics gets its own comparison. |
| T19 | Consumer, producer, admin, reviewer and auditor walkthroughs | Test allowed and denied operations, scoped artifacts and workspace changes. Verify the CLI restriction at the API boundary and keyboard-only completion. |
| T20 | Full mixed load on three devices, then a separate five-device study | Require actual overlap after clock uncertainty and at least one complete verified interval common to all. Keep both blocked until their hardware and duration prerequisites pass. |

### 1.3 Physical safety and evidence

- [ ] Check owner availability, agent version, power mode, free storage, readiness, last heartbeat, telemetry coverage and model cache. Resolve the 1650 storage warning and prior 86°C excursion with its owner before any new work. No ResNet, long burns or stress tests there. Keep its scope to short embeddings or GEMM if cleared. Preserve the 3060 thermal warning from the initial check.
- [ ] Use independent local agent guards and host cancellation. Record owner-defined limits and OEM guidance for each device. Stop on thermal slowdown, lost temperature signal, excessive sample age or owner reclaim. Record request-to-stop latency and actual peak. A network cancel alone did not prevent overshoot. Do not intentionally heat hardware to generate test cases.
- [ ] Run fake leases first. Inject failure on submission three, cancel only this run's outstanding work, inspect charge and release records. Reject duplicated physical devices, missing pin, incompatible template, stale lease or insufficient group budget. Verify one physical ID per workload and every attempt fence.
- [ ] Three devices require separate pinned requests. memory-stream currently runs 12 seconds regardless of allocation cap. Add a validated, versioned duration parameter with a legacy default and bounded upper limit on each participating worker. Prove stop support locally. If the 1650 cannot safely satisfy 60 s, keep the minute-long target open. Never combine successive short jobs into an apparent continuous interval.
- [ ] For five GPUs use distinct compute, memory, training, bursty inference and idle assignments. Simulations may test orchestration separately. Record clock offsets, uncertainty and sample cadence. Intersect verified window sets after adding uncertainty to starts and subtracting it from ends. Report wall overlap, active overlap and verified overlap separately. Idle control must show zero useful work, so report the verified overlap for active jobs separately from the all-node allocation window. If a protocol demands verified useful work on an idle node, mark it inconsistent.

## 2. Audit against the teacher brief

| Original sections | What exists | Missing closure and demonstration |
|---|---|---|
| 1, 9, 23 | OpenB data, GTX pacing study, institution models, visual twin | Held-out device calibration, IIT source dates, uncertainty, S2, 3D parity with accessible table |
| 2, 14, 15, 22 | 39-slide deck, four-objective page, research reports | Claim-level crosswalk, stable seeds, evidence hashes, reconciled slides and manuscript |
| 3, 4, 21 | Seeded demo, contextual help, role areas | Complete defaults, accessible explainers and scenario reset across all routes |
| 5, 6 | Campus study and reputation updates | Intervention timeline with legitimate control, reputation history and appeal |
| 7, 19 | Real KAI S1 on KWOK and platform queues | Decision-by-decision playback, S2 matched scheduler comparison and cleanup audit |
| 8, 18 | GB feed, twin alternatives and energy display | Audited dispatch decisions, local-versus-GB boundary and access outcomes |
| 10, 11, 20 | Admin CLI, web exchange, agent health, private Serve | Role parity, ownership proof, origin and session consistency, incident drills |
| 12, 13 | Published studies and physical pilot | Baselines on common workloads, independent repeats and signed full replay |
| 16 | Ten-second meter, project and producer wallets | Explicit tariff per verified unit, short-window settlement, carry and traceable postings |
| 17 | Typed patterns, finite traces, runtime monitor | Interactive source-to-state trace, counterexamples and independent semantic oracle |
| New user requirement | Top-five classification, image vectors, pinned synthetic v2 workloads | Private v2 file delivery to chosen owners, task-specific validation, output provenance and retention |

**Release order.** Stage A publishes existing evidence and web explanations. Stage B establishes T01–T06, signed work units and the data boundary. Stage C adds two-RTX file execution, policy playback and health. Stage D runs scheduler, twin, carbon and collusion comparisons. Stage E locks results, accessibility and deployment. Keep experiments behind explicit flags. A money, access or thermal failure blocks that affected path. Independent research can continue.

## 3. Billing a teacher can reproduce

### 3.1 Show the current truth

- [x] Expose the difference between held, billable and posted values on the v2 job page. Show integer millicents, the whole-cent threshold and warnings about a zero activity line or truncated history. Keep the actual posted cents authoritative.
- [ ] Add a job drawer with five synchronized views: agreement and tariff, reservation, evidence windows, journal and review. Demonstrate idle case row 16 and compare it to the productive copy row 15 in the field register. Highlight ambiguous process ownership, observed progress and what would change the decision. Never call a zero activity field proof of cheating.
- [ ] In backend/pact/platform/metering.py trace the rate source, normalized GPU units, agreed price, queue borrowing, producer share and implementation version. Snapshot them when the offer is accepted. Preserve both the quote and final values. Display fee ownership and per-node rounding. Check whether current wallets form a complete double-entry journal before using that term in the presentation.
- [ ] Distinguish zero output, missing data, pending evaluation and manual waiver. An unverified-charge operator override must be prominent, audited and excluded from the strict verified-only experiment. Clarify why the final verdict and prior meter windows can differ.

### 3.2 Proposed ledger contract

- [ ] Keep legacy verified time as a labelled tariff. Add a shadow tariff for accepted work with unit, scale, price, maximum units, refund rules and tariff revision signed by both parties. Never sum the shadow and legacy prices. An explicit availability contract must be quoted separately from useful computation.
- [ ] Hold ceiling = bounded quantity × agreed unit price plus disclosed maximum fees. A hold reduces spendable balance. It does not alter posted ownership. Check balance, quota and grant inside one transaction. Display available before, held, incurred, released and available after.
- [ ] Each evidence record stores organization, project, job, attempt, lease fence, node pseudonym, tariff hash, ordered progress sequence, unit range, input/output commitments, observation times, proof version and disposition. Keep money in integer subunits. Use a uniqueness constraint for economic units across retries, plus attempt-level event deduplication. Counters must never go backwards within a fence.
- [ ] Accepted delta = validated non-overlapping units beyond the last accepted checkpoint. For each record, check scope, signature, progress continuity, output and required verification. Accept, defer for review or reject with reason. A retry of the same completed image or step yields zero extra units. Partial results require a contract specifying partial acceptance. Cap at the quote and reject excess until a new authorization.
- [ ] Journal the customer debit and all provider and platform credits atomically under one transaction ID. Require signed deltas to sum to zero per currency and organization. Distribute residual integer units by deterministic documented tie breaking. Carry sub-cent remainders per agreed accounting scope, never across unrelated users. Release unspent holds on finality. Resolve disputes with linked reversals and new entries. Never edit posted history.
- [ ] **Worked proposal.** Reserve 12 credits for 120 images at 0.10 each. Of 100 unique outputs, 90 pass and ten are rejected. Twenty were never produced. Pay 9.00 credits, split 7.20 to the owner and 1.80 to the platform at an illustrative 80% share. Release 3.00. Ledger sum −9 + 7.20 + 1.80 = 0. A later five-image refund credits the buyer 0.50 and reverses 0.40 and 0.10. Retest duplicate refund and concurrent close.
- [ ] Report old versus new bills on identical evidence, including the 7,239 billable millicents and four cents actually posted in the 21-job register. Do not retroactively redistribute the 3,239 millicent difference. Compare grouping sensitivity, false charges, withheld honest work, dispute rate and finality time.
- [ ] Add new migrations after the actual Alembic head. Preserve historical values, migrate nullable fields first and replay shadow decisions without posting. Test upgrade, schema check and rollback on fresh isolated databases. Canary one sandbox project, reconcile independently, require finance/owner signoff, then switch only new agreements. Disable new admissions on divergence and finish existing contracts under their original tariff.

| Task | Candidate accepted unit | Evidence and exclusions |
|---|---|---|
| Classification or embedding | One requested input row with valid output | Signed row ID, model and preprocessing hashes, output shape and finite check, uniqueness and sampled reference comparison. A wrong label requires an agreed accuracy policy. |
| Decoder | Accepted generated token or completed request, one tariff | Fixed tokenizer, stop reason, unique response sequence and quality/SLO contract. Exclude padding, internal retries and rejected output. |
| Training | Committed optimizer step or accepted sample | Dataset/version, checkpoint lineage, finite loss and gradients, validation result. Exclude rolled-back or repeated work. |
| Memory or GEMM | Verified benchmark window | Signed operations or bytes, bounded parameters, evidence of process and progress. Do not pay a higher rate merely because power rises. |
| Idle control, replay, KWOK | No production work credits | Route to research budget or zero-price simulation. Keep an independent ledger namespace and visible watermark. |

## 4. Workload marketplace and real inference

### 4.1 What can be used today

- [x] Existing exchange uses v1 native runners and approved agreements. The request form accepts up to 16 PNG, JPEG or WebP images, at most 1 MB per file. Built-in samples are available. Classification returns five ImageNet candidates per file. Existing operations code exposes model, artifact, execution time when available, input/output hashes and evidence.
- [x] Add similarity ranking to the embeddings result. Select a query by row, exclude exactly that row, compare cosine scores within the same artifact and sort ties by row number. A vector comparison happens in the browser. It does not trigger another GPU run. Scores are features, not calibrated identity probabilities. Treat zero or malformed vectors as unavailable.
- [x] Local smoke on 17 December using the native gpu_task.execute PyTorch CUDA engine and cached MobileNetV3-Large ImageNet V2 weights on the RTX 4050. Three 240 × 240 PNG fixtures (red, blue, red) produced five predictions each and 960-dimensional embeddings. Reported model times were 0.715 and 0.121 seconds. Ranking the first row against the others placed the duplicate first (cosine 1.0000, blue 0.6872). This checks plumbing only. It was outside the scheduler and excluded from the 21-job register.
- [ ] Validate end to end with three licensed images and one duplicate filename. Confirm the exchange offer, buyer consent, hold, actual GPU, output row mapping, probability ordering, score range, downloadable evidence and access after session refresh. Keep personal images out of screenshots and archives.
- [ ] Show two paths side by side: a real uploaded file through the native runner and a pinned v2 synthetic benchmark. Display pool, available execution paths, estimated transfer time, privacy terms and price. Never use the benchmark to claim a user's file was classified. Enrollment alone does not expose the native runner on every laptop.

### 4.2 Ship a file through a selected v2 GPU

1. **Producer offer.** Declare supported immutable templates, model revisions, allowed data classes, physical GPU, usable VRAM, availability window, maximum task duration, storage headroom, price unit, cooling limit, contact and withdrawal procedure. Test the model with a small public fixture. Mark pending until the offered capability works on that exact worker.
2. **Consumer choice.** Start in preview with sample files, model card and expected output. Let the user choose lowest cost, earliest finish, lower forecast emissions or a specific eligible node. Rank only within agreement constraints. Explain exclusions, consent to transfer and whether the provider will see plaintext. No automatic dispatch when loading a preset.
3. **Validation.** Decode supported inputs in a bounded parser. Check content, dimensions, decoded pixel count, batch bytes and shape. Strip metadata by default and normalize orientation. Reject corrupt, oversized or unsupported files before a hold. Never accept user executable code, arbitrary model pickles or unbounded archives. Use tenant-specific storage and pseudonymous object references.
4. **Plan the interface.** Create an input manifest with ordered row IDs, digests, model and preprocessing revision, expiry and consent scope. Pass a manifest reference through WorkloadBody and the agent lease. Authorize reads against organization, workload, node and current fence. Expire on cancellation or replacement. No raw bytes, signed URLs or file names in shared events, logs or CLI previews. Add every new v2 route to tests/v2_policy.py and negative authorization tests.
5. **Execute.** Share tested preprocessing with gpu_task.py where compatible. Keep pinned model weights, input verification and device attestation separate. Measure queue, fetch, decode, warm-up, model and publish phases. Expose precision and fallback. Abort on policy change, stale lease, thermal limit or insufficient resources. No hidden CPU fallback in a physical benchmark.
6. **Return.** Validate output rows against manifest, finite probabilities, class indices, vector dimensions and digests. Sign a result manifest including runtime, hardware class, model revision, row coverage and fence. Show table, accessible preview, confidence caveat, comparison with sample truth when available and evidence timeline. Retain redacted metadata separately from expiring inputs. Verify expiry at provider and host.
7. **Recover.** Test mid-upload interruption, withdrawal while queued, failed output publication, provider offline, stale receipt, timer expiry and interrupted settlement. Reconcile once. No replacement provider without matching consent. Give users a private failure report and visible hold release.

### 4.3 Catalogue backlog

| Offer | Inputs and defaults | Results | Eligibility and test |
|---|---|---|---|
| Top-five image classification | Public example or user batch, pinned MobileNet revision | Ranked labels, uncertainty, model time, peak memory, cost per accepted row | Native runner now. Add v2 parity on both RTX cards. Compare with CPU reference on a frozen labelled set. |
| Embedding search | Two or more images, selectable query | Ranked neighbours, cosine score, optional feature export | Native runner plus browser ranking now. Test duplicate filenames, ties, single row and access control. |
| Object detection | One licensed scene, fixed small detector and score threshold | Boxes, counts, per-class confidence, latency and precision/recall on labelled fixtures | Proposed RTX opt-in. Cap decoded dimensions, explain false detections and verify box bounds. |
| Document OCR | Sample printed line or non-sensitive image | Text, bounding regions, character error on labelled samples | Proposed local-first. No public OCR logs. Support abstention for illegible inputs. |
| Text inference | Short sample, constrained tokenizer and pinned compact model | Time to first token, tokens/s, generated length, latency distribution and charge | Current v2 synthetic decoder tests throughput only. A real language task needs licensed weights and separate content controls. |
| Training and LoRA | Approved synthetic or curated dataset and explicit steps | Finite loss, checkpoint chain, validation score and resumed work | RTX only after memory checks. Compare full and parameter-efficient training at matched data and quality. |
| Diagnostics | Timed copy, compute, idle and challenge presets | Rates, thermal series, throttling, verdict and measured coverage | Research-only, owner-approved. No customer billing. Never place stress jobs by default. |

- [ ] Show capability badges by exact device and task. A 6 GB card may lack free space for a model. Admission uses current free VRAM, reserved headroom, model footprint and measured peak. Reject unavailable modes with the next viable option. Keep the 1650 unavailable until owner remediation and thermal validation.
- [ ] On the producer page show bookings, accepted and rejected units, attributable earnings, estimated energy, unresolved holds, drain and grace period. Consumer view includes file retention, deadline, stop, resume, receipt check and dispute. Reviewer sees only scoped evidence. Admin sees fleet and queues, with explicit reasons for overrides.

## 5. Rule text, automata and explanations

### 5.1 A trace the evaluator can follow

Use the existing temperature_guard pattern in backend/pact/platform/shield.py. This example uses fixture values to illustrate a predicate, never a recommendation for hardware limits.

| Representation | Example to show |
|---|---|
| Original text | “No new work on GPUs hotter than 75 C.” Highlight the phrase and exact span containing 75. |
| Typed form | scope GPU, event place, field temp_c, comparison at most, threshold 75, unit Celsius, rule version and issuer |
| Temporal meaning | G(place(w,g) → temp(g) ≤ 75). Every proposed placement must satisfy the guard. This says nothing about stopping an existing job. |
| Trace | A proposed placement at 74 passes. Exactly 75 passes. A proposal at 76 would enter VIOLATED, so the shield refuses the action and leaves live state unchanged. |
| Unknown | With a stale reading show “await fresh sensor” and its timestamp. Make this a defined precondition with tests before enabling it. |
| Counterfactual | A fresh eligible device at 74 would pass this single check. Availability, agreement and budget must still pass. |

- [ ] Build the diagram from the same transition function and parameters used by enforcement. Pair every edge with a table row, predicate, evidence source and current event ID. Show start, active, allowed, denied, accepting and pending obligations as appropriate. Use a text alternative for every graph.
- [ ] Demonstrate pool_only with valid and invalid pools, max_units_window with partial units and timezone boundaries, max_runtime with a delayed end and borrow_bound with a reclaim deadline. Show timers and counters explicitly. Do not describe unbounded counters as an ordinary finite DFA without stating a finite abstraction.
- [ ] Compare planning checks with RuntimeMonitor on identical committed events. Attempted and committed traces differ when prevention works. Show the shortest violating prefix and a proposed repair requiring explicit operator approval. Test out-of-order events, duplicate IDs, missing end, simultaneous deadlines, time-zone crossings and restarts.
- [ ] Separate normative policy monitors from learned pricing behaviour. In the policy studio show extracted slots, original clause, unsupported spans, uncertainty and human diff. In the behaviour studio show probe alphabet, membership questions, observation table, hypothesized machine, counterexample and refinement. Replay active and passive paths on the same seed.
- [ ] Ground explanations in stored facts. No model may invent a missing measurement or execute a policy. For local rules, direct model and guided model compare parse coverage, slot F1, semantic agreement, refusal rate, review effort and per-clause latency. Freeze paraphrases by document. Include negation, conflicting rules, units and ambiguity. Preserve every rejection.

### 5.2 Explainable platform contract

Every decision emits a scoped explanation record: trace ID, versions, inputs with units, source and age, candidate set, applied rule, intermediate calculations, result, uncertainty, alternative and replay link. The short view answers what happened. The expanded view shows arithmetic and one feasible change. The technical view shows read-only structured evidence. Redact other tenants and provider secrets.

- [ ] Request wizard defaults to an allowed project, small task and preview. Explain why a pin is eligible, what a hold means, why a cheaper offer lost and when a price expires. Clear outdated quotes when inputs change.
- [ ] Scheduling view orders events by server time with source offsets. Show queued projects, quota, fair-share value, available resources, borrowing, placement filters, chosen GPU, rejected alternatives and reclaim cause. If KAI did not emit a reason, label it unavailable or reconstructed. Do not invent an internal score.
- [ ] Verification view exposes six evidence cards, sample counts, missingness, threshold units, status, applicable scope and next action. A single green badge must never hide a failed or unobserved layer.
- [ ] Billing view links each interval to receipt sequence, unit delta, journal transaction and hold history. Carbon view states geography, forecast timestamp, factor and counterfactual. Reputation view shows prior and posterior. Collusion explains the intervention and strongest legitimate alternative.
- [ ] Preserve deterministic explanations when the language model is offline. Compare rendered text with recorded values in automated fixtures. Add concise glossary, chart captions, keyboard focus, screen-reader tables, visible units, non-colour statuses and large-screen mode. Verify 360 px, projector and 200% zoom.

## 6. Six-layer evidence contract

| Layer | Question and method | Available evidence | Remaining verification |
|---|---|---|---|
| L1 hardware passport | Does reported device performance match a plausible catalogue class? Compare benchmark throughput and bandwidth to the catalogue with tolerance. | Three enrolled GPUs and a throttled modelled case. A passport alone cannot uniquely identify a device. | Save synchronized clocks, temperature, power, driver and throttle flags. Match cool, transient and persistent fixtures. One cooled retest, then unresolved. Never erase contradictory evidence. |
| L2 timed possession | Did an enrolled device answer a fresh challenge by deadline? Record seed commitment, selected checks, deadline, RTT and verifier outcome. | Archived CPU-only trials are modelled. A challenge outside a job does not cover its intervals. | Test healthy devices under controlled latency and contention. Report challenge overhead, missed deadlines, false rejects and coverage by device. Distinguish unavailable from failed. |
| L3 physics | Are energy, clocks, memory, power and activity mutually plausible? | Shared activity made physics unknown in the idle case. | Preserve unsupported vs stale vs true zero. Compare integrated energy with counters on supported devices. Unknown attribution forces review for work pricing. |
| L4 workload fingerprint | Does the telemetry resemble the declared task? | Idle-looking decoder windows, inconsistent streaming verdicts and a limited GTX proxy set. | Compare fixed and calibrated models on held-out sessions and devices. No mixing unrelated windows. Publish coverage, confusion, macro F1 and class-specific missed substitutions. Keep new model shadow-only until thresholds are frozen. |
| L5 signed progress | Is the record intact and attached to this workload and attempt? | 97 archived receipts checked locally. Valid records can report zero copies. | Bind row ranges, model and input hashes, monotonic progress and fence. Check completeness and output separately. Revalidate after export with independently pinned node identity. |
| L6 independent replay | Does a second eligible device reproduce accepted work? | Existing comparison of two unequal batches matches only their shared prefix. Full forced replay still open. | Verify identical ordered inputs, model, parameters, expected count, and receipts on both machines. Use existing relative tolerance 0.001 and absolute 1e-12 only for comparable summaries. Require an eligible separate tie-breaker or manual review. |

- [ ] Use the actual layer schedule. L1 runs on a device, L2 periodically, L3–L4 on sensor series, L5 on progress and L6 on sampled eligible work. A ten-second meter decision does not imply six fresh independent checks. Record latest applicable evidence age, stale reason and explicit not-sampled state.
- [ ] For each layer run the same labelled events with that signal withheld in an isolated evaluator. Report changes in detection, false alarms, abstentions, verification latency, network bytes and lost productive GPU time. Preserve non-independent signals and avoid multiplying layer accuracies.
- [ ] Show an appeal example. If two results conflict, freeze the disputed amount, preserve both records and avoid blaming a producer until review or an independent majority. Do not route tie-break work to the restricted GTX. Keep an independent ledger of reputation changes.

## 7. Scheduling, KWOK and the digital twin

### 7.1 Three separate sources of truth

1. **Demand.** Use the checked-in Alibaba GPU v2023 OpenB pod and node CSV files under the root PACT-Compute-data-preflight directory. Match hashes to download-manifest.json before parsing. Keep bytes unchanged. Preserve CPU milli-units, memory MiB, GPU count, milli-GPU request, model constraints, creation, scheduling and deletion timestamps. Treat absent values and negative durations explicitly. Document any derived runtime, idle assumption, compression factor, synthetic task mapping and excluded records. Arrival order is real trace data. The GPU kernels are unknown.
2. **Placement.** KWOK provides synthetic node and pod life cycles. KAI makes real scheduling decisions. Use an isolated pact-dev cluster as required by scripts/replay_openb_k8s.py. Pin Kubernetes, KWOK, fake GPU operator, KAI and chart versions, node labels, share settings and queue hierarchy. Never silently switch the central hub backend. No fabricated device sensors or real credit payouts for KWOK.
3. **Physics.** Learn per-device resource curves only from real controlled measurements. Keep device class, driver, precision, model digest, batch size, power policy, temperature band and co-tenancy with each sample. Use time-aligned measurements and hold out complete devices and sessions. Display “unsupported model” for unseen hardware until validation. IIT facility lists constrain plausible inventory and cannot certify power or scheduling accuracy.

### 7.2 Reproducible replay ladder

- [x] Inspect the four S1 archives in reports/s1. The two 20-node repeats completed 230 of 607 each. Failures differed, as did long waits. Results appear in the field report including censored work. Preserve the 2-node smoke and 100-node scale trial as distinct conditions.
- [ ] **Smoke.** Confirm context, namespace ownership, capacity and memory guards. Add two KWOK nodes with declared fake GPU shapes. Demonstrate one placeable request, one oversized request and one intentional resource conflict. Save pending reasons, bindings, deletion times and cleanup proof. Abort if an unrelated workload appears in the namespace.
- [ ] **Repeat.** Generate the demand plan once and hash it. Use scripts/replay_openb_k8s.py with 20 nodes, eight projects and the archived speed setting after checking the archive. Replay with identical clock scaling in the embedded scheduler and twin. Include warm-up, clock skew, polling lag and the post-cutoff drain period. Preserve jobs that never started.
- [ ] **Controlled changes.** Change only one of demand, topology, queue policy, sharing, reclaim or failure injection per pair. Include a mix of whole and fractional jobs, skewed departments, model constraints and one borrowing project. Check whether observed preemption improved service or merely increased churn.
- [ ] **Scale.** Run 100 nodes only after repeatability and resource checks. Record control-plane CPU, RAM, API errors and dropped events. Compare throughput per cycle and physical wall time separately from trace time. Capture scheduler versions, events and queue snapshots. Never infer GPU utilization from assignment.
- [ ] **Conservation.** Submitted equals terminal outcomes plus waiting and running at cutoff. Count attempts separately. Verify exclusive placement, no allocation outside allowed site or grant, and cleanup lag of every synthetic pod. Store the rows that violate an invariant. Show both the sum and mismatch count.
- [ ] **S2.** Join by trace job ID and attempt. Compare start order, wait median and p95 with sample sizes, right-censored wait curves, deadline misses, finished useful work, fairness on normalized service and resources still allocated after completion. Report paired uncertainty and disagreement cases. Do not compare different-size trials as a controlled improvement.
- [ ] **Twin.** Compare naive constant power, catalogue interpolation and train-only calibrated models on the same held-out jobs. Show mean absolute error in watts, seconds and °C, signed bias, residual by load, prediction-interval coverage and out-of-distribution rate. Avoid percentage error near zero. Split idle versus compute and single versus shared use.
- [ ] **Spatial view.** A 2D table and optional 3D room share one versioned state store. Each rack, slot, GPU, job, health badge and simulated value links to the same source row. Show a legend for measured, interpolated, missing and simulated. Replay out-of-order events and reconnect. Keyboard controls and reduced motion must retain all information.

### 7.3 Grid intensity and SDG 9

- [ ] Ingest NESO Great Britain half-hourly JSON as UTC half-open windows. Keep forecast publication time, region, actual, completeness and source. Handle DST, overlapping rows, gaps, boundaries and stale forecasts. If historical issue time cannot be recovered, label the replay retrospective with uncertain forecast availability.
- [ ] Join measured board samples to a stated **scenario clock**. Integrate power over valid subintervals, divide joules by 3,600,000, multiply kWh by g CO₂/kWh and sum. Split intervals crossing grid boundaries. Meter_J covers metered windows only. Present board energy, estimated host overhead and any assumed PUE separately. Do not double-count shared devices.
- [ ] Reproduce the field report example with 796.8 J and the minimum and maximum GB actual readings. Then compare three feasible schedules on the same arrival trace: immediate, forecast-based delay and a hindsight oracle clearly labelled unattainable. Do not choose actual intensities during dispatch. Exclude urgent and interactive traffic from deferral unless explicitly opted in.
- [ ] Enforce release time, user deadline, maximum delay, power constraints and a fairness cap. Show original and shifted rectangles, predicted and realized difference, queue delay, misses and the reason a task stayed put. Missing data should disable the optimization. A GB trace is a counterfactual for the Indian campus. Never present it as measured local emissions.
- [ ] Validate the five stored twin seeds independently of the twenty-seed presentation statement. Check deterministic seed construction in campus/study.py. Use stable hashes and recorded versions. Retest two interpreter processes and changed iteration order. Archive per-seed inputs and differences.
- [ ] **SDG 9 access ledger.** For 9.1 track eligible users served, time to first verified output, rejection reasons and underserved cohorts. For 9.4 track useful rows per kWh and measured reuse of existing machines. For 9.5 report active research projects and completed reproducible runs. Compare against a booking-sheet baseline on identical requests. Avoid double counting retries, suppress small sensitive cohorts and do not claim prevented purchases without a documented alternative procurement decision.
- [ ] Use cited IIT hardware inventories to construct a central-only, distributed-only and combined campus scenario. Separate sourced equipment facts from opt-in assumptions. Vary participation, availability windows and network transfer time. Report access and queue outcomes with sensitivity bands. Never imply access to the institutes or endorsement.

## 8. Research questions and the four claims

Use the **presentation's** RQ numbering. Campus study RQ1–RQ5 have different meanings. Tag each imported record with its original study and question ID.

| Deck question | Baseline and proposed comparison | Current evidence and gap | Deciding metric |
|---|---|---|---|
| RQ1 Can layered verification detect dishonesty cheaply? | No checks, single layer, all applicable layers and leave-one-out on matched labels | Archived 200 trials per case and physical controls. The throttled simulation flagged 114/200. Idle-control and valid-chain counterexamples prevent a blanket claim. | Detection and false flags by case, abstention, cost in GPU seconds and p95 verification latency per accepted unit |
| RQ2 What do rules cost? | Shadow versus enforced shield on identical safe workload traces in a sandbox, with a simple pattern baseline | The 72-trace slide statement and campus compilation task are different datasets. Their correctness does not quantify waiting. | Unsafe admission count, safe denials, eligible wait deltas and unfinished fraction, stratified by policy |
| RQ3 Can automata detect coordinated pricing? | Active and passive motifs, markup and impulse on common agent groups | Archived active F1 0.909, markup 0.625, impulse 0.901 and passive 0. Different decision units prevent direct ranking. | Matched positive and negative groups, precision, recall, F1, reviewer load, alert latency and lost utility |
| RQ4 Can dispatch improve energy outcomes? | Immediate, forecast delay, approved power-cap replay and combined strategy | Stored twin and GB scenarios exist. No measured local grid savings. Power caps need authorized hardware and documented rollback. | Joules per accepted unit, grams by scenario, job time, p95 delay and missed deadlines |
| RQ5 Does the twin predict reality? | Naive catalogue, calibrated twin, embedded scheduler and real KAI on identical demand | S1 is a scheduler replay. Twenty GTX proxies prescribe duty cycle. S2 and held-out physical accuracy remain open. | Error in waits and power, order agreement, coverage, bias, fairness delta and unfinished work |

**Four evaluator demonstrations**

- [ ] **Fair scheduling.** Two departments, one guaranteed GPU each, one idle lender. Show borrower start, owner return, reclaim deadline, state preservation and service after recovery. Report Jain index as (sum x)² / (n × sum x²) with x equal to useful service divided by entitlement. State how zero demand is handled.
- [ ] **Rules checked.** Start with an allowed request and change one typed input until a rule refuses it. Follow source span to guard to counterexample. Show the independent runtime event and queue impact.
- [ ] **Billing verified.** Compare two signed jobs, one with zero work. Walk the 231-millicent example through hold, meter, posting, provider payout and release. Show which entries exist and which are proposed. Calculate a refund in a sandbox only.
- [ ] **Misuse detected.** Replay idle hoarding, duplicate inventory and common market shocks on labelled fixtures. Distinguish legitimate shared use. Show a human review with reasons, counterevidence, decision and appeal.

### Collusion and reputation lab

- [ ] Preload baseline competition, demand surge and coordinated-response scenarios with identical timestamps and resettable seeds. Display prices, clearing volume, independent demand, probe events and automaton state side by side. Use synthetic markets for interventions. Never manipulate real offers.
- [ ] Reconstruct active L* and passive learned automata, show transitions after a controlled deviation, duration of the response and recovery. Include the missed one-step strategy. Report the number of probes, held-out fidelity versus majority and n-gram baselines, and whether an alert disappears on a legitimate supply shock.
- [ ] Separate training, calibration and blind evaluation by strategy family and seed. Convert episode decisions to agent-level decisions by a predeclared rule before computing rates. Show false alarms and confusion counts alongside F1. A flag opens a review and cannot automatically penalize a producer.
- [ ] Display alpha, beta, event weight, evidence count and sampling probability using platform/verification.py. A pass adds its weight to alpha and a failure adds three times its weight to beta. Show the actual caller's weight. Unknown observations have their own review state. Test reset, stale reports, corrected appeals, repeated failures and recovery without mutating historical evidence.

## 9. Product and deployment gates

- [ ] **Defaults.** One resettable isolated demo offers buyer, owner, admin and reviewer scenarios. Fixtures include a healthy device, a stale device, three preloaded jobs, a pending request, an appeal, an agreement with an unsupported clause and two contrasting markets. Use existing role provisioning and local secret handling. Never bundle live credentials. Seed twice without duplicating holds or offers.
- [x] **Command companion.** Admin compute and job views show CLI examples. Job-specific commands inspect placement, logs and signed verification. Read-only commands should precede state-changing examples.
- [ ] **Full command reference.** Generate from the same parser and permission table. For each operation show UI path, command, flag, type, range, default, required role, estimated side effect, sample output and recovery. Include login, whoami, fleet, node status, templates, submission, jobs, logs, verification, credits, grants, budgets, quota, audit and twin. No tokens in copyable examples. Validate generated examples against parser tests. Clearly distinguish owner agent startup from administrative CLI access.
- [ ] **Role parity.** A producer can offer, pause, reclaim and reconcile earnings. A consumer can estimate, upload, schedule, stop and appeal. A reviewer can inspect redacted decisions. Verify web access without CLI and deny privileged actions server-side. Check shared sign-in, MFA, suspension, logout and v1 workspace switch versus v2 scope. Resolve scope mismatch before multi-tenant rollout.
- [ ] **Operations wall.** Inventory all GPUs, open jobs, lease age, temperature, memory, utilization, fan support, power, clocks, heartbeat, last successful check and incident owner. Separate zero, missing, unsupported, stale and permission-denied. Show soft and hard states, recovery, acknowledgement, maintenance and alert suppression. Drill disconnect, recover, host restart and delayed telemetry with fixtures.
- [ ] **Network.** Test loopback health and tailnet HTTPS from each owner. Confirm private Serve, correct upstream, browser origin, Funnel disabled and no public port. Measure RTT distribution and transfer delay separately from GPU runtime. Preserve enrollment and database across controlled restart. If unhealthy, verify active leases before stopping. Keep private hostnames out of public screenshots.
- [ ] **Feature matrix.** Compare documented Run:ai quota, fractional allocation, reclaim, project roles and utilization features with verified PACT routes. Compare Nagios check states, retry, alerts and incident workflow. Compare device fields with supported DCGM/NVML sensors on each OS. Each cell needs version, test, limitation and evidence. Mark untested features unknown. No “complete parity” claim without full coverage.
- [ ] **Release.** Test fresh isolated SQLite and PostgreSQL migration pathways, idempotent seed, locked dependencies, role tests, browser smoke, keyboard-only operation, offline language-model fallback, backup restore into a fresh target and rollback. Exercise Docker and separate Kubernetes demo. Snapshot the release manifest and rehearse a disconnected presentation with clearly dated data.

## 10. Comparative evidence and literature survey

### 10.1 What the repository supports now

All values in this table come from archived evaluations, not new executions of the original studies. The [field report](pact-compute/frontend/physical-study.html) carries the source hashes. Compare the same question, cohort and metric. A scheduler paper is not a baseline for collusion or proof of execution.

| Source | Control | Alternative | Interpretation |
|---|---|---|---|
| [Eight-node twin](paper/data/twin_results.json), five seeds | Binpack without reclaim, 962.4 jobs finished on average | With reclaim, 1,124.2 | 161.8 more completions and 74.07 lost GPU hours versus zero reported without reclaim. Audit preemption cost. |
| Same twin | Binpack with reclaim, 71.0% allocation | Spread with reclaim, 69.7% and 1,127 completions | More allocation did not imply more completions. Difference of 2.8 jobs needs paired uncertainty. |
| Same twin | Baseline 19.82 kg and 1,124.2 jobs | Carbon-aware 18.54 kg and 1,081.4 jobs | 1.28 kg less and 42.8 fewer completions within the horizon. Reprice the same completed work and report deferral beyond cutoff. |
| Same twin with failures | 60-minute checkpoints, 144.852 lost GPU hours | 10-minute checkpoints, 72.72 | 72.132 fewer lost hours in the model. Check write overhead and durable checkpoint integrity on real hardware. |
| [Campus report](reports/campus/PACT_CAMPUS_RESULTS.md) | Local paraphrase slot F1 0.858 | Direct 0.984, guided 0.976 | Gains of 0.126 and 0.118 on 184 retained clauses. Guided behavioural agreement 0.990 versus direct 0.988. Re-evaluate excluded inputs and model drift. |
| Same report | Random testing found 70 pairs | Monitor analysis confirmed 70 of 96, with 16 observed live in the model | No count advantage. Compare test effort and first counterexample time. |
| [Verifier evaluation](reports/verifier-eval/FINDINGS.md) | Honest 0/200 flagged | Throttled 114/200 flagged, adaptive wrong-model 0/200 detected | Two distinct weaknesses. Include these failures beside successful CPU-only detections. |
| [Measured GPU proxies](reports/real-gpu/EL-GTX1650.md) | Prior passport and prescribed duty | Reported mean absolute percentage errors 10.985% duration and 29.54% power | Recompute from raw proxy rows before quoting as reproduced. Neither metric demonstrates original workload replay. |
| [S1 archives](reports/s1) | 20-node run A, 86.39% allocation, 15 failed | Repeat B, same 230 completions, six failed | Keep both runs. Investigate scheduler churn and end-of-window cleanup instead of selecting the better result. |

### 10.2 External comparison design

Targeted primary-source survey, not a systematic meta-analysis. Numeric results below belong to the cited papers. Do not subtract a published speedup from a local measurement. A replication needs the same objective, inputs, machine budget, implementation revision, outcome definition, censoring and tuning effort. If an exact method cannot be run, identify the local comparator as a simplified baseline.

| Prior work | Contribution or reported result | Test on this project |
|---|---|---|
| [Ghodsi et al., DRF, NSDI 2011](https://www.usenix.org/legacy/events/nsdi11/tech/full_papers/Ghodsi.pdf) | Fairness across several resource types using the dominant share | Compare GPU-only quota with CPU, RAM and GPU demand under fixed capacity. Measure normalized shares, utilization and starvation. |
| [Narayanan et al., Gavel, OSDI 2020](https://www.usenix.org/conference/osdi20/presentation/narayanan-deepak) | Heterogeneity-aware scheduling reported 1.4× makespan and 3.5× average completion-time improvements over heterogeneity-agnostic policies | Compare throughput-blind and measured throughput-aware placement for the same eligible RTX tasks. Hold price, policy and request sequence fixed. |
| [Qiao et al., Pollux, OSDI 2021](https://www.usenix.org/conference/osdi21/presentation/qiao) | Co-optimization reduced mean completion time by 37–50% in the paper's evaluations | Compare fixed and adaptive training allocations to a common quality target. Do not call samples/s statistical goodput. |
| [Gujarati et al., Clockwork, OSDI 2020](https://files.usenix.org/s3fs-public/cdn/osdi20-gujarati.pdf) | Predictable serving with explicit latency objectives | Record request-level deadline success at fixed offered load. Report dropped requests, queueing and p99 alongside throughput. |
| [Alshiekh et al., AAAI 2018](https://arxiv.org/abs/1708.08611) | Shielding actions against formal safety requirements | Compare proposed and permitted actions. PACT's scheduling guard does not establish learning-agent guarantees. |
| [Jia et al., Proof-of-Learning, 2021](https://arxiv.org/abs/2103.05633) | Evidence and verification of training trajectories | Compare training checkpoint audit cost and reproducibility. PACT's signed progress and sampled summaries cannot prove every training update. |
| [Calvano et al., AER 2020](https://doi.org/10.1257/aer.20190623) | Controlled algorithmic pricing experiments | Compare independent learning, common shocks and coordination in sandbox markets. Do not infer intent from prices alone. |
| [Auditing Algorithmic Collusion from Strategy Graphs, preprint](https://arxiv.org/abs/2608.07098) | Strategy-level auditing as a recent comparator | Reimplement only after checking revision and assumptions. Compare graph evidence and PACT motifs on common labelled strategies. |
| [You et al., Zeus, NSDI 2023](https://www.usenix.org/conference/nsdi23/presentation/you) | Reported 15.3–75.8% improvement in training energy efficiency | Compare fixed and tuned batch size at matched model quality, including exploration energy. Separate inference and training. |
| [CarbonScaler](https://arxiv.org/abs/2302.08681) | Elastic scheduling reported 51% carbon reduction versus carbon-agnostic execution in the authors' evaluation | PACT's time shift has different degrees of freedom. Compare immediate, delayed and elastic strategies only on workloads supporting those actions. |

**Implementation sources.** Use [Alibaba clusterdata](https://github.com/alibaba/clusterdata) for the trace schema, [KWOK](https://kwok.sigs.k8s.io/docs/generated/kwok/) for synthetic resources and [KAI fairness](https://github.com/kai-scheduler/KAI-Scheduler/blob/main/docs/fairness/README.md) for borrowing and reclaim. Pin exact versions in experiment manifests. Use [Run:ai settings](https://docs.nvidia.com/run-ai/self-hosted/documentation/platform-management/settings/general-settings) and [Nagios state types](https://assets.nagios.com/downloads/nagioscore/docs/nagioscore/3/en/statetypes.html) as feature references. The [GB Carbon Intensity service](https://carbonintensity.org.uk/) defines the scenario geography. [IIT Bombay's PARAM Rudra announcement](https://www.iitb.ac.in/breaking-news/dst-secretary-prof-abhay-karandikar-inaugurates-param-rudra-supercomputer-iit-bombay) supports facility context. Review [UN Goal 9](https://sdgs.un.org/goals/goal9) when defining local proxies.

- [ ] Maintain a bibliography with source URL, DOI when available, revision, exact comparison table, metric denominator and replication status. Review conference and preprint status before manuscript freeze. Keep external results in separate columns from local reimplementations and original PACT results.
- [ ] Publish failed and negative outcomes with uncertainty. Identify funding, hardware/time limits, missing data and irreproducible figures. Remove claims of universal superiority. If a source cannot be inspected, downgrade the claim to a hypothesis.

## 11. Presentation and assessment checklist

| Slides | Evidence to show and question to answer |
|---|---|
| 1–4 | Confirm version, authorship and live versus archived setting. Begin with one student unable to obtain a GPU and one owner with idle capacity. |
| 5–10 | Make all four questions explicit on slide 5. Map each to a platform action, baseline and limitation. Include measurable SDG access rather than total registered hardware. |
| 11–14 | Cite the exact comparison method and scope. Distinguish prior work on scheduling, proofs and pricing. State the unsolved integration question. |
| 15–17 | Use the objective and RQ tables above. Label each answer measured, simulated, archived, partial or pending. |
| 18–21 | Draw trust boundaries around web session, native runner, v2 agent, central database, object store and KAI. Trace one job from preview to refund. |
| 22–25 | Step through the placement guard, applicable verification layers, challenge deadline, reputation and wallet deltas. Show why a signed idle record can still be wrong. |
| 26–28 | Match screenshots and versions to the release commit. Replace historical test totals with dated clean-run logs, skip reasons and scope. |
| 29–30 | Separate modelled verifier trials from real GPU cases. Show both 20-node KAI repeats, the long tail and unfinished counts. |
| 31–33 | Resolve decision-unit mismatch in collusion, disclose discarded clauses and the five-versus-twenty-seed carbon discrepancy. Cite baselines beside each claim. |
| 34–36 | State owner burden, energy uncertainty, opt-in restrictions, disputed work and remaining limits. End with four demonstrable outcomes and open research. |
| 37–39 | Check every citation, data version, license and artifact link. Keep private IDs and tokens off projected screens. Prepare an accessible offline appendix. |

### Evaluation-day sequence

1. Open the dated results snapshot. Pick the idle exception and ask what evidence a signature actually supplies.
2. In an isolated demo, publish a compatible offer. Preview a sample batch with an approved agreement. Show a rejected alternative and its guard.
3. Submit a small approved image batch. Show classification output or compare two embeddings, elapsed model time and evidence. State which backend handled it.
4. Show two requests contending for one card, a separate card running concurrently and a KWOK replay marked synthetic. Compare allocation with actual utilization.
5. Follow the job's meter and journal. Show the current rounding difference and proposed unit pricing in a separately labelled fixture.
6. Trigger a resettable collusion simulation and compare passive with active evidence. Show the legitimate shock control.
7. Compare immediate and shifted carbon scenarios. Close with the RQ table, unresolved risks and reproducibility links. If any live step fails, use its dated capture without presenting it as live.

### Definition of done

- [ ] Every change has a named owner, failing example where appropriate, tests, reviewed diff and dated handoff. Run backend with CI dependencies, frontend tests and build. No current task writes secrets, historical evidence or production data into Git.
- [ ] Each paper figure links a claim ID to code revision, source hashes, transformation, population, units, denominator and limitations. Verify reruns in a clean environment with no private database dependency.
- [ ] Every demo action works via its intended role. Every financial decision can be traced to immutable evidence and an independently balanced posting. Pending research has visible status. No reviewer needs administrative credentials to read the approved evidence.
- [ ] Gate automatic work-priced settlement, v2 uploads and enforcement changes separately. Deploy only after paired evidence, review and rollback drills. Leave a plain-language release note listing enabled features and blocked claims.

## 12. Cluster and slicing lab

**Owner and scope.** Sohan owns the web workflow, accounting and host coordination. Nithesh and Sashank review telemetry, thermal safety and admission. Sashank owns the KWOK comparison. Begin with the offline checks below. The feature remains off for physical owners until they opt in and their worker passes the relevant checks.

**Demo question.** Given the same image batch, does the buyer get a better result by using one whole GPU, splitting work between machines or sharing a device with another request? Show the original request, actual work, elapsed time, competing jobs, per-device health and bill. Let the operator replay the same demand against synthetic capacity without affecting the live reservation.

### 12.1 Choose a mode before choosing a machine

Add a dedicated **Cluster and slicing** entry with a builder, live run, comparison view and replay. It should work independently of the general fleet page and link to the existing request, workload, verification and billing screens. Default to a simulated preview. Never enable sharing or launch a live job just because a dashboard opened.

| Mode | Example in this lab | What counts as a result |
|---|---|---|
| Physical cluster | Distribute independent image shards between RTX 4050 and RTX 3060, optionally an eligible third GPU | Only signed, accepted outputs from actual workers. A heterogeneous cluster does not create one larger VRAM address space. |
| Physical sharing | Run two approved small requests on one owner-approved device through batching or alternating work quanta | Actual finished items per request, measured service time, fairness, overhead and owner impact |
| Hybrid comparison | Run the real batch on one or more RTX cards alongside virtual replicas replaying the same arrival sequence | Real branch alone supplies user outputs, verified units and financial postings. Simulation sees sizes, timing and model metadata only. |
| Simulated cluster | Build a pool of synthetic RTX-like nodes, add KWOK nodes for scheduler trials, or choose a virtual A100 for partition layouts | Label simulated progress, predicted telemetry, virtual costs and validation error. Never mix them with measured totals. |
| Real multi-node training, later | Two compatible physical workers, checkpointed training and explicit distributed rendezvous | Count only successful coordinated steps. A gang reservation, local multi-GPU launch or two separate jobs does not demonstrate distributed training. |

Do not connect a synthetic participant to a real collective, replace a failed real shard with a predicted output, or let a simulated receipt settle a real bill. If the user requests three physical workers and only two are eligible, return the reason. Offer a separately labelled two-worker run with a third simulated comparison lane.

### 12.2 Existing code and capability boundary

- [x] Read the scheduler's whole, fractional, time-share and MIG placement branches in backend/pact/platform/scheduler.py and the profile definitions in catalog.py. inventory.set_sharing checks running work and validates supported MIG layouts. The agent executor selects visible devices and can launch several local ranks. These checks establish only their respective scopes.
- [x] Check tests/test_platform_scheduler.py, test_platform_allocation.py, test_platform_estimate.py and test_platform_k8s.py for existing coverage. Preserve tests for exclusivity, gangs, capacity, pinning and incompatible profiles.
- [ ] Record capabilities per device and agent version. Distinguish requested mode, scheduled share, observed service and actual enforcement. Record support for cooperative chunking, compatible batch merging, usable VRAM, per-process counters, partition discovery and stable device identity. Mark unknown when a driver cannot supply evidence.
- [ ] Resolve the physical parent GPU behind every alias. A twin replica, a KWOK representation and two agents pointing at the same hardware cannot increase measured capacity. Tie each holding to one physical parent and lease fence. Prevent simultaneous conflicting bookings through v1 native and v2 agent paths.
- [ ] Treat RTX 4050, RTX 3060 and GTX 1650 as ineligible for MIG. Start with software scheduling and virtual partitions. Hardware MIG requires a [supported device](https://docs.nvidia.com/datacenter/tesla/mig-user-guide/latest/supported-gpus.html), driver, owner authorization, idle drain and independent confirmation of the resulting instances. Selecting a profile in a database cannot partition a card.
- [ ] Explain that [time slicing](https://docs.nvidia.com/datacenter/cloud-native/openshift/24.9.0/time-slicing-gpus-in-openshift.html) shares access without MIG's memory and fault isolation. The reference is for GPU Operator environments. Do not assume the same facility exists on the Windows runners. Do not allow untrusted workloads to share a process or a physical device based solely on a fraction label.

### 12.3 Builder, owner control and telemetry

- [ ] **Producer.** Publish a maximum share, eligible templates, trusted tenancy scope, reservation windows, preemption grace, memory reserve and thermal limits. Show the cost of sharing and capability warnings. Make exclusive use the physical default. Show an owner stop control that stops dispatch immediately, drains or cancels safely, and requires explicit re-enable after a thermal incident.
- [ ] **Consumer.** Pick a task, input manifest, output contract, budget, deadline and strictly real versus comparison mode. Show eligible providers and exclusions, predicted transfer volume, expected queue delay, performance uncertainty and quote per shard. A second owner requires independent data consent. Support a single-machine fallback only when preapproved.
- [ ] **Admin.** Draw each physical parent once with child reservations and a separate synthetic row. Show requested versus granted share, measured service, unassigned capacity and source. Highlight conflicts such as two jobs that fit the fractional quota but exceed combined memory. Provide events, admission trace, revocation, retry and audited export.
- [ ] **Live telemetry.** Reuse the existing /api/v2/stream event feed and workload and GPU metrics APIs. Establish whether the stream invalidates a snapshot or carries sample data. Send a versioned event for changed cluster state, fetch scoped snapshots, resume from last sequence or replace from a consistent snapshot after reconnect. Use bounded buffers, deduplication and a labelled polling fallback.
- [ ] **Per sample.** Record group ID, physical parent pseudonym, logical slice, child job, attempt fence, monotonic sequence, source UTC, server receipt UTC, clock uncertainty and provenance. Separate GPU utilization, VRAM, board watts, temperature, clocks and throttle flags from job-specific completions, tokens/s, accepted rows, queue delay and p95. Mark absent per-process attribution unknown. Do not divide a device reading by the requested percentage and call it measured.
- [ ] **Graphs.** Align a node-by-node Gantt chart with requesting, admitted, transferring, running, paused, verifying and completed spans. Below it show time-series plots of useful throughput, power, VRAM, temperature and share delivered. Give predicted values a different line pattern and interval band. Annotate release, retries, thermal stops, stale data and every meter decision. A table and keyboard timeline must expose the same information.
- [ ] **Freshness.** Target one physical sample per second where supported. Display sample age and missed sequences. For the demo, propose a stale badge after three missing periods, and a p95 capture-to-display goal below two seconds on a healthy link. Measure both rather than claiming them. Owner safety and local stop logic operate independently of browser freshness. Freeze stale traces visibly, never interpolate across an outage as measured traffic.
- [ ] **Actions.** Let an admin replay the run at 1× or 4× with a persistent replay banner. Show a side-by-side whole-card control and export a redacted CSV, receipt references and experiment manifest. Live and replay actions require distinct state stores. Opening a replay cannot resume or cancel a live task.

### 12.4 Slicing methods in implementation order

| Method | First preset | Enforce or simulate | Failure check |
|---|---|---|---|
| Exclusive baseline | 1 × 100% | One full lease, no co-resident PACT work | A conflicting request waits. Record outside activity separately. |
| Fractional admission | 2 × 50%, 4 × 25%, or 50% + 25% + 25% | Use integer milli-GPU accounting. Reserve capacity, then check memory and runtime independently. | Reject totals above 1,000, zero shares, invalid profiles and duplicate aliases. No guaranteed FLOPS from this calculation. |
| Cooperative time sharing | 1:1 and 3:1 service weights | Alternate bounded minibatches at safe yield points, log actual execution time and repay service debt. Model 100, 250 and 500 ms quanta before testing hardware. | Long kernels cannot be assumed interruptible. Measure overrun, wait, switch cost and starvation. Reject uncooperative templates. |
| Memory-aware packing | Two small image requests and a larger model | Subtract owner reserve, model weights, working memory, cache and safety margin from observed available memory. Cache accounting must avoid double-counting. | Two nominal halves that each need 4 GiB cannot fit together on a 6 GiB card. Serialize or decline without promising isolation. |
| Dynamic batching | Merge compatible requests up to 2, 4 or 8 rows | Same owner trust scope, model digest, precision, preprocessing and deadline class. Demultiplex using immutable row IDs. | No data crossover or duplicate billing when a batch contains retries. Bound queue time for the oldest request. |
| Simulated MIG | A100 80 GB with two 3g.40gb placements | Enforce catalogue slot geometry in the simulator. Show legal start positions, internal fragmentation and rejected placements. | Do not rely on total free bytes alone. Keep all readings simulated. |
| Real MIG, optional future | A supported physical instance already provisioned by an owner | Discover effective instance IDs and profile sizes, verify visibility and benchmark isolation before admission. | Disable on unsupported or unconfirmed devices. Reconfiguration requires maintenance and restoration evidence. |

### 12.5 Physical orchestration and accounting

1. **Form a group.** Assign a unique group, plan revision, dataset manifest, fixed model revision, provenance, owner approvals and execution policy. The server resolves nodes and reserves budget atomically. Use a group/job mapping rather than treating independent bookings as a distributed training session.
2. **Start with image inference.** Split a public 12-image fixture into immutable row ranges. First compare a whole 4050 run with a whole 3060 run. Then send six images to each. Next use weights learned from separate calibration runs. Include model load and transfers when comparing elapsed time. Do not assume a speedup on a small batch.
3. **Recover.** Give each shard one active lease. If the third placement fails, release unrelated reservations and finalize only proven results. If a worker vanishes, expire or fence the attempt before reassignment. Retry only unaccepted row IDs. Merge in original order and retain per-row provider, digest, acceptance decision and latency. Fail the group if mandatory output is missing.
4. **Protect the hardware.** Use T20 prerequisites for physical participation. Keep the 1650 in monitor-only mode until owner clearance, disk remediation and local thermal validation. Observe previous 3060 thermal events. No automatic load increase. Drain before mode changes and retain the prior layout for rollback.
5. **Separate the costs.** One parent meter per physical board. No duplicate charging for child reservations or the simulated twin. Reconcile accepted units across attempts before grouping fees. If per-process energy is unavailable, publish board energy and an unattributed remainder. Any optional split is an estimate with method and error. Sum of attributed plus residual energy must equal measured board energy within stated precision.
6. **Compare.** Report wall time from submission to accepted group output, valid rows/s, p50/p95 per-request latency, completed units, physical overlap, transfer bytes, peak VRAM, board joules per accepted row and posted credits. Speedup = fastest eligible single-GPU baseline time / cluster time on identical input. Report regressions. Compute fairness on delivered service divided by granted weight during jointly backlogged periods. A share of queue capacity is distinct from percentage GPU utilization.

### 12.6 Baseline measured with the existing scheduler

**Scope.** On 17 December 2026, at source revision 90fb92c, the embedded scheduler was called in memory. No GPU mode, owner setting, wallet or active lease changed. This is an admission test, not KWOK execution, a device benchmark or a KAI result.

- [x] On a single virtual A100, whole mode placed one of three whole requests and rejected both fractional requests. Fraction mode placed two of three halves, four of five quarters, and the mixed 50/25/25 set while leaving the extra whole job waiting. Time-share mode admitted two of three halves under the same accounting rule. The MIG model placed two 3g.40gb requests at slots 0 and 4 and left a 1g.10gb request pending.
- [x] Take the first 800 unrestricted single-GPU requests in stable creation order from the pinned Alibaba OpenB default pod file. Reset three virtual cards between each of 100 batches of eight. Use the same ordering, no prior allocations, one unlimited queue and default bin packing. Round demand up to a multiple of the admission quantum. Each row is a separate run on the same requests.

| Quantum in milli-GPU | Placed / 800 | Placement share | Requested by placed jobs | Reserved | Excess reserved |
|---|---:|---:|---:|---:|---:|
| 1,000 (whole) | 300 | 37.50% | 237,010 | 300,000 | 62,990 |
| 500 (half increments) | 360 | 45.00% | 266,040 | 294,500 | 28,460 |
| 250 (quarter increments) | 375 | 46.875% | 272,430 | 286,750 | 14,320 |
| 1 (trace precision) | 382 | 47.75% | 275,450 | 275,450 | 0 |

The last three columns sum milli-GPU requests across independent snapshots. The finest profile placed 82 more requests than whole rounding, a 10.25 percentage-point difference. Zero rounding excess does not imply zero fragmentation. Finer granularity can change which jobs get in. These snapshots ignore job duration, memory, interference, actual computation and queue carryover. Do not infer production throughput, fairness, energy or revenue. Next, run chronological arrivals and releases with per-tenant results and a memory model, then compare against S2.

<details>
<summary>Reproduce the OpenB admission table from pact-compute with backend on PYTHONPATH</summary>

```python
import csv, hashlib
from pathlib import Path
from pact.platform.scheduler import GpuState, QueueState, Request, schedule

path = Path('../PACT-Compute-data-preflight/openb_pod_list_default.csv')
assert hashlib.sha256(path.read_bytes()).hexdigest() == '1ee7ed79c27a3b0861cda8ddba86a004c6aba904caafa329a76ae93ca63834a8'
with path.open() as f:
    pods = sorted(csv.DictReader(f), key=lambda r: int(r['creation_time']))
demand = [int(r['gpu_milli']) for r in pods if r['num_gpu'] == '1'
          and not r['gpu_spec'] and 0 < int(r['gpu_milli']) <= 1000][:800]
assert len(demand) == 800
for quantum in (1000, 500, 250, 1):
    placed = requested = reserved = 0
    for i in range(0, 800, 8):
        batch = demand[i:i+8]
        sizes = [((v + quantum - 1) // quantum) * quantum for v in batch]
        gpus = [GpuState(f'n{k}:0', f'n{k}', 'lab', 'a100-80-pcie', 'fraction')
                for k in range(3)]
        jobs = [Request(str(k), 'q', created_at=k, profile='whole' if m == 1000
                        else f'fraction-{m / 1000}') for k, m in enumerate(sizes)]
        result = schedule([QueueState('q', None, quota=-1)], gpus, [], jobs, now=100)
        placed += len(result.placements)
        for key in result.placements:
            requested += batch[int(key)]
            reserved += sizes[int(key)]
    print(quantum, placed, requested, reserved, reserved - requested)
```

</details>

### 12.7 Additional acceptance checks

- [ ] **T21 · Placement and fragmentation.** Run the table above as a regression fixture for the pinned revision. Add seeds from held-out periods, realistic VRAM and active jobs. Compare bin packing and spread. Show blocked large requests and per-queue waits, not just placements.
- [ ] **T22 · Sharing and isolation.** Test one whole, two halves, four quarters and weighted time sharing with a fixed demand trace. Simulate first. On one cleared RTX, compare sequential versus bounded cooperative execution. Verify no duplicate parent leases, no overlap for exclusive jobs, no unbounded queue delay and no cross-owner artifact exposure.
- [ ] **T23 · Real sharding.** Compare an identical public batch on each available GPU, two RTX cards together and eventually all three if cleared. Record order, input and output hashes, coverage, timing, stragglers and agreed numerical tolerances. Require one accepted result per input and no duplicate economic units.
- [ ] **T24 · Hybrid provenance.** Mirror physical arrivals into virtual nodes. Drop a real worker mid-batch in a controlled fixture. The predicted line may continue, but real progress must stop until a valid physical replacement reports. Verify that predicted events cannot change real payouts, trust scores or verification coverage.
- [ ] **T25 · Streaming and recovery.** Inject out-of-order, repeated and missing events, clock drift, browser refresh and temporary disconnect. Compare the recovered UI with the server event log. Require no stale data shown as live, no double counting and a visible gap in the CSV. Verify scoped access across projects.
- [ ] **T26 · Shared billing.** Replay one physical interval against two jobs and one shadow run. Confirm exact unit conservation, zero shadow bill, correct hold release and one physical energy total. Test interruption at a meter boundary and reconciliation after retry.
- [ ] **T27 · Explain and roll back.** For a refused slice show the controlling constraint, input values, owner policy and a feasible alternative. Restore whole mode only after drain, reconcile active bookings and confirm the next exclusive job sees the full eligible device.

**Demo sequence.** Start with one simulated GPU and two half requests. Add a third and show its pending reason. Change to quarters after drain, then try the simulated MIG layout. Switch to the two-RTX image comparison, display real telemetry alongside a predicted lane, inspect one signed output and explain the resulting bill. If live execution is unavailable, replay the archived trace with a visible date and source. Never silently substitute the simulation.
