from datetime import timedelta

import psycopg2
from flask import Blueprint, render_template, request, redirect, url_for, flash, abort, g

from . import activity, services
from .i18n import t
from .auth import login_required, owner_required
from .db import get_db
from .services import ORDER_SELECT
from .validation import (
    local_now, to_local,
    validate_order, validate_stage_event, validate_stage_start, validate_stage_finish,
    validate_paper_arrival,
)

bp = Blueprint("main", __name__)

# Box types that may get lamination or lacquer, and the stage each choice adds
FINISHING_BOX_TYPES = {"OFFSET", "MICRO"}
FINISHING_STAGES = {"laminate": "LAMINATE", "lacquer": "LACQUER"}
FINISHING_LABELS = {"none": "Pardozsiz", "laminate": "Laminatsiya", "lacquer": "Lak"}

# Box types printed on offset paper. The paper is ordered for every order after the
# client's deposit, so these orders wait for it before printing can start.
PAPER_BOX_TYPES = {"OFFSET", "MICRO"}

# The glue roller and the press run together, without a break, with the same crew.
# The manager records them as one step; both stages get the same times.
COMBINED_NAME = "Kleyval + press"

# A start or finish recorded this long after it happened counts as a late entry
LATE_ENTRY = timedelta(minutes=15)

# ---------- Helpers ----------

def get_box_types():
    cur = get_db().cursor()
    cur.execute("SELECT box_type_id, code, name FROM box_types ORDER BY box_type_id;")
    return cur.fetchall()


def get_machines():
    cur = get_db().cursor()
    cur.execute(
        "SELECT machine_id, code, machine_type FROM machines WHERE active ORDER BY code;"
    )
    return cur.fetchall()


def get_stage_machine_pairs():
    cur = get_db().cursor()
    cur.execute("SELECT stage_id, machine_id FROM stage_machines;")
    return cur.fetchall()


def get_order(order_id):
    cur = get_db().cursor()
    cur.execute(ORDER_SELECT + " WHERE o.order_id = %s;", (order_id,))
    order = cur.fetchone()
    if order is None:
        abort(404)
    return order


def get_route(order):
    """The order's stages in workshop order, each with its recorded event (if any).

    Lamination and lacquering appear only when the client chose them;
    gluing is skipped for boxes that lock with tabs.
    """
    cur = get_db().cursor()
    cur.execute(
        """
        SELECT s.stage_id, s.code, s.name, r.position,
               se.stage_event_id, se.started_at, se.finished_at,
               se.boxes_completed, se.boxes_defective, se.operators,
               m.code AS machine_code, m.machine_type,
               (SELECT array_agg(m2.machine_type ORDER BY m2.code)
                  FROM stage_machines sm2 JOIN machines m2 ON m2.machine_id = sm2.machine_id
                 WHERE sm2.stage_id = s.stage_id) AS stage_machines
        FROM box_type_routes r
        JOIN stages s ON s.stage_id = r.stage_id
        LEFT JOIN stage_events se ON se.stage_id = r.stage_id AND se.order_id = %s
        LEFT JOIN machines m ON m.machine_id = se.machine_id
        WHERE r.box_type_id = %s
        ORDER BY r.position;
        """,
        (order["order_id"], order["box_type_id"]),
    )
    skipped = {code for choice, code in FINISHING_STAGES.items() if choice != order["finishing"]}
    if not order["glued"]:
        skipped.add("GLUING")
    return merge_glue_press([stage for stage in cur.fetchall() if stage["code"] not in skipped])


def merge_glue_press(route):
    """Show the glue roller and the press as one step when they are recorded together.

    They are linked while the press has not been started on its own: either nothing is
    recorded yet, or both have the same start time. Older orders where the two were
    recorded separately keep two steps. The merged step keeps the press under "press".
    """
    mount = next((stage for stage in route if stage["code"] == "MOUNT"), None)
    press = next((stage for stage in route if stage["code"] == "PRESS"), None)
    if mount is None or press is None:
        return route
    if press["started_at"]:
        linked = press["started_at"] == mount["started_at"]
    else:
        linked = not mount["finished_at"]
    if not linked:
        return route
    machines = (mount["stage_machines"] or []) + (press["stage_machines"] or [])
    merged = {**mount, "name": COMBINED_NAME, "press": press, "stage_machines": machines}
    return [merged if stage is mount else stage for stage in route if stage is not press]


