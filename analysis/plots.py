"""Figures for the analysis report. Each function saves one PNG and returns its path,
or None when there is not enough data for that figure."""
from pathlib import Path

import matplotlib

matplotlib.use("Agg")  # no screen needed
import matplotlib.pyplot as plt  # noqa: E402

from .data import steps as data_steps  # noqa: E402

BLUE = "#257de0"
ORANGE = "#f47230"
GRID = "#e5e5e5"
TEXT = "#333333"


def _style(ax, title, xlabel, ylabel):
    ax.set_title(title, loc="left", fontsize=12, color=TEXT)
    ax.set_xlabel(xlabel, color=TEXT)
    ax.set_ylabel(ylabel, color=TEXT)
    ax.grid(axis="y", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)


def _save(fig, out_dir, name):
    path = Path(out_dir) / name
    fig.tight_layout(rect=(0, 0.045, 1, 1))  # room for the subtitle line
    fig.savefig(path, dpi=150)
    plt.close(fig)
    return str(path)


def _subtitle(fig, text):
    """One plain sentence under the title saying how to read the chart."""
    fig.text(0.01, 0.005, text, fontsize=8.5, color="#666666", ha="left", va="bottom")


def _hbars(ax, labels, values, counts=None, fmt="{:.1f}", colors=None, unit=""):
    """Horizontal bars, largest on top, each labelled with its value (and n)."""
    order = sorted(range(len(values)), key=lambda k: values[k])
    labels = [labels[k] for k in order]
    values = [values[k] for k in order]
    counts = [counts[k] for k in order] if counts is not None else None
    colors = [colors[k] for k in order] if colors is not None else BLUE
    ax.barh(labels, values, color=colors, height=0.6)
    top = max(values) if values else 1
    for y, v in enumerate(values):
        text = fmt.format(v) + unit + (f"   (n = {counts[y]})" if counts is not None else "")
        ax.text(v + top * 0.01, y, text, va="center", color=TEXT, fontsize=9)
    ax.set_xlim(0, top * 1.35)
    ax.grid(axis="x", color=GRID, linewidth=0.8)
    ax.grid(axis="y", visible=False)


def collection_progress(stages, orders, out_dir):
    if orders.empty:
        return None
    per_day = orders.set_index("received_at").resample("D")["order_id"].count().cumsum()
    fig, ax = plt.subplots(figsize=(7, 3.6))
    ax.plot(per_day.index, per_day.values, color=BLUE, linewidth=2)
    ax.annotate(f"{int(per_day.iloc[-1])} orders", (per_day.index[-1], per_day.iloc[-1]),
                textcoords="offset points", xytext=(-60, 6), color=TEXT, fontsize=9)
    _style(ax, "How many orders were collected over time", "Date the order was received",
           "Orders (running total)")
    fig.autofmt_xdate()
    _subtitle(fig, "Each order counted on the day it was received.")
    return _save(fig, out_dir, "01_collection_progress.png")


def stage_durations(stages, out_dir):
    data = data_steps(stages)
    data = data[data["duration_plausible"] & data["duration_measured"]]
    summary = data.groupby("stage")["duration_hours"].agg(["median", "count"])
    summary = summary[summary["count"] >= 2]
    if summary.empty:
        return None
    fig, ax = plt.subplots(figsize=(8, 4.4))
    _hbars(ax, list(summary.index), list(summary["median"]), list(summary["count"]), unit=" h")
    _style(ax, "How long each stage usually takes", "Hours (median of finished stages)", "")
    _subtitle(fig, "Median, so a few stages left running overnight do not distort it. "
                   "Drying is not shown: it was recorded as a fixed 24 hours, not measured.")
    return _save(fig, out_dir, "02_stage_durations.png")


def lead_time_by_box_type(orders, out_dir):
    done = orders[orders["completed"]]
    summary = done.groupby("box_type")["lead_days"].agg(["median", "count"])
    if summary.empty:
        return None
    fig, ax = plt.subplots(figsize=(7, 3.8))
    _hbars(ax, list(summary.index), list(summary["median"]), list(summary["count"]), unit=" days")
    _style(ax, "How long an order takes, by box type", "Days from receipt to completion (median)", "")
    _subtitle(fig, "Completed orders only.")
    return _save(fig, out_dir, "03_lead_time_by_box_type.png")


def waits_before_start(orders, out_dir):
    """Where orders wait before the first stage: for paper, or in the queue."""
    paper_type = orders["box_code"].isin(("OFFSET", "MICRO"))
    parts = [
        ("Colour / micro: waiting for paper", orders.loc[paper_type, "paper_wait_days"], ORANGE),
        ("Colour / micro: waiting in the queue", orders.loc[paper_type, "queue_wait_days"], BLUE),
        ("Plain / stencil: waiting in the queue", orders.loc[~paper_type, "queue_wait_days"], BLUE),
    ]
    parts = [(label, values.dropna(), color) for label, values, color in parts if values.notna().sum() >= 2]
    if not parts:
        return None
    fig, ax = plt.subplots(figsize=(8, 3.4))
    labels = [p[0] for p in parts]
    _hbars(ax, labels, [float(p[1].median()) for p in parts], [len(p[1]) for p in parts],
           colors=[p[2] for p in parts], unit=" days")
    _style(ax, "Where orders wait before work starts", "Days (median)", "")
    _subtitle(fig, "Queue = from the moment work could start (paper arrived, or order received) "
                   "to the first stage.")
    return _save(fig, out_dir, "04_waits_before_start.png")


