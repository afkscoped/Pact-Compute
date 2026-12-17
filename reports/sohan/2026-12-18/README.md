# Sohan · 18 December local evaluation

Base dcb9a52 plus the changes committed with this report. Windows, Python 3.12, Node 24, Edge, RTX 4050 Laptop 6 GB as declared by owner. No physical GPU execution. Final test window 17 December 2026 20:26:21–20:32:33 UTC (18 December IST). Separate local worktree with fresh SQLite and independent test server. No central changes.

| Check | Initial checkout | Final working tree |
|---|---|---|
| Backend, pytest | 1,291 passed / 22 skipped | 1,301 passed / 12 skipped |
| Frontend, npm test | 89 passed | 91 passed |
| Frontend build | Passed after npm ci | Passed |
| scripts/e2e.py | 26 passed | 27 passed |

The handoff recorded 1,300 passes and 13 skips. Test totals were 1,313 throughout. Skip variation is not a performance improvement. Only the final run recorded individual reasons in [backend.txt](backend.txt). No PostgreSQL validation. No Torch or physical inference test. The new browser test covers the walkthrough and the two added frontend tests cover the calculator. The existing job journal browser test checks persistence of a reversal.

[Independent](independent.json) and [replay](replay.json) passed the five-account validator via scripts/present.ps1 -CheckOnly. present.cmd opened the role menu and exited cleanly on Enter. Browser tests signed in separately without exposing passwords. Clipboard paste and clearing require manual confirmation. [Browser smoke](browser.txt) used separate Edge contexts, blocked service workers and denied browser requests outside each local origin. Both profiles used the offline backend settings. Network interfaces stayed enabled to preserve the running host. The static [brief](brief.html) also opened with Edge offline, with four placement bars and five expandable metric sections.

Reproduce in pact-compute with PYTHONPATH=backend, a throwaway SQLite URL and the locked environment plus psutil. Run python -m pact.platform.slice_study for [openb.json](openb.json). [studies.json](studies.json) contains studies.questions() and the single, without and all sections of layers.ablation() with defaults from pact.platform. The archived register comes from /api/v2/work/compare. No source evidence was overwritten. The brief combines deterministic simulation with previously recorded evidence and identifies what was not rerun.

No new KWOK/KAI deployment, shared-host exercise, real ledger posting or private image job. The other presenters still need their own checks. See [evaluation guide](../../../EVALUATION.md).