def record_start(order, stage, started_at, now, source):
    """Start a stage; a merged glue roller + press step starts both stages."""
    mode = entry_mode_for(started_at, now)
    services.start_stage(order["order_id"], stage["stage_id"], single_machine_for(stage["stage_id"]),
                         started_at, mode, g.user["username"], source=source)
    press = stage.get("press")
    if press and not press["started_at"]:
        services.start_stage(order["order_id"], press["stage_id"], single_machine_for(press["stage_id"]),
                             started_at, mode, g.user["username"], source=source)


def record_finish(order, stage, data, now, source):
    """Finish a stage and do what follows from it.

    A merged glue roller + press step finishes both stages with the same times; defects
    are recorded once, on the glue roller. When offset printing finishes, drying starts
    at that moment, so the manager only has to mark when the print is dry.
    """
    late = now - data["finished_at"] > LATE_ENTRY
    services.finish_stage(stage["stage_event_id"], data, late=late)
    press = stage.get("press")
    if press:
        event_id = press["stage_event_id"]
        if event_id is None:
            event_id = services.start_stage(
                order["order_id"], press["stage_id"], single_machine_for(press["stage_id"]),
                stage["started_at"], entry_mode_for(to_local(stage["started_at"]), now),
                g.user["username"], source=source,
            )
        services.finish_stage(event_id, {**data, "boxes_defective": 0}, late=late)
    if stage["code"] == "OFFSET":
        route = get_route(order)
        drying = next((s for s in route if s["code"] == "DRYING" and not s["started_at"]), None)
        if drying:
            services.start_stage(order["order_id"], drying["stage_id"], None, data["finished_at"],
                                 entry_mode_for(data["finished_at"], now), g.user["username"], source=source)


def routes_by_type():
    """Stage names of every box type in workshop order, for the live preview in the order form."""
    cur = get_db().cursor()
    cur.execute(
        """
        SELECT b.code AS box_code, s.code, s.name
        FROM box_type_routes r
        JOIN box_types b ON b.box_type_id = r.box_type_id
        JOIN stages s ON s.stage_id = r.stage_id
        ORDER BY b.code, r.position;
        """
    )
    routes = {}
    for row in cur.fetchall():
        steps = routes.setdefault(row["box_code"], [])
        if row["code"] == "PRESS" and steps and steps[-1]["code"] == "MOUNT":
            steps[-1]["name"] = t(COMBINED_NAME)
            continue
        steps.append({"code": row["code"], "name": t(row["name"])})
    return routes


def route_data():
    """Routes for the order form preview and which box types have hand gluing."""
    routes = routes_by_type()
    glue_codes = sorted(code for code, steps in routes.items() if any(s["code"] == "GLUING" for s in steps))
    return {"routes": routes, "glue_codes": glue_codes}


def glue_locked(order):
    """Gluing can be switched on or off until the order is completed or gluing is recorded."""
    if order["completed_at"]:
        return True
    cur = get_db().cursor()
    cur.execute(
        """
        SELECT 1 FROM stage_events se JOIN stages s ON s.stage_id = se.stage_id
        WHERE se.order_id = %s AND s.code = 'GLUING';
        """,
        (order["order_id"],),
    )
    return cur.fetchone() is not None


def find_stage(route, stage_id):
    for stage in route:
        if stage["stage_id"] == stage_id:
            return stage
    abort(404)


def single_machine_for(stage_id):
    """The machine of a stage when exactly one machine can do it, else None."""
    machines = [p["machine_id"] for p in get_stage_machine_pairs() if p["stage_id"] == stage_id]
    return machines[0] if len(machines) == 1 else None