def defect_rate_by_box_type(orders, out_dir):
    data = orders.dropna(subset=["defect_rate"])
    if data.empty:
        return None
    summary = data.groupby("box_type")["defect_rate"].agg(["mean", "count"])
    fig, ax = plt.subplots(figsize=(7, 3.8))
    _hbars(ax, list(summary.index), list(100 * summary["mean"]), list(summary["count"]),
           fmt="{:.2f}", unit=" %")
    _style(ax, "How many boxes are defective, by box type", "Defective boxes, % of the order (mean)", "")
    _subtitle(fig, "All defects recorded on an order's stages, divided by the ordered quantity.")
    return _save(fig, out_dir, "05_defect_rate_by_box_type.png")


def machine_busy_hours(stages, out_dir):
    data = stages[stages["duration_plausible"] & stages["machine"].notna()]
    if data.empty:
        return None
    names = data["machine"]
    if "machine_name" in data:
        names = names + " " + data["machine_name"].fillna("")
    hours = data.assign(label=names).groupby("label")["duration_hours"].sum()
    fig, ax = plt.subplots(figsize=(8, 4))
    _hbars(ax, list(hours.index), list(hours.values), fmt="{:.0f}", unit=" h")
    _style(ax, "Which machines were busy longest", "Recorded working hours, whole period", "")
    _subtitle(fig, "Sum of stage durations on each machine. Glue roller and press run together.")
    return _save(fig, out_dir, "06_machine_busy_hours.png")


def predicted_vs_actual(evaluation, out_dir):
    """Compare the models by their average error on the test orders."""
    if evaluation.get("status") != "ok":
        return None
    results = evaluation["results"]
    names = list(results)
    mae = [results[n]["MAE"] for n in names]
    low = [results[n]["MAE"] - results[n]["MAE_95_CI"][0] for n in names]
    high = [results[n]["MAE_95_CI"][1] - results[n]["MAE"] for n in names]
    best = evaluation["best_model"]
    fig, ax = plt.subplots(figsize=(8, 3.4))
    colors = [ORANGE if n == best else "#9dbfe9" for n in names]
    ax.barh(names, mae, xerr=[low, high], color=colors, height=0.55,
            error_kw={"ecolor": "#555555", "capsize": 4, "linewidth": 1})
    top = max(m + h for m, h in zip(mae, high))
    for y, n in enumerate(names):
        ax.text(mae[y] + high[y] + top * 0.02, y,
                f"{mae[y]:.2f} days · {100 * results[n]['within_1_day']:.0f}% within ±1 day",
                va="center", color=TEXT, fontsize=9)
    ax.set_xlim(0, top * 1.7)
    ax.invert_yaxis()
    ax.grid(axis="x", color=GRID, linewidth=0.8)
    ax.grid(axis="y", visible=False)
    _style(ax, "Which lead-time prediction is most accurate", "Average error on test orders, days "
           "(lower is better)", "")
    _subtitle(fig, f"Orange = best ({best}). Lines show the 95% confidence interval. "
                   f"Test: {evaluation['test_orders']} later orders, trained on earlier ones.")
    return _save(fig, out_dir, "07_model_comparison.png")


def data_provenance(stages, out_dir):
    """How long after each stage started its record was entered."""
    from .data import entry_delay_buckets
    buckets = entry_delay_buckets(stages)
    if not sum(buckets.values()):
        return None
    fig, ax = plt.subplots(figsize=(7, 3.6))
    names, counts = list(buckets), list(buckets.values())
    ax.bar(names, counts, color=[BLUE, BLUE, ORANGE, ORANGE], width=0.6)
    for x, c in enumerate(counts):
        ax.text(x, c, str(c), ha="center", va="bottom", fontsize=9)
    _style(ax, "How soon stage records were entered", "Time between the stage starting and its record",
           "Stage records")
    _subtitle(fig, "Blue = entered the same day; orange = entered later from the workshop's information.")
    return _save(fig, out_dir, "00_data_provenance.png")


def make_all(orders, stages, evaluation, out_dir):
    Path(out_dir).mkdir(parents=True, exist_ok=True)
    figures = [
        data_provenance(stages, out_dir),
        collection_progress(stages, orders, out_dir),
        stage_durations(stages, out_dir),
        lead_time_by_box_type(orders, out_dir),
        waits_before_start(orders, out_dir),
        defect_rate_by_box_type(orders, out_dir),
        machine_busy_hours(stages, out_dir),
        predicted_vs_actual(evaluation, out_dir),
    ]
    return [f for f in figures if f]
