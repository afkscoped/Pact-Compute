# Carbon-aware vs carbon-agnostic scheduling (2026-12-17)

Digital twin, openb (Alibaba GPU cluster, real trace), 8 nodes, 36 h, offered load 0.5, grid NESO GB recorded October 2025 (real trace), half-hourly. 20 seeds, paired (same jobs and grid for both policies). Deferrable = batch and training; slack 6 h (deadline = arrival + slack + runtime). Power model calibrated:cal-0e03699719. Light configuration chosen for a laptop; see the script docstring.

| Measure | Result |
|---|---|
| CO2 attributable to jobs saved | 4.65 % (95 % CI 3.57 to 5.78 %) |
| Same, absolute | 0.41 kg (95 % CI 0.27 to 0.56 kg) per run |
| Whole-fleet CO2 saved (incl. idle draw) | 3.76 % (95 % CI 2.82 to 4.73 %) |
| p95 start delay of deferrable jobs, agnostic | 2.75 h (95 % CI 0.65 to 5.57 h) |
| p95 start delay of deferrable jobs, carbon-aware | 6.80 h (95 % CI 5.60 to 8.79 h) |
| Deadline misses, agnostic | 5.79 % (95 % CI 0.95 to 13.67 %) (641 of 9576) |
| Deadline misses, carbon-aware | 12.28 % (95 % CI 5.20 to 22.52 %) (1272 of 9576) |

Per seed:

| Seed | Grid offset (half hours) | Job CO2 agnostic kg | aware kg | Saved % | p95 delay aware h | Misses agnostic | Misses aware |
|---|---|---|---|---|---|---|---|
| 0 | 878 | 7.693 | 7.391 | 3.93 | 5.07 | 4 | 20 |
| 1 | 120 | 6.931 | 6.580 | 5.06 | 5.41 | 2 | 13 |
| 2 | 1066 | 3.817 | 3.722 | 2.49 | 5.36 | 0 | 4 |
| 3 | 1018 | 15.571 | 14.645 | 5.95 | 5.44 | 2 | 12 |
| 4 | 862 | 2.676 | 2.592 | 3.14 | 5.12 | 0 | 0 |
| 5 | 989 | 4.789 | 4.412 | 7.87 | 6.23 | 0 | 75 |
| 6 | 709 | 22.459 | 22.178 | 1.25 | 23.33 | 463 | 593 |
| 7 | 65 | 6.861 | 6.731 | 1.90 | 9.23 | 51 | 118 |
| 8 | 1064 | 7.500 | 7.317 | 2.44 | 5.39 | 6 | 14 |
| 9 | 369 | 14.040 | 13.829 | 1.50 | 5.50 | 1 | 37 |
| 10 | 1236 | 4.527 | 4.430 | 2.14 | 7.02 | 69 | 68 |
| 11 | 751 | 14.177 | 13.181 | 7.03 | 7.09 | 18 | 82 |
| 12 | 693 | 15.531 | 14.927 | 3.89 | 5.38 | 0 | 1 |
| 13 | 1007 | 8.922 | 7.996 | 10.38 | 5.48 | 0 | 39 |
| 14 | 1055 | 3.071 | 2.840 | 7.52 | 5.35 | 0 | 2 |
| 15 | 212 | 3.003 | 2.947 | 1.86 | 5.05 | 0 | 1 |
| 16 | 747 | 15.562 | 14.487 | 6.91 | 6.46 | 21 | 74 |
| 17 | 985 | 8.887 | 8.232 | 7.37 | 5.48 | 0 | 15 |
| 18 | 806 | 5.938 | 5.665 | 4.60 | 5.44 | 0 | 8 |
| 19 | 70 | 5.381 | 5.065 | 5.87 | 7.17 | 4 | 96 |

Notes: CO2 here is energy x grid intensity without PUE (a constant factor that cancels in the comparison). Job-attributable CO2 is the power above idle; the whole-fleet figure includes idle GPUs, which draw the same under both policies, so it moves less. Deferral is decided once at arrival from the forecast (no hindsight). The twin is a simulation: provenance simulated on real traces.

Finding: the saving is real but small, and it is paid for in delay and deadline misses. Jobs deferred to the same cleanest half hour start together and queue behind each other (herding), so some finish after their deadline even though each plan kept half an hour of margin. The plan does not yet know how much capacity the chosen slot will have; a capacity-aware plan (spreading deferred work over the cleanest slots, as in Radovanovic et al. 2022) is the next step.

References:

- Wiesner, Behnke, Scheinert, Gontarska, Thamsen. Let's Wait Awhile: How Temporal Workload Shifting Can Reduce Carbon Emissions in the Cloud. Middleware 2021.
- Radovanovic et al. Carbon-Aware Computing for Datacenters. IEEE Transactions on Power Systems, 2022.
- Henderson et al. Towards the Systematic Reporting of the Energy and Carbon Footprints of Machine Learning. JMLR 2020.
- Lacoste, Luccioni, Schmidt, Dandres. Quantifying the Carbon Emissions of Machine Learning. 2019 (arXiv:1910.09700).