def entry_mode_for(event_time, now):
    """A record made more than LATE_ENTRY after the event counts as entered later."""
    return "realtime" if now - event_time <= LATE_ENTRY else "end_of_day"


def to_input_datetime(value):
    """Format a timestamp for an <input type="datetime-local">."""
    return to_local(value).strftime("%Y-%m-%dT%H:%M") if value else ""


def now_input():
    return local_now().strftime("%Y-%m-%dT%H:%M")


def form_with_user():
    """Copy the submitted form and set entered_by to the logged-in user."""
    form = request.form.to_dict()
    form["entered_by"] = g.user["username"]
    return form


# ---------- Basic pages ----------

@bp.route("/health")
def health():
    cur = get_db().cursor()
    cur.execute("SELECT COUNT(*) AS n FROM box_types;")
    n = cur.fetchone()["n"]
    return {"status": "ok", "box_types": n}


@bp.route("/")
def index():
    """Public home page; signed-in users go straight to the overview."""
    if g.user:
        return redirect(url_for("main.overview"))
    return render_template("home.html")


# ---------- Order cards (list and overview) ----------

def promise_flag(order, today):
    """How urgent the promised date is: (css class, text) or None."""
    if not order["promised_date"] or order["completed_at"]:
        return None
    days = (order["promised_date"] - today).days
    if days < 0:
        return ("red", t("Muddat oʻtdi · {date}", date=order["promised_date"].strftime("%d.%m")))
    if days == 0:
        return ("red", t("Muddat: bugun"))
    if days == 1:
        return ("red", t("Muddat: ertaga"))
    return ("gray", t("Muddat: {date}", date=order["promised_date"].strftime("%d.%m")))


def paper_wait_days(order, started, now):
    """Days a colour or micro order has waited for its paper so far, or None.

    Shown only until the paper arrives or work starts (a forgotten paper mark
    must not keep the order flagged).
    """
    if (order["box_code"] not in PAPER_BOX_TYPES or order["paper_arrived_at"]
            or order["completed_at"] or started):
        return None
    return max(0, (now - to_local(order["received_at"])).days)


def order_card(order, now=None):
    """An order with what the list and overview show about its progress."""
    now = now or local_now()
    route = get_route(order)
    done = sum(1 for stage in route if stage["finished_at"])
    flags = []
    flag = promise_flag(order, now.date())
    if flag:
        flags.append(flag)
    started = any(stage["started_at"] for stage in route)
    paper_wait = paper_wait_days(order, started, now)
    if paper_wait is not None:
        flags.append(("yellow", t("Qogʻoz kutilmoqda · {n} kun", n=paper_wait)))
    card = {
        **order,
        "paper_wait": paper_wait,
        "total": len(route),
        "done": done,
        "percent": round(100 * done / len(route)) if route else 0,
        "started": started,
        "next_up": next((stage["name"] for stage in route if not stage["finished_at"]), None),
        "flags": flags,
    }
    if order["completed_at"]:
        card["lead_days"] = (order["completed_at"] - order["received_at"]).total_seconds() / 86400
    return card


# ---------- Overview ----------

