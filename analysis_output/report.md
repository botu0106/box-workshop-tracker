# Analysis report

Generated: 2026-12-10T23:28:36

## Data

- Orders: 126 (completed: 115)
- Stage records: 726 (finished: 719)
- Stage durations excluded as implausible (< 5 min): 0
- Orders with at least one stage started: 126
- Colour/micro orders with a recorded paper arrival: 44
- Share of stage records entered later: 0.397
- Drying records left out of duration analysis (recorded as a fixed 24 h, not measured): 44
- Orders recorded promptly (all stage records entered within a day): 80 of 126
- Median delay between receiving an order and entering it: 18.6 days
- Orders whose stored 'open orders at receipt' differed from the value recomputed from the data (the recomputed value is used): 125
- Collection period: 2026-11-07 08:00 – 2026-12-09 15:00

## Data provenance

Stage records by how long after the stage started they were entered:

| Entered | Stage records |
|---|---|
| within 2 hours | 510 |
| within 1 day | 165 |
| within 1 week | 51 |
| more than 1 week | 0 |

Records entered later were restored by the manager after the event. The sensitivity check below repeats the tests without them.

## Hypothesis tests

- **Colour/micro orders: days waiting for paper vs days waiting in the queue (paired)**: Wilcoxon signed-rank, statistic = 0.0, p < 0.001 (significant at α = 0.05). Group sizes: {'orders': 44}.
- **Spearman correlation: days waiting for paper vs lead time (colour/micro)**: Spearman rho, rho = -0.076, p = 0.6379 (not significant at α = 0.05). Group sizes: {'orders': 41}.
- **Spearman correlation: open orders at receipt vs days waiting in the queue**: Spearman rho, rho = 0.487, p < 0.001 (significant at α = 0.05). Group sizes: {'orders': 126}.
- **Order defect rate by box type**: Kruskal-Wallis, statistic = 48.2637, p < 0.001 (significant at α = 0.05). Group sizes: {'Mikro quti / qadoq': 2, 'Oddiy quti': 62, 'Rangli (ofset) quti': 42, 'Trafaret bosmali quti': 19}.
- **Pearson correlation: order quantity vs lead time**: Pearson r, r = 0.038, p = 0.6831 (not significant at α = 0.05). Group sizes: {'orders': 115}.
- **Stage duration (hours), 1 vs 2+ operators: Gofrokarton kesish**: not enough data (group sizes: {'1 operator': 0, '2+ operators': 121}).
- **Stage duration (hours), 1 vs 2+ operators: Kleyval + press**: not enough data (group sizes: {'1 operator': 0, '2+ operators': 120}).
- **Stage duration (hours), 1 vs 2+ operators: Laklash**: not enough data (group sizes: {'1 operator': 0, '2+ operators': 13}).
- **Stage duration (hours), 1 vs 2+ operators: Laminatsiya**: not enough data (group sizes: {'1 operator': 0, '2+ operators': 12}).
- **Stage duration (hours), 1 vs 2+ operators: Ofset bosma**: not enough data (group sizes: {'1 operator': 0, '2+ operators': 44}).
- **Stage duration (hours), 1 vs 2+ operators: Shtamplash / shakl berish**: not enough data (group sizes: {'1 operator': 0, '2+ operators': 115}).
- **Stage duration (hours), 1 vs 2+ operators: Trafaret bosma**: not enough data (group sizes: {'1 operator': 0, '2+ operators': 17}).
- **Stage duration (hours), 1 vs 2+ operators: Yelimlash (qoʻlda)**: not enough data (group sizes: {'1 operator': 0, '2+ operators': 113}).

Tests show association, not cause. With small samples the normality check has little power and a non-significant result does not show that there is no effect.

## Lead-time prediction

Chronological split: 46 training orders (all completed before 2026-11-26 13:00), 34 test orders. Features are only those known at receipt; the waits for paper and in the queue are known later and are therefore not used for prediction.

| Model | MAE (days) | MAE 95% CI | RMSE | Within ±1 day |
|---|---|---|---|---|
| baseline (median by box type) | 1.116 | [0.869, 1.365] | 1.322 | 53% |
| linear regression | 0.922 | [0.736, 1.1] | 1.083 | 65% |
| random forest | 0.992 | [0.755, 1.228] | 1.208 | 65% |

Best model: **linear regression**, 17.4% lower MAE than the baseline (target 15%: met).

## Robustness checks

- test share 20%: best = random forest, MAE = {'baseline (median by box type)': 0.797, 'linear regression': 0.82, 'random forest': 0.524}
- test share 40%: best = random forest, MAE = {'baseline (median by box type)': 1.542, 'linear regression': 2.193, 'random forest': 0.619}
- excluding first collection week: best = linear regression, MAE = {'baseline (median by box type)': 0.513, 'linear regression': 0.471, 'random forest': 0.496}
- promptly recorded orders only: best = random forest, MAE = {'baseline (median by box type)': 0.848, 'linear regression': 0.893, 'random forest': 0.659}
- excluding extreme lead times: best = linear regression, MAE = {'baseline (median by box type)': 1.116, 'linear regression': 0.922, 'random forest': 0.992}

## Sensitivity: promptly recorded orders only

Orders recorded promptly: 80.

| Test | p (all data) | p (prompt only) | Same conclusion |
|---|---|---|---|
| paper_vs_queue_wait | 0.0 | – | not enough prompt data |
| paper_wait_vs_lead_time | 0.6379 | – | not enough prompt data |
| queue_wait_vs_workload | 0.0 | 0.0 | yes |
| defect_rate_by_box_type | 0.0 | 0.5654 | **no** |
| quantity_vs_lead_time | 0.6831 | 0.2165 | yes |

## Figures

![00_data_provenance.png](00_data_provenance.png)
![01_collection_progress.png](01_collection_progress.png)
![02_stage_durations.png](02_stage_durations.png)
![03_lead_time_by_box_type.png](03_lead_time_by_box_type.png)
![04_waits_before_start.png](04_waits_before_start.png)
![05_defect_rate_by_box_type.png](05_defect_rate_by_box_type.png)
![06_machine_busy_hours.png](06_machine_busy_hours.png)
![07_model_comparison.png](07_model_comparison.png)
