"""The signed-in user's own pages: profile, password change and personal settings."""
from flask import Blueprint, flash, g, jsonify, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from . import activity
from .auth import MIN_PASSWORD_LENGTH, login_required
from .db import get_db
from .i18n import LANGUAGES, t
from .validation import local_now

bp = Blueprint("account", __name__)

THEMES = ("light", "dark", "auto")


def _month_counts(username):
    cur = get_db().cursor()
    cur.execute(
        """
        SELECT
          (SELECT COUNT(*) FROM orders
            WHERE entered_by = %(u)s AND created_at >= date_trunc('month', now())) AS orders,
          (SELECT COUNT(*) FROM stage_events
            WHERE entered_by = %(u)s AND created_at >= date_trunc('month', now())) AS stages,
          (SELECT COUNT(*) FROM stage_events
            WHERE updated_by = %(u)s AND updated_at >= date_trunc('month', now()))
        + (SELECT COUNT(*) FROM orders
            WHERE updated_by = %(u)s AND updated_at >= date_trunc('month', now())) AS edits;
        """,
        {"u": username},
    )
    return cur.fetchone()


@bp.route("/profile")
@login_required
def profile():
    return render_template(
        "profile.html",
        counts=_month_counts(g.user["username"]),
        recent=activity.recent(limit=6, username=g.user["username"]),
        errors={},
        password_open=False,
        now=local_now(),
    )


def validate_password_change(form, password_hash):
    errors = {}
    if not check_password_hash(password_hash, form.get("current_password") or ""):
        errors["current_password"] = t("Hozirgi parol notoʻgʻri.")
    new = form.get("new_password") or ""
    if len(new) < MIN_PASSWORD_LENGTH:
        errors["new_password"] = t("Parol kamida {n} ta belgidan iborat boʻlishi kerak.", n=MIN_PASSWORD_LENGTH)
    elif new != (form.get("new_password_confirm") or ""):
        errors["new_password_confirm"] = t("Parollar bir xil emas.")
    return new, errors


@bp.route("/profile/password", methods=["POST"])
@login_required
def change_password():
    conn = get_db()
    with conn.cursor() as cur:
        cur.execute("SELECT password_hash FROM users WHERE user_id = %s;", (g.user["user_id"],))
        current_hash = cur.fetchone()["password_hash"]
    new, errors = validate_password_change(request.form, current_hash)
    if errors:
        return render_template(
            "profile.html",
            counts=_month_counts(g.user["username"]),
            recent=activity.recent(limit=6, username=g.user["username"]),
            errors=errors,
            password_open=True,
            now=local_now(),
        ), 422
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE users SET password_hash = %s, password_changed_at = now() WHERE user_id = %s;",
            (generate_password_hash(new), g.user["user_id"]),
        )
    conn.commit()
    flash(t("Parol oʻzgartirildi."), "success")
    return redirect(url_for("account.profile"))


@bp.route("/settings", methods=["GET", "POST"])
@login_required
def settings():
    if request.method == "POST":
        changes = {}
        if request.form.get("theme") in THEMES:
            changes["theme"] = request.form["theme"]
        if request.form.get("language") in LANGUAGES:
            changes["language"] = request.form["language"]
        for flag in ("menu_collapsed", "compact_cards"):
            if flag in request.form:
                changes[flag] = request.form[flag] == "on"
        if changes:
            _save(changes)
        if request.headers.get("X-Requested-With") == "fetch":
            return jsonify(saved=True, **changes)
        flash(t("Saqlandi"), "success")
        return redirect(url_for("account.settings"))
    return render_template("settings.html")


def _save(changes):
    # Column names come from the fixed lists above, never from the user
    columns = ", ".join(f"{name} = %({name})s" for name in changes)
    conn = get_db()
    with conn.cursor() as cur:
        cur.execute(
            f"UPDATE users SET {columns} WHERE user_id = %(user_id)s;",
            {**changes, "user_id": g.user["user_id"]},
        )
    conn.commit()


@bp.route("/theme/<name>")
def switch_theme(name):
    """Light or dark look on the public pages (home, sign-in, sign-up)."""
    if name in ("light", "dark"):
        session["theme"] = name
        if g.user:
            _save({"theme": name})
    back = request.referrer or ""
    return redirect(back if back.startswith(request.host_url) else url_for("main.index"))


@bp.route("/lang/<code>")
def switch_language(code):
    """Language for visitors who are not signed in (home, sign-in and sign-up pages)."""
    if code in LANGUAGES:
        session["lang"] = code
        if g.user:
            _save({"language": code})
    back = request.referrer or ""
    return redirect(back if back.startswith(request.host_url) else url_for("main.index"))