@bp.route("/home")
@login_required
def overview():
    now = local_now()
    today = now.date()
    cur = get_db().cursor()
    cur.execute(ORDER_SELECT + " WHERE o.completed_at IS NULL ORDER BY o.received_at;")
    open_cards = [order_card(o, now) for o in cur.fetchall()]

    cur.execute(
        """
        SELECT COUNT(*) AS n, COALESCE(SUM(quantity), 0) AS boxes FROM orders
        WHERE (completed_at AT TIME ZONE 'Asia/Tashkent')::date = %s;
        """,
        (today,),
    )
    done_today = cur.fetchone()

    cur.execute(
        """
        SELECT COUNT(DISTINCT o.order_id) AS orders,
               COALESCE(SUM(o.quantity), 0) AS boxes,
               COALESCE(SUM(d.defective), 0) AS defective
        FROM orders o
        LEFT JOIN (SELECT order_id, SUM(boxes_defective) AS defective
                   FROM stage_events GROUP BY order_id) d USING (order_id)
        WHERE o.completed_at >= now() - INTERVAL '7 days';
        """
    )
    week = cur.fetchone()
    week["good"] = max(0, week["boxes"] - week["defective"])
    week["defect_pct"] = round(100 * week["defective"] / week["boxes"], 1) if week["boxes"] else None

    cur.execute(ORDER_SELECT + " WHERE o.completed_at IS NOT NULL ORDER BY o.completed_at DESC LIMIT 3;")
    recent_done = [order_card(o, now) for o in cur.fetchall()]

    due = [c for c in open_cards if c["promised_date"] and (c["promised_date"] - today).days <= 1]
    waiting = [c for c in open_cards if c["paper_wait"] is not None and c not in due]
    attention = sorted(due, key=lambda c: c["promised_date"]) + waiting

    return render_template(
        "overview.html",
        now=now,
        kpi={"open": len(open_cards), "done_today": done_today, "due": len(due),
             "not_started": sum(1 for c in open_cards if not c["started"])},
        machines=activity.machines_now(),
        attention=attention,
        week=week,
        recent_done=recent_done,
        feed=activity.recent(limit=6),
    )


# ---------- Orders ----------

LIST_PAGE_SIZE = 30


# Sorting of the order list: field -> column. Only these values reach the SQL.
SORT_COLUMNS = {"received": "o.received_at", "completed": "o.completed_at"}
# Default order per tab: open orders oldest first (they wait longest), the others newest first
SORT_DEFAULTS = {"open": ("received", "asc"), "done": ("completed", "desc"), "all": ("received", "desc")}


def list_sort(tab, args):
    """Sort field and direction from the address, checked against the allowed values.

    Open orders have no completion time, so they sort only by receipt.
    """
    field, direction = SORT_DEFAULTS[tab]
    if args.get("sort") in SORT_COLUMNS and not (tab == "open" and args.get("sort") == "completed"):
        field = args["sort"]
    if args.get("dir") in ("asc", "desc"):
        direction = args["dir"]
    return field, direction


