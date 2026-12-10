"""Load the collected data from PostgreSQL and build the analysis datasets.

Two datasets are built:
- stages: one row per recorded production stage (duration, defects, machine...)
- orders: one row per order, with only the information known when the order
  was received (the prediction features) plus its outcomes (lead time, defect rate).
"""
import pandas as pd

# A stage shorter than this was almost certainly entered after the fact without
# real times (e.g. started and finished one minute apart), so its duration is not used.
MIN_PLAUSIBLE_STAGE_MINUTES = 5

TABLE_QUERIES = {
    "orders": """
        SELECT o.order_id, o.order_code, b.code AS box_code, b.name AS box_type,
               o.quantity, o.received_at, o.promised_date, o.paper_arrived_at,
               o.finishing, o.glued, o.open_orders_at_receipt, o.completed_at, o.created_at
        FROM orders o JOIN box_types b USING (box_type_id)
    """,
    "stages": """
        SELECT se.stage_event_id, se.order_id, s.code AS stage_code, s.name AS stage,
               m.code AS machine, m.machine_type AS machine_name, se.started_at, se.finished_at, se.operators,
               se.boxes_completed, se.boxes_defective, se.entry_mode, se.created_at
        FROM stage_events se
        JOIN stages s USING (stage_id)
        LEFT JOIN machines m USING (machine_id)
    """,
}


def load_tables(conn):
    """Read orders and stage events from the database into DataFrames."""
    tables = {}
    for name, sql in TABLE_QUERIES.items():
        with conn.cursor() as cur:
            cur.execute(sql)
            rows = [dict(r) for r in cur.fetchall()]
            columns = [c.name for c in cur.description]
        tables[name] = pd.DataFrame(rows, columns=columns)
    return tables


def _to_local(series):
    """Timestamps from the database -> Tashkent time without timezone."""
    series = pd.to_datetime(series)
    if series.dt.tz is not None:
        series = series.dt.tz_convert("Asia/Tashkent").dt.tz_localize(None)
    return series


COMBINED_STEP = "Kleyval + press"
# Records made within this many days of the event count as "recorded promptly"
PROMPT_DAYS = 1


def build_stages(tables):
    stages = tables["stages"].copy()
    for col in ("started_at", "finished_at", "created_at"):
        stages[col] = _to_local(stages[col])
    stages["duration_hours"] = (
        (stages["finished_at"] - stages["started_at"]).dt.total_seconds() / 3600
    )
    stages["duration_plausible"] = stages["duration_hours"] * 60 >= MIN_PLAUSIBLE_STAGE_MINUTES
    # Drying is recorded as a fixed 24 hours (the workshop's rule), not measured, so it is left
    # out of every duration analysis.
    stages["duration_measured"] = stages["stage_code"] != "DRYING"
    # Provenance: how long after the stage started its record was made. The entry_mode flag
    # is set when a record is first saved; this delay is measured for every record.
    stages["entry_delay_hours"] = (
        (stages["created_at"] - stages["started_at"]).dt.total_seconds() / 3600
    )
    stages["defect_rate"] = stages["boxes_defective"] / stages["boxes_completed"].where(
        stages["boxes_completed"] > 0
    )
    # The glue roller and the press run together and are recorded as one step: the press
    # record is a copy of the glue roller's times. It counts for machine hours (both
    # machines run), but stage-level figures use the step once, named "Kleyval + press".
    mount_starts = set(zip(
        stages.loc[stages["stage_code"] == "MOUNT", "order_id"],
        stages.loc[stages["stage_code"] == "MOUNT", "started_at"],
    ))
    press_starts = set(zip(
        stages.loc[stages["stage_code"] == "PRESS", "order_id"],
        stages.loc[stages["stage_code"] == "PRESS", "started_at"],
    ))
    keys = list(zip(stages["order_id"], stages["started_at"]))
    stages["linked_press"] = pd.Series(
        [code == "PRESS" and key in mount_starts for code, key in zip(stages["stage_code"], keys)],
        index=stages.index, dtype=bool,
    )
    merged_mount = pd.Series(
        [code == "MOUNT" and key in press_starts for code, key in zip(stages["stage_code"], keys)],
        index=stages.index, dtype=bool,
    )
    stages.loc[merged_mount, "stage"] = COMBINED_STEP
    return stages


def steps(stages):
    """Stage records as the workshop sees them: a linked press is part of "Kleyval + press"."""
    return stages[~stages["linked_press"]]


# Colour and micro boxes are printed on offset paper ordered for every order
PAPER_BOX_TYPES = ("OFFSET", "MICRO")


def _days(delta):
    return delta.dt.total_seconds() / 86400


