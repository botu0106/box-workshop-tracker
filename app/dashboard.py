"""Owner dashboard: current production figures and a lead-time estimate for a new order.

Everything is recalculated from the database on every request, so a record the manager
has just entered shows up immediately.
"""
from datetime import timedelta

import pandas as pd
from flask import Blueprint, jsonify, render_template, request

from analysis import data, forecast

from . import charts
from .auth import login_required
from .db import get_db
from .routes import FINISHING_BOX_TYPES, get_box_types
from .i18n import month_name
from .validation import local_now

bp = Blueprint("dashboard", __name__)


def _bars(series, counts=None, digits=1):
    """Rows for a horizontal bar chart drawn with plain HTML: label, value, width in %."""
    if series.empty:
        return []
    top = float(series.max()) or 1.0
    rows = []
    for label, value in series.items():
        rows.append({
            "label": label,
            "value": round(float(value), digits),
            "width": round(100 * float(value) / top, 1),
            "n": int(counts[label]) if counts is not None else None,
        })
    return rows


PERIODS = (7, 30, 90)


def _change(now_value, before_value):
    """Difference with the previous period, or None when there is nothing to compare."""
    if now_value is None or before_value is None:
        return None
    return round(now_value - before_value, 1)


def _period_figures(orders, start, end):
    done = orders[orders["completed"] & (orders["completed_at"] >= start) & (orders["completed_at"] < end)]
    quantity = float(done["quantity"].sum())
    return {
        "completed": int(len(done)),
        "median_lead_days": round(float(done["lead_days"].median()), 1) if len(done) else None,
        "defect_pct": round(100 * float(done["boxes_defective"].sum()) / quantity, 1) if quantity else None,
    }


def summarise(orders, stages, now, days=30):
    """Figures for the chosen period, each compared with the period just before it."""
    start = now - timedelta(days=days)
    current = _period_figures(orders, start, now + timedelta(minutes=1))
    previous = _period_figures(orders, start - timedelta(days=days), start)

    plausible = stages[stages["finished_at"].notna() & stages["duration_plausible"]]
    # Stage figures count "Kleyval + press" once; machine hours count both machines
    step_rows = data.steps(plausible)
    stage_hours = step_rows.groupby("stage")["duration_hours"]
    finished_steps = data.steps(stages)
    in_period = finished_steps[finished_steps["finished_at"].notna() & (finished_steps["finished_at"] >= start)]
    defects_by_stage = in_period.groupby("stage")["boxes_defective"].sum()
    defects_by_stage = defects_by_stage[defects_by_stage > 0]
    busy = (plausible[plausible["finished_at"] >= start]
            .dropna(subset=["machine_name"]).groupby("machine_name")["duration_hours"].sum())

    return {
        "kpi": {
            **current,
            "completed_change": current["completed"] - previous["completed"],
            "lead_change": _change(current["median_lead_days"], previous["median_lead_days"]),
            "defect_change": _change(current["defect_pct"], previous["defect_pct"]),
            "open": int((~orders["completed"]).sum()),
        },
        "stage_hours": _bars(stage_hours.mean().sort_values(ascending=False), stage_hours.count()),
        "defects": _bars(defects_by_stage.sort_values(ascending=False), digits=0),
        "busy": _bars(busy.sort_values(ascending=False)),
        "late_entry_pct": (
            round(100 * float((stages["entry_mode"] == "end_of_day").mean()), 0) if len(stages) else None
        ),
    }


