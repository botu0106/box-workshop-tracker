# Checkpoint 3 – Statistical analysis and decision support (LO5)

| | |
|---|---|
| Repository | `<REPO URL>` |
| Branch | `main` |
| Tag | `checkpoint-3` |
| Full commit hash | the commit tagged `checkpoint-3` (`git rev-parse checkpoint-3`); a commit cannot contain its own hash, so it is recorded in the LMS form and the evidence register |
| Deadline | `<DATE FROM LMS>` |

## Value statement

This component enables **the workshop manager and owner** to **decide which orders to start
first and what lead time to promise a client** by **analysing the orders and stage records
collected by QutiFlow (waits, stage durations, defects) and comparing lead-time models
validated on later orders**, resulting in **a promised date based on the workshop's own
history and a clear view of where orders lose time (waiting for paper or in the queue)**.

## Operational component

`analysis/` – a reproducible pipeline that reads only the QutiFlow database and writes
`analysis_output/report.md`, `results.json` and the figures.

| Part | File | What it does |
|---|---|---|
| Load and prepare | `analysis/data.py` | loads orders and stage records, local time, durations, waits, data provenance, plausibility flags |
| EDA figures | `analysis/plots.py` | labelled bar and line charts: provenance, collection progress, stage durations, lead time by box type, waits, defects, machine hours, model comparison |
| Hypothesis tests | `analysis/stats.py` | normality check → t-test or Mann–Whitney; Wilcoxon (paired); Spearman / Pearson; Kruskal–Wallis |
| Models | `analysis/models.py` | baseline vs linear regression vs random forest, chronological split, bootstrap 95% CI for MAE |
| Report | `analysis/run.py` | writes the report, robustness and sensitivity checks |

Synthetic data (`analysis/synthetic.py`, `--synthetic N`) is used **only in tests** and every
synthetic report carries a warning banner.

## Questions and hypotheses

| # | Question | Test |
|---|---|---|
| H1 | Colour/micro orders: is the wait for offset paper longer than the wait in the queue? | Wilcoxon signed-rank (paired, same orders) |
| H2 | Does the defect rate differ between box types? | Kruskal–Wallis |
| H3 | Does a larger quantity go with a longer lead time? | correlation |
| H4 | Do orders wait longer in the queue when more orders are open at receipt? | Spearman |
| H5 | Does a longer wait for paper go with a longer lead time? | Spearman |
| H6 | Does the number of operators change stage duration? | two-group comparison per stage |

H1 replaces the approved "material in stock" hypothesis – see `docs/data-science/decisions.md` (D1).

## Method notes

- **Unit of analysis.** The order for lead time and defect rate (repeated stage records of one
  order count once); the stage record for stage durations. A press recorded with the glue
  roller counts once (D3).
- **Assumption checks.** Normality (Shapiro–Wilk) decides between parametric and rank tests;
  α = 0.05; results report test, statistic, p-value and group sizes.
- **Leakage.** Model features are only those known at receipt (box type, finishing, quantity,
  open orders). Training orders were all completed before the first test order was received.
  Waits for paper and in the queue are known later and are never features.
- **Uncertainty.** MAE with a bootstrap 95% CI; robustness with other test shares, without
  the first collection week, without extreme lead times and on promptly recorded orders only.
- **Data provenance.** The share of records entered later is measured and every test is
  repeated on promptly recorded orders only (D5).

## Test specification

| | |
|---|---|
| Purpose | the analysis runs on data collected by the system and its statistics are correct |
| Start | `docker compose up -d db` |
| Test command | `python -m pytest -q tests/test_analysis.py tests/test_dashboard.py` |
| Analysis command | `DATABASE_URL="<neon url>" python -m analysis.run` |
| Inputs | orders and stage records in the QutiFlow database |
| Expected output | `analysis_output/report.md`, `results.json`, 8 figures; tests pass |
| Acceptance criteria | data target met; each hypothesis has a test, statistic, p-value and group sizes; best model compared with the baseline with a 95% CI; sensitivity table present |
| Actual result | 126 orders, 115 completed, 726 stage records; all tests pass (`python -m pytest -q`); report, `results.json` and 8 figures generated in `analysis_output/` |

