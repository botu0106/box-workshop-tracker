"""Statistical tests for the analytical questions in the approved proposal.

Every test checks first whether there is enough data. With too few observations
it returns status "insufficient_data" instead of a p-value, so the report never
shows a result the data cannot support.
"""
import numpy as np
from scipy import stats

from .data import steps

ALPHA = 0.05
MIN_PER_GROUP = 3


def _insufficient(question, counts):
    return {"question": question, "status": "insufficient_data", "group_sizes": counts}


def compare_two_groups(a, b, question, labels=("group A", "group B")):
    """Welch's t-test, or Mann-Whitney U when either group fails a normality check."""
    a, b = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
    a, b = a[~np.isnan(a)], b[~np.isnan(b)]
    counts = {labels[0]: int(len(a)), labels[1]: int(len(b))}
    if len(a) < MIN_PER_GROUP or len(b) < MIN_PER_GROUP:
        return _insufficient(question, counts)

    if np.ptp(np.concatenate([a, b])) == 0:
        return {"question": question, "status": "no_variation", "group_sizes": counts}

    # Shapiro-Wilk needs at least 3 values and some spread; with small samples it has
    # little power, which is stated in the report.
    normal = (
        a.std() > 0 and b.std() > 0
        and stats.shapiro(a).pvalue > ALPHA and stats.shapiro(b).pvalue > ALPHA
    )
    if normal:
        result = stats.ttest_ind(a, b, equal_var=False)
        test = "Welch t-test"
    else:
        result = stats.mannwhitneyu(a, b, alternative="two-sided")
        test = "Mann-Whitney U"

    return {
        "question": question,
        "status": "ok",
        "test": test,
        "group_sizes": counts,
        "means": {labels[0]: round(float(a.mean()), 3), labels[1]: round(float(b.mean()), 3)},
        "medians": {labels[0]: round(float(np.median(a)), 3), labels[1]: round(float(np.median(b)), 3)},
        "statistic": round(float(result.statistic), 4),
        "p_value": round(float(result.pvalue), 4),
        "significant": bool(result.pvalue < ALPHA),
    }


def paper_vs_queue_wait(orders):
    """H1: for colour and micro orders, is the wait for paper longer than the wait in the queue?

    Both waits belong to the same order, so they are compared as pairs (Wilcoxon signed-rank).
    """
    both = orders.dropna(subset=["paper_wait_days", "queue_wait_days"])
    question = "Colour/micro orders: days waiting for paper vs days waiting in the queue (paired)"
    counts = {"orders": int(len(both))}
    if len(both) < 5:
        return _insufficient(question, counts)
    diff = both["paper_wait_days"] - both["queue_wait_days"]
    if (diff == 0).all():
        return {"question": question, "status": "no_variation", "group_sizes": counts}
    result = stats.wilcoxon(both["paper_wait_days"], both["queue_wait_days"])
    return {
        "question": question,
        "status": "ok",
        "test": "Wilcoxon signed-rank",
        "group_sizes": counts,
        "medians": {"paper": round(float(both["paper_wait_days"].median()), 3),
                    "queue": round(float(both["queue_wait_days"].median()), 3)},
        "statistic": round(float(result.statistic), 4),
        "p_value": round(float(result.pvalue), 4),
        "significant": bool(result.pvalue < ALPHA),
    }


def _spearman(x, y, question, label):
    data = np.column_stack([np.asarray(x, dtype=float), np.asarray(y, dtype=float)])
    data = data[~np.isnan(data).any(axis=1)]
    if len(data) < 5:
        return _insufficient(question, {label: int(len(data))})
    if np.ptp(data[:, 0]) == 0 or np.ptp(data[:, 1]) == 0:
        return {"question": question, "status": "no_variation", "group_sizes": {label: int(len(data))}}
    rho, p = stats.spearmanr(data[:, 0], data[:, 1])
    return {
        "question": question,
        "status": "ok",
        "test": "Spearman rho",
        "group_sizes": {label: int(len(data))},
        "rho": round(float(rho), 3),
        "p_value": round(float(p), 4),
        "significant": bool(p < ALPHA),
    }


def queue_wait_vs_workload(orders):
    """Do orders wait longer in the queue when more orders are open at receipt?"""
    return _spearman(orders["open_orders_at_receipt"], orders["queue_wait_days"],
                     "Spearman correlation: open orders at receipt vs days waiting in the queue",
                     "orders")


def defect_rate_by_box_type(orders):
    """Does the order-level defect rate differ between box types? (Kruskal-Wallis)

    The order is the unit of observation, so stages of the same order are not
    counted as independent observations.
    """
    data = orders.dropna(subset=["defect_rate"])
    groups = {name: g["defect_rate"].to_numpy() for name, g in data.groupby("box_type")}
    counts = {name: int(len(v)) for name, v in groups.items()}
    usable = {name: v for name, v in groups.items() if len(v) >= MIN_PER_GROUP}
    question = "Order defect rate by box type"
    if len(usable) < 2:
        return _insufficient(question, counts)
    result = stats.kruskal(*usable.values())
    return {
        "question": question,
        "status": "ok",
        "test": "Kruskal-Wallis",
        "group_sizes": counts,
        "groups_tested": sorted(usable),
        "mean_defect_rate_pct": {k: round(100 * float(v.mean()), 2) for k, v in usable.items()},
        "statistic": round(float(result.statistic), 4),
        "p_value": round(float(result.pvalue), 4),
        "significant": bool(result.pvalue < ALPHA),
    }


def duration_by_operators(stages):
    """Within the same stage, is the duration different with one operator vs two or more?

    Up to Nov 2026 only 1 or 2 could be recorded; urgent orders may now have more,
    so the groups are "1" and "2+" to keep the original question comparable.
    """
    data = steps(stages)
    data = data[data["duration_plausible"] & data["duration_measured"] & data["operators"].notna()]
    results = []
    for stage, g in data.groupby("stage"):
        results.append(compare_two_groups(
            g.loc[g["operators"] == 1, "duration_hours"],
            g.loc[g["operators"] >= 2, "duration_hours"],
            f"Stage duration (hours), 1 vs 2+ operators: {stage}",
            labels=("1 operator", "2+ operators"),
        ))
    return results


def quantity_vs_lead_time(orders):
    """Pearson correlation between order quantity and lead time."""
    done = orders[orders["completed"]].dropna(subset=["lead_days"])
    question = "Pearson correlation: order quantity vs lead time"
    if len(done) < 5:
        return _insufficient(question, {"orders": int(len(done))})
    r, p = stats.pearsonr(done["quantity"], done["lead_days"])
    return {
        "question": question,
        "status": "ok",
        "test": "Pearson r",
        "group_sizes": {"orders": int(len(done))},
        "r": round(float(r), 3),
        "p_value": round(float(p), 4),
        "significant": bool(p < ALPHA),
    }


def paper_wait_vs_lead_time(orders):
    """Colour and micro orders: does a longer wait for paper go with a longer lead time?"""
    done = orders[orders["completed"]]
    return _spearman(done["paper_wait_days"], done["lead_days"],
                     "Spearman correlation: days waiting for paper vs lead time (colour/micro)",
                     "orders")


def run_all(orders, stages):
    return {
        "paper_vs_queue_wait": paper_vs_queue_wait(orders),
        "paper_wait_vs_lead_time": paper_wait_vs_lead_time(orders),
        "queue_wait_vs_workload": queue_wait_vs_workload(orders),
        "defect_rate_by_box_type": defect_rate_by_box_type(orders),
        "duration_by_operators": duration_by_operators(stages),
        "quantity_vs_lead_time": quantity_vs_lead_time(orders),
    }