@bp.route("/orders")
@login_required
def list_orders():
    """Orders in work (default), completed orders or all orders, with search by number and sorting."""
    tab = request.args.get("tab", "open")
    if tab not in ("open", "done", "all"):
        tab = "open"
    query = (request.args.get("q") or "").strip()
    try:
        page = max(1, int(request.args.get("page", 1)))
    except ValueError:
        page = 1

    search, params = "", []
    if query:
        search = " AND o.order_code ILIKE %s"
        params.append(f"%{query}%")
    status = {"open": " AND o.completed_at IS NULL", "done": " AND o.completed_at IS NOT NULL", "all": ""}[tab]
    sort, direction = list_sort(tab, request.args)
    # Orders not completed yet go last when sorting by completion; ties keep a stable order
    order_by = (f" ORDER BY {SORT_COLUMNS[sort]} {direction.upper()} NULLS LAST,"
                f" o.received_at {direction.upper()}, o.order_id {direction.upper()}")

    cur = get_db().cursor()
    cur.execute(
        """
        SELECT COUNT(*) FILTER (WHERE o.completed_at IS NULL) AS open,
               COUNT(*) FILTER (WHERE o.completed_at IS NOT NULL) AS done,
               COUNT(*) AS all
        FROM orders o WHERE TRUE""" + search + ";",
        params,
    )
    counts = cur.fetchone()
    total = counts[tab]
    pages = max(1, -(-total // LIST_PAGE_SIZE))
    page = min(page, pages)
    cur.execute(
        ORDER_SELECT + " WHERE TRUE" + status + search + order_by + " LIMIT %s OFFSET %s;",
        params + [LIST_PAGE_SIZE, (page - 1) * LIST_PAGE_SIZE],
    )
    now = local_now()
    cards = [order_card(order, now) for order in cur.fetchall()]
    return render_template(
        "orders.html", cards=cards, counts=counts, tab=tab, q=query, page=page, pages=pages,
        sort=sort, direction=direction, sort_default=SORT_DEFAULTS[tab],
    )


@bp.route("/orders/done")
@login_required
def done_orders():
    """Old address of the completed orders list."""
    return redirect(url_for("main.list_orders", tab="done", q=request.args.get("q") or None))


@bp.route("/orders/new", methods=["GET", "POST"])
@login_required
def new_order():
    box_types = get_box_types()
    finishing_ids = {b["box_type_id"] for b in box_types if b["code"] in FINISHING_BOX_TYPES}
    errors, form = {}, {}

    if request.method == "POST":
        form = form_with_user()
        valid_ids = {b["box_type_id"] for b in box_types}
        data, errors = validate_order(form, valid_ids, finishing_ids)

        if not errors:
            try:
                new_id = services.create_order(data, source="web_form")
                flash(t("№ {code} buyurtma saqlandi.", code=data["order_code"]), "success")
                return redirect(url_for("main.order_detail", order_id=new_id))
            except psycopg2.errors.UniqueViolation:
                errors["order_code"] = t("Bunday raqamli buyurtma allaqachon mavjud.")

    finishing_codes = sorted(FINISHING_BOX_TYPES)
    return render_template(
        "order_form.html",
        box_types=box_types, finishing_codes=finishing_codes, paper_codes=sorted(PAPER_BOX_TYPES),
        errors=errors, form=form,
        **route_data(),
    )


@bp.route("/orders/<int:order_id>")
@login_required
def order_detail(order_id):
    order = get_order(order_id)
    route = get_route(order)
    for stage in route:
        stage["minutes"] = (
            int((stage["finished_at"] - stage["started_at"]).total_seconds() // 60)
            if stage["finished_at"] else None
        )
    now = local_now()
    end = to_local(order["completed_at"]) if order["completed_at"] else now
    started = any(stage["started_at"] for stage in route)
    return render_template(
        "order_detail.html",
        paper_wait=paper_wait_days(order, started, now),
        ask_paper=needs_paper_time(order, route),
        order=order,
        route=route,
        done=sum(1 for stage in route if stage["finished_at"]),
        current=next((stage for stage in route if not stage["finished_at"]), None),
        finishing_label=t(FINISHING_LABELS[order["finishing"]]),
        promise=promise_flag(order, now.date()),
        days_so_far=(end - to_local(order["received_at"])).total_seconds() / 86400,
        defective=sum(stage["boxes_defective"] or 0 for stage in route),
        now_str=now_input(),
    )


def needs_paper_time(order, route):
    """A colour or micro order whose paper arrival is not recorded and printing has not started."""
    printing = next((stage for stage in route if stage["code"] == "OFFSET"), None)
    return (order["box_code"] in PAPER_BOX_TYPES and not order["paper_arrived_at"]
            and not order["completed_at"] and printing is not None and not printing["started_at"])


def apply_paper_time(form, data, box_types, route, errors):
    """Read the optional paper arrival time of an order being edited into data.

    Only colour and micro orders have one; it cannot be after printing started.
    """
    paper_ids = {b["box_type_id"] for b in box_types if b["code"] in PAPER_BOX_TYPES}
    if data.get("box_type_id") not in paper_ids:
        data["paper_arrived_at"] = None
        return
    printing = next((s for s in route if s["code"] == "OFFSET" and s["started_at"]), None)
    arrived, error = validate_paper_arrival(
        form, data.get("received_at"), latest=to_local(printing["started_at"]) if printing else None,
    )
    if error:
        errors["paper_arrived_at"] = error
    data["paper_arrived_at"] = arrived


@bp.route("/orders/<int:order_id>/paper", methods=["POST"])
@login_required
def paper_arrived(order_id):
    """Mark that the offset paper of a colour or micro order has arrived (now or at a given time)."""
    order = get_order(order_id)
    back = url_for("main.order_detail", order_id=order_id)
    if not needs_paper_time(order, get_route(order)):
        flash(t("Bu buyurtma uchun qogʻoz vaqtini belgilab boʻlmaydi."), "warning")
        return redirect(back)
    form = request.form.to_dict()
    if not form.get("paper_arrived_at"):
        form["paper_arrived_at"] = now_input()
    arrived, error = validate_paper_arrival(form, to_local(order["received_at"]))
    if error:
        flash(error, "danger")
        return redirect(back)
    services.set_paper_arrival(order_id, arrived, g.user["username"])
    flash(t("Qogʻoz kelgani belgilandi."), "success")
    return redirect(back)


@bp.route("/orders/<int:order_id>/edit", methods=["GET", "POST"])
@login_required
def edit_order(order_id):
    order = get_order(order_id)
    box_types = get_box_types()
    finishing_ids = {b["box_type_id"] for b in box_types if b["code"] in FINISHING_BOX_TYPES}

    cur = get_db().cursor()
    cur.execute(
        "SELECT COUNT(*) AS n, MAX(boxes_completed) AS max_boxes FROM stage_events WHERE order_id = %s;",
        (order_id,),
    )
    recorded = cur.fetchone()
    # The route depends on box type and finishing, so they are fixed once a stage is recorded
    route_locked = recorded["n"] > 0
    glue_fixed = glue_locked(order)
    errors = {}

    if request.method == "POST":
        form = form_with_user()
        if route_locked:
            form["box_type_id"] = str(order["box_type_id"])
            form["finishing"] = order["finishing"]
        if glue_fixed:
            form["glued"] = "yes" if order["glued"] else "no"
        data, errors = validate_order(form, {b["box_type_id"] for b in box_types}, finishing_ids)
        apply_paper_time(form, data, box_types, get_route(order), errors)

        if not errors and recorded["max_boxes"] and data["quantity"] < recorded["max_boxes"]:
            errors["quantity"] = t(
                "Soni bosqichlarda kiritilgan tayyor qutilardan ({n}) kam boʻlishi mumkin emas.",
                n=recorded["max_boxes"],
            )
        if not errors and order["completed_at"] and data["received_at"] > to_local(order["completed_at"]):
            errors["received_at"] = t("Qabul qilingan vaqt buyurtma tayyor boʻlgan vaqtdan keyin boʻlishi mumkin emas.")

        if not errors:
            try:
                services.update_order(order_id, data)
                flash(t("Buyurtma yangilandi."), "success")
                # Turning gluing off may leave nothing more to do
                updated = get_order(order_id)
                if services.complete_if_all_finished(updated, get_route(updated), g.user["username"]):
                    flash(t("№ {code} buyurtma tayyor!", code=updated["order_code"]), "success")
                return redirect(url_for("main.order_detail", order_id=order_id))
            except psycopg2.errors.UniqueViolation:
                errors["order_code"] = t("Bunday raqamli buyurtma allaqachon mavjud.")
            except psycopg2.IntegrityError:
                flash(t("Maʼlumotlar bazasi bu oʻzgarishni qabul qilmadi. Qiymatlarni tekshiring."), "danger")
    else:
        form = {
            "order_code": order["order_code"],
            "box_type_id": str(order["box_type_id"]),
            "quantity": str(order["quantity"]),
            "received_at": to_input_datetime(order["received_at"]),
            "promised_date": order["promised_date"].isoformat() if order["promised_date"] else "",
            "finishing": order["finishing"],
            "glued": "yes" if order["glued"] else "no",
            "paper_arrived_at": to_input_datetime(order["paper_arrived_at"]),
        }

    return render_template(
        "order_form.html",
        box_types=box_types, finishing_codes=sorted(FINISHING_BOX_TYPES), paper_codes=sorted(PAPER_BOX_TYPES),
        errors=errors, form=form, editing=order, route_locked=route_locked, glue_locked=glue_fixed,
        **route_data(),
    )


@bp.route("/orders/<int:order_id>/delete", methods=["POST"])
@owner_required
def delete_order(order_id):
    order = get_order(order_id)
    services.delete_order(order_id)
    flash(t("№ {code} buyurtma oʻchirildi.", code=order["order_code"]), "success")
    return redirect(url_for("main.list_orders"))


@bp.route("/stages/<int:stage_event_id>/delete", methods=["POST"])
@login_required
def delete_stage_event(stage_event_id):
    order_id = services.delete_stage_event(stage_event_id)
    if order_id is None:
        abort(404)
    flash(t("Bosqich yozuvi oʻchirildi."), "success")
    return redirect(url_for("main.order_detail", order_id=order_id))


@bp.route("/orders/<int:order_id>/reopen", methods=["POST"])
@login_required
def reopen_order(order_id):
    conn = get_db()
    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE orders SET completed_at = NULL, completed_by = NULL
            WHERE order_id = %s
            RETURNING order_id;
            """,
            (order_id,),
        )
        if cur.fetchone() is None:
            abort(404)
    conn.commit()
    flash(t("Buyurtma qayta ochildi."), "success")
    return redirect(url_for("main.order_detail", order_id=order_id))


# ---------- Stages: start and finish ----------

@bp.route("/orders/<int:order_id>/stages/<int:stage_id>/start", methods=["GET", "POST"])
@login_required
def start_stage(order_id, stage_id):
    order = get_order(order_id)
    stage = find_stage(get_route(order), stage_id)
    back = url_for("main.order_detail", order_id=order_id)

    if order["completed_at"] or stage["started_at"]:
        flash(t("Bu bosqich allaqachon boshlangan."), "warning")
        return redirect(back)

    ask_paper = stage["code"] == "OFFSET" and needs_paper_time(order, get_route(order))
    if request.method == "GET":
        return render_template("stage_start.html", order=order, stage=stage, now_str=now_input(),
                               ask_paper=ask_paper)

    now = local_now()
    started_at, error = validate_stage_start(request.form, to_local(order["received_at"]), now)
    if error:
        flash(error, "danger")
        return redirect(back)
    if ask_paper:
        # Optional: left empty when the manager does not know; the time is never guessed
        arrived, error = validate_paper_arrival(request.form, to_local(order["received_at"]), now,
                                                latest=started_at)
        if error:
            flash(error, "danger")
            return redirect(url_for("main.start_stage", order_id=order_id, stage_id=stage_id))
        if arrived:
            services.set_paper_arrival(order_id, arrived, g.user["username"])

    try:
        record_start(order, stage, started_at, now, source="web_form")
    except psycopg2.errors.UniqueViolation:
        flash(t("Bu bosqich allaqachon boshlangan."), "warning")
    return redirect(back)


@bp.route("/orders/<int:order_id>/stages/<int:stage_id>/finish", methods=["GET", "POST"])
@login_required
def finish_stage(order_id, stage_id):
    order = get_order(order_id)
    stage = find_stage(get_route(order), stage_id)
    back = url_for("main.order_detail", order_id=order_id)

    if not stage["started_at"] or stage["finished_at"]:
        flash(t("Bu bosqichni hozir tugatib boʻlmaydi."), "warning")
        return redirect(back)

    errors = {}
    form = {"boxes_completed": str(order["quantity"]), "boxes_defective": "0"}

    if request.method == "POST":
        form = request.form.to_dict()
        now = local_now()
        data, errors = validate_stage_finish(form, to_local(stage["started_at"]), order["quantity"], now)

        if not errors:
            record_finish(order, stage, data, now, source="web_form")
            if services.complete_if_all_finished(order, get_route(order), g.user["username"]):
                flash(t("Barcha bosqichlar tugadi. № {code} buyurtma tayyor!", code=order["order_code"]), "success")
            else:
                flash(t("{stage}: tugatildi.", stage=t(stage["name"])), "success")
            return redirect(back)

    return render_template(
        "stage_finish.html", order=order, stage=stage, errors=errors, form=form,
    )


# ---------- Stages: correcting a recorded stage ----------

@bp.route("/stages/<int:stage_event_id>/edit", methods=["GET", "POST"])
@login_required
def edit_stage_event(stage_event_id):
    cur = get_db().cursor()
    cur.execute(
        """
        SELECT se.*, s.name AS stage_name, s.code AS stage_code,
               o.order_code, o.received_at AS order_received_at,
               EXISTS (SELECT 1 FROM stage_events p JOIN stages ps ON ps.stage_id = p.stage_id
                       WHERE ps.code = 'PRESS' AND p.order_id = se.order_id
                         AND p.started_at = se.started_at) AS has_press
        FROM stage_events se
        JOIN stages s USING (stage_id)
        JOIN orders o USING (order_id)
        WHERE se.stage_event_id = %s;
        """,
        (stage_event_id,),
    )
    stage = cur.fetchone()
    if stage is None:
        abort(404)
    linked_press = stage["stage_code"] == "MOUNT" and stage["has_press"]
    if linked_press:
        stage["stage_name"] = COMBINED_NAME

    machines = get_machines()
    pairs = get_stage_machine_pairs()
    allowed_pairs = {(p["stage_id"], p["machine_id"]) for p in pairs}
    allowed_ids = {p["machine_id"] for p in pairs if p["stage_id"] == stage["stage_id"]}
    machines_for_stage = [m for m in machines if m["machine_id"] in allowed_ids]

    errors = {}

    if request.method == "POST":
        # Order and stage cannot be changed on edit; the editor is the logged-in user
        form = form_with_user()
        form["order_id"] = str(stage["order_id"])
        form["stage_id"] = str(stage["stage_id"])

        data, errors = validate_stage_event(
            form,
            {stage["order_id"]: to_local(stage["order_received_at"])},
            {stage["stage_id"]},
            {m["machine_id"] for m in machines},
            allowed_pairs=allowed_pairs,
        )

        if not errors:
            data["stage_event_id"] = stage_event_id
            conn = get_db()
            try:
                with conn.cursor() as cur2:
                    cur2.execute(
                        """
                        UPDATE stage_events
                        SET machine_id      = %(machine_id)s,
                            started_at      = %(started_at)s,
                            finished_at     = %(finished_at)s,
                            operators       = %(operators)s,
                            boxes_completed = %(boxes_completed)s,
                            boxes_defective = %(boxes_defective)s,
                            entry_mode      = %(entry_mode)s,
                            updated_by      = %(entered_by)s,
                            updated_at      = now()
                        WHERE stage_event_id = %(stage_event_id)s;
                        """,
                        data,
                    )
                conn.commit()
                if linked_press:
                    services.update_linked_press(stage["order_id"], stage["started_at"], data)
                flash(t("Bosqich yangilandi."), "success")
                return redirect(url_for("main.order_detail", order_id=stage["order_id"]))
            except psycopg2.IntegrityError:
                conn.rollback()
                flash(t("Maʼlumotlar bazasi bu oʻzgarishni qabul qilmadi. Qiymatlarni tekshiring."), "danger")
    else:
        form = {
            "machine_id": str(stage["machine_id"]) if stage["machine_id"] else "",
            "operators": str(stage["operators"]) if stage["operators"] else "",
            "started_at": to_input_datetime(stage["started_at"]),
            "finished_at": to_input_datetime(stage["finished_at"]),
            "boxes_completed": "" if stage["boxes_completed"] is None else str(stage["boxes_completed"]),
            "boxes_defective": "" if stage["boxes_defective"] is None else str(stage["boxes_defective"]),
            "entry_mode": stage["entry_mode"],
        }

    return render_template(
        "stage_edit.html",
        stage=stage, machines_for_stage=machines_for_stage,
        errors=errors, form=form,
    )