def production(orders, now, months=6, weeks=12):
    """How many boxes the workshop produced, counted on the day each order was completed.

    good boxes = ordered quantity - defective boxes recorded on the order's stages.
    Only box counts are used: the project stores no prices, so turnover is in pieces.
    """
    done = orders[orders["completed"]].copy()
    done["good"] = (done["quantity"] - done["boxes_defective"]).clip(lower=0)
    done["month"] = done["completed_at"].dt.strftime("%Y-%m")
    done["week"] = (done["completed_at"].dt.normalize()
                    - pd.to_timedelta(done["completed_at"].dt.day_of_week, unit="D")).dt.date

    # Last N calendar months, including months with no completed orders
    month_keys = []
    year, month = now.year, now.month
    for _ in range(months):
        month_keys.append(f"{year:04d}-{month:02d}")
        year, month = (year, month - 1) if month > 1 else (year - 1, 12)
    by_month = done.groupby("month").agg(
        orders=("order_id", "count"), quantity=("quantity", "sum"),
        defective=("boxes_defective", "sum"), good=("good", "sum"),
    ).reindex(month_keys, fill_value=0)
    monthly = [
        {"label": f"{month_name(int(key[5:]))} {key[:4]}", **{k: int(v) for k, v in row.items()}}
        for key, row in by_month.iterrows()
    ]

    this_week = now.date() - timedelta(days=now.weekday())
    week_keys = [this_week - timedelta(weeks=w) for w in range(weeks - 1, -1, -1)]
    weekly = done.groupby("week").agg(
        orders=("order_id", "count"), defective=("boxes_defective", "sum"), good=("good", "sum"),
    ).reindex(week_keys, fill_value=0).rename_axis("week").reset_index()

    current = done[done["month"] == month_keys[0]]
    by_type = current.groupby("box_type").agg(
        orders=("order_id", "count"), good=("good", "sum"),
    ).sort_values("good", ascending=False)

    # Compare like with like: this month so far vs the same days of last month
    # (1-26 November vs 1-26 October), otherwise an unfinished month always looks worse.
    this_month = monthly[0]["good"]
    previous = done[done["month"] == month_keys[1]]
    same_days = int(previous.loc[previous["completed_at"].dt.day <= now.day, "good"].sum())
    return {
        "this_month": this_month,
        "last_month": monthly[1]["good"],
        "same_days_last_month": same_days,
        "day": now.day,
        "change_pct": round(100 * (this_month - same_days) / same_days) if same_days else None,
        "this_month_label": monthly[0]["label"],
        "monthly": monthly,
        "by_type": [{"label": t, "orders": int(r.orders), "good": int(r.good)} for t, r in by_type.iterrows()],
        "weekly_chart": charts.weekly_boxes_chart(weekly),
    }


def _forecast_input(args, box_types):
    """Read the estimate form. Returns (input dict or None, form values to show again)."""
    form = {
        "box_code": args.get("box_code", ""),
        "quantity": args.get("quantity", ""),
        "finishing": args.get("finishing", "none"),
    }
    codes = {b["code"] for b in box_types}
    try:
        quantity = int(form["quantity"])
    except ValueError:
        return None, form
    if form["box_code"] not in codes or quantity <= 0:
        return None, form
    finishing = form["finishing"] if form["box_code"] in FINISHING_BOX_TYPES else "none"
    if finishing not in ("none", "laminate", "lacquer"):
        finishing = "none"
    return {
        "box_code": form["box_code"],
        "quantity": quantity,
        "finishing": finishing,
    }, form


def _load():
    tables = data.load_tables(get_db())
    stages = data.build_stages(tables)
    return data.build_orders(tables, stages), stages


def _estimate(orders, new_order):
    new_order["open_orders_at_receipt"] = int((~orders["completed"]).sum())
    return forecast.predict_lead_time(orders, new_order)


@bp.route("/dashboard")
@login_required
def show():
    orders, stages = _load()
    box_types = get_box_types()
    try:
        days = int(request.args.get("period", 30))
    except ValueError:
        days = 30
    if days not in PERIODS:
        days = 30

    estimate = None
    new_order, form = _forecast_input(request.args, box_types)
    if new_order is not None:
        estimate = _estimate(orders, new_order)

    now = local_now()
    return render_template(
        "dashboard.html",
        days=days,
        periods=PERIODS,
        summary=summarise(orders, stages, now, days),
        trends=charts.make_all(orders, now, days),
        production=production(orders, now),
        box_types=box_types,
        finishing_codes=sorted(FINISHING_BOX_TYPES),
        form=form,
        estimate=estimate,
        overall_median=(round(float(orders.loc[orders["completed"], "lead_days"].median()), 1)
                        if orders["completed"].any() else None),
        estimate_date=(now + timedelta(days=estimate["days"])).date() if estimate and estimate.get("days") is not None else None,
        asked=bool(request.args.get("box_code")),
    )


@bp.route("/dashboard/estimate")
@login_required
def estimate_json():
    """Lead-time estimate for the order form, which asks while the form is being filled in."""
    new_order, _ = _forecast_input(request.args, get_box_types())
    if new_order is None:
        return jsonify(status="invalid"), 422
    orders, _ = _load()
    result = _estimate(orders, new_order)
    return jsonify({k: v for k, v in result.items() if k in ("status", "days", "completed_orders")})