def build_orders(tables, stages=None):
    """One row per order with features known at receipt and its outcomes.

    lead_days   = completed_at - received_at (only for completed orders)
    defect_rate = all defective boxes recorded on the order's stages / ordered quantity.
                  The order is the unit, so repeated stage records of one order
                  count once (as the Module Leader asked).
    """
    if stages is None:
        stages = build_stages(tables)
    orders = tables["orders"].copy()
    for col in ("received_at", "completed_at", "created_at", "paper_arrived_at"):
        orders[col] = _to_local(orders[col])
    orders["completed"] = orders["completed_at"].notna()
    orders["lead_days"] = (
        (orders["completed_at"] - orders["received_at"]).dt.total_seconds() / 86400
    )
    per_order = stages.groupby("order_id").agg(
        first_start=("started_at", "min"),
        stages_recorded=("stage_event_id", "count"),
        stages_finished=("finished_at", "count"),
        boxes_defective=("boxes_defective", "sum"),
        late_entries=("entry_mode", lambda s: (s == "end_of_day").sum()),
        max_entry_delay_hours=("entry_delay_hours", "max"),
    ).reset_index()
    orders = orders.merge(per_order, on="order_id", how="left")
    for col in ("stages_recorded", "stages_finished", "boxes_defective", "late_entries"):
        orders[col] = orders[col].fillna(0).astype(int)
    # The wait before the first stage, split in two. Both are known only after receipt,
    # so they explain delays and are never used as prediction features.
    #   paper_wait_days: colour and micro orders, receipt -> offset paper arrived
    #   queue_wait_days: ready to start -> first stage started; "ready" is the paper arrival
    #                    for colour and micro orders and the receipt for the others (their
    #                    corrugated board is almost always in stock). Unknown when the paper
    #                    arrival of a colour or micro order was not recorded.
    paper_type = orders["box_code"].isin(PAPER_BOX_TYPES)
    orders["start_wait_days"] = _days(orders["first_start"] - orders["received_at"])
    orders["paper_wait_days"] = _days(orders["paper_arrived_at"] - orders["received_at"]).where(paper_type)
    ready = orders["received_at"].where(~paper_type, orders["paper_arrived_at"])
    orders["queue_wait_days"] = _days(orders["first_start"] - ready)
    orders["defect_rate"] = (orders["boxes_defective"] / orders["quantity"]).where(
        orders["stages_finished"] > 0
    )
    # An order counts as recorded promptly when every stage record was made within a day of
    # the stage starting. Used for the sensitivity check: do the results hold without the
    # stage records restored later? How long after receipt the order itself was entered is
    # reported separately (order_entry_delay_days).
    orders["order_entry_delay_days"] = _days(orders["created_at"] - orders["received_at"])
    orders["recorded_promptly"] = orders["max_entry_delay_hours"].fillna(0) <= PROMPT_DAYS * 24
    # Open orders at receipt, recomputed from the collected receipt and completion times.
    # The value stored when an order is saved is wrong for orders entered after their
    # receipt, because the orders before them may not have been entered yet. Only orders
    # received before and not completed by this receipt count, so the value is the one
    # known at receipt and is safe as a prediction feature.
    orders["open_orders_stored"] = orders["open_orders_at_receipt"]
    orders["open_orders_at_receipt"] = open_orders_at_receipt(orders)
    return orders.sort_values("received_at").reset_index(drop=True)


def open_orders_at_receipt(orders):
    """For each order: other orders already received and not yet completed at its receipt."""
    received = orders["received_at"].to_numpy()
    completed = orders["completed_at"].to_numpy()
    counts = []
    for i, at in enumerate(received):
        before = received <= at
        still_open = pd.isna(completed) | (completed > at)
        before[i] = False
        counts.append(int((before & still_open).sum()))
    return pd.Series(counts, index=orders.index, dtype=int)


def entry_delay_buckets(stages):
    """Stage records by how long after the stage started they were entered."""
    delay = stages["entry_delay_hours"]
    buckets = {
        "within 2 hours": delay <= 2,
        "within 1 day": (delay > 2) & (delay <= 24),
        "within 1 week": (delay > 24) & (delay <= 24 * 7),
        "more than 1 week": delay > 24 * 7,
    }
    return {name: int(mask.sum()) for name, mask in buckets.items()}


def data_quality(orders, stages):
    """Counts reported at the top of the analysis report."""
    return {
        "orders": int(len(orders)),
        "completed_orders": int(orders["completed"].sum()),
        "stage_records": int(len(stages)),
        "finished_stages": int(stages["finished_at"].notna().sum()),
        "implausible_durations": int(
            (stages["finished_at"].notna() & ~stages["duration_plausible"]).sum()
        ),
        "orders_started": int(orders["start_wait_days"].notna().sum()),
        "paper_arrivals_recorded": int(orders["paper_wait_days"].notna().sum()),
        "entry_delay": entry_delay_buckets(stages),
        "drying_records_not_measured": int((stages["stage_code"] == "DRYING").sum()),
        "orders_recorded_promptly": int(orders["recorded_promptly"].sum()),
        "order_entry_delay_median_days": (
            round(float(orders["order_entry_delay_days"].median()), 2) if len(orders) else None
        ),
        "open_orders_stored_differs": int(
            (orders["open_orders_stored"] != orders["open_orders_at_receipt"]).sum()
        ),
        "late_entry_share": (
            round(float((stages["entry_mode"] == "end_of_day").mean()), 3) if len(stages) else None
        ),
        "first_order": f"{orders['received_at'].min():%Y-%m-%d %H:%M}" if len(orders) else None,
        "last_order": f"{orders['received_at'].max():%Y-%m-%d %H:%M}" if len(orders) else None,
    }