## Results (real data)

Data: 126 orders received 7 Nov – 9 Dec 2026, 115 completed, 726 stage records
(`analysis_output/report.md`, generated 10 Dec 2026 23:28). 675 of 726 stage records (93%) were
entered within a day of the stage starting; 80 orders have every stage record entered within a day.
Orders themselves were often entered after receipt (median 18.6 days), so receipt dates were
filled in from the workshop's information. 44 drying records are excluded from durations (D6).

| # | Result | Evidence | Holds on promptly recorded orders? |
|---|---|---|---|
| H1 | **Supported.** Colour/micro orders wait longer for paper than in the queue: median 3.75 vs 1.0 days; paper wait was longer for all 44 orders | Wilcoxon, W = 0, p < 0.001, n = 44 | too few prompt colour orders to repeat |
| H2 | Defect rate differs by box type (colour 0.12 %, plain and stencil 0.03 %) | Kruskal–Wallis, H = 48.3, p < 0.001, n = 123 | **No** (p = 0.57): depends on records entered later – not a robust finding |
| H3 | No link between quantity and lead time | Pearson r = 0.04, p = 0.68, n = 115 | yes |
| H4 | **Supported.** Orders wait longer in the queue when more orders are open at receipt | Spearman ρ = 0.49, p < 0.001, n = 126 | yes (p < 0.001) |
| H5 | No link between waiting for paper and total lead time | Spearman ρ = −0.08, p = 0.64, n = 41 | too few prompt colour orders |
| H6 | Not testable: every stage was worked by a crew of 2+ (no 1-operator stages) | group sizes 0 vs 12–121 | – |

**Lead-time prediction** (chronological split: 46 training orders, 34 later test orders;
features known at receipt only):

| Model | MAE (days) | 95% CI | Within ±1 day |
|---|---|---|---|
| Baseline – median by box type | 1.12 | 0.87–1.37 | 53% |
| Linear regression | **0.92** | 0.74–1.10 | 65% |
| Random forest | 0.99 | 0.76–1.23 | 65% |

Linear regression is 17.4% better than the baseline (target 15%: met), but the confidence
intervals overlap. In the five robustness checks the **random forest beats the baseline every
time** (MAE 0.52–0.99 vs 0.51–1.54), while linear regression is worse than the baseline with a
40% test share (2.19 vs 1.54). The random forest is therefore the more reliable choice.
The strongest feature is the number of open orders at receipt, recomputed from the collected
receipt and completion times (D5 note in `analysis/data.py`).

## Decision output for the manager

1. **Order offset paper on the day of the deposit.** For colour and micro orders the wait for
   paper (median 3.75 days) is the largest single delay before work starts.
2. **Promise dates from the workload, not a fixed number.** Queue time rises with the number of
   open orders (ρ = 0.49); the estimate on the new-order form uses this and is right to within
   ±1 day for about two orders in three, against one in two for a fixed per-type figure.
3. **Quantity does not change the promise.** Larger orders did not take longer (r = 0.04).
4. **Record drying at the real time** from now on, so its duration can be analysed.

## Substantive change since Checkpoint 2

- Hypothesis tests, models, figures and the report run on real collected data.
- Waits split into paper and queue (D1); routes corrected with the manager (D2–D4).
- Data provenance and a prompt-only sensitivity check (D5).

## Known limitations

- About one month of data from one workshop; results describe this workshop only.
- Part of the records was entered later from the workshop's information, and receipt dates
  were often filled in after the event (median 18.6 days later). Lead time and queue waits rely
  on these dates. The sensitivity check shows that H2 (defects) depends on the later records.
- Drying was recorded as a fixed 24 hours, so drying time is not analysed (D6).
- All stages were worked by a crew of 2+, so the effect of crew size (H6) cannot be tested.
- Paper arrival is recorded only from 9 Dec 2026 onwards or when it was known.

## AI assistance

Claude (Anthropic) helped write the analysis code, tests and this document. Every result was
checked by running the tests and the pipeline on the real database; the numbers above are
copied from the generated report, not written by hand.
