"""Small SVG charts drawn on the server.

No JavaScript chart library is needed, so the page keeps its strict Content Security
Policy. Each bar or point carries a <title>, which the browser shows as a tooltip.
Colours follow the site: orange for the main series, brown for the second one.
Axis text and grid lines take their colours from the stylesheet, so they also work
in the dark theme.
"""
import math
from datetime import timedelta

import pandas as pd
from markupsafe import Markup, escape

from .i18n import t

WIDTH, HEIGHT = 640, 240
LEFT, RIGHT, TOP, BOTTOM = 58, 10, 26, 30
FONT = 13
ORANGE = "#f26b1d"
BROWN = "#9a5b32"


def _scale(value, low, high, out_low, out_high):
    if high == low:
        return (out_low + out_high) / 2
    return out_low + (value - low) * (out_high - out_low) / (high - low)


def _nice_max(value):
    """Round the top of the y axis up to 1, 2, 4, 5 or 8 times a power of ten."""
    if value <= 0:
        return 1
    magnitude = 10 ** math.floor(math.log10(value))
    for factor in (1, 2, 4, 5, 8, 10):
        if value <= factor * magnitude:
            return factor * magnitude
    return 10 * magnitude


def _number(value):
    return f"{value:,.0f}".replace(",", " ") if value >= 1000 else f"{value:g}"


def _y_axis(y_max, unit, width, height, whole=False):
    parts = []
    ticks = 4
    if whole and y_max < ticks:
        ticks = int(y_max)  # counts: never show "1.5 orders"
    for i in range(ticks + 1):
        value = y_max * i / ticks
        y = _scale(value, 0, y_max, height - BOTTOM, TOP)
        parts.append(f'<line class="grid" x1="{LEFT}" x2="{width - RIGHT}" y1="{y:.1f}" y2="{y:.1f}" stroke="#e6ded2"/>')
        parts.append(f'<text x="{LEFT - 6}" y="{y + 4:.1f}" text-anchor="end" font-size="{FONT}">'
                     f'{escape(_number(value))}</text>')
    parts.append(f'<text x="4" y="{FONT}" font-size="{FONT}">{escape(unit)}</text>')
    return parts


def _date_labels(days, start, width, height, slots=None):
    parts = []
    step = max(1, days // 5)
    for d in range(0, days + 1, step):
        if slots:
            x = LEFT + (d + 0.5) * (width - RIGHT - LEFT) / slots
        else:
            x = _scale(d, 0, days, LEFT, width - RIGHT)
        label = (start + timedelta(days=d)).strftime("%d.%m")
        anchor = "end" if x > width - RIGHT - 20 else "middle"
        parts.append(f'<text x="{x:.1f}" y="{height - 8}" text-anchor="{anchor}" font-size="{FONT}">{label}</text>')
    return parts


def _svg(parts, label, width=WIDTH, height=HEIGHT, wide=False, kind=""):
    body = "".join(parts)
    css = ("ch wide" if wide else "ch") + (f" {kind}" if kind else "")
    # Wide charts keep a readable size on a phone and scroll sideways instead of shrinking
    return Markup(
        f'<div class="scroll-x"><svg class="{css}" viewBox="0 0 {width} {height}" role="img" '
        f'aria-label="{escape(label)}" style="font-family: inherit">{body}</svg></div>'
    )


def daily_counts_chart(orders, now, days=30):
    """Orders received and completed per day, as pairs of columns."""
    width, height = 1000, 220
    start = (now - timedelta(days=days - 1)).date()
    index = pd.date_range(start, now.date(), freq="D")
    received = orders["received_at"].dt.normalize().value_counts().reindex(index, fill_value=0)
    done = orders.loc[orders["completed"], "completed_at"].dt.normalize()
    completed = done.value_counts().reindex(index, fill_value=0)
    if received.sum() == 0 and completed.sum() == 0:
        return None

    y_max = _nice_max(max(received.max(), completed.max()))
    parts = _y_axis(y_max, t("buyurtma"), width, height, whole=True)
    slot = (width - RIGHT - LEFT) / len(index)
    bar = max(min(slot * 0.36, 14), 1)
    names = (t("qabul qilindi"), t("tayyor boʻldi"))
    for i, (day, got, done_count) in enumerate(zip(index, received, completed)):
        x = LEFT + i * slot + (slot - 2 * bar - 2) / 2
        for offset, value, color, name in ((0, got, ORANGE, names[0]), (bar + 2, done_count, BROWN, names[1])):
            if value:
                top = _scale(value, 0, y_max, height - BOTTOM, TOP)
                parts.append(f'<rect x="{x + offset:.1f}" y="{top:.1f}" width="{bar:.1f}" '
                             f'height="{height - BOTTOM - top:.1f}" rx="2" fill="{color}">'
                             f'<title>{day:%d.%m}: {value} ta {escape(name)}</title></rect>')
    parts += _date_labels(len(index) - 1, start, width, height, slots=len(index))
    return _svg(parts, t("Kunlik qabul qilingan va tayyor boʻlgan buyurtmalar"), width, height, wide=True)


def order_trend_chart(orders, now, value_column, unit, label, multiplier=1, days=30):
    """One dot per completed order (by completion date) with a rolling median line."""
    start = (now - timedelta(days=days)).date()
    data = orders[orders["completed"]].dropna(subset=[value_column])
    data = data[data["completed_at"].dt.date >= start].sort_values("completed_at")
    if data.empty:
        return None

    values = data[value_column] * multiplier
    y_max = _nice_max(float(values.max()))
    parts = _y_axis(y_max, unit, WIDTH, HEIGHT) + _date_labels(days, start, WIDTH, HEIGHT)

    def x_of(ts):
        return _scale((ts - pd.Timestamp(start)).total_seconds() / 86400, 0, days, LEFT, WIDTH - RIGHT)

    rolling = values.rolling(5, min_periods=1).median()
    if len(data) >= 3:
        path = " ".join(
            f"{x_of(ts):.1f},{_scale(v, 0, y_max, HEIGHT - BOTTOM, TOP):.1f}"
            for ts, v in zip(data["completed_at"], rolling)
        )
        parts.append(f'<polyline points="{path}" fill="none" stroke="{BROWN}" stroke-width="2.2" stroke-linejoin="round"/>')
    for ts, v, code in zip(data["completed_at"], values, data["order_code"]):
        x, y = x_of(ts), _scale(v, 0, y_max, HEIGHT - BOTTOM, TOP)
        parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="5" fill="{ORANGE}" stroke="#fff" stroke-width="1.5">'
                     f'<title>№ {escape(code)}, {ts:%d.%m}: {v:.1f} {escape(unit)}</title></circle>')
    return _svg(parts, label, kind="dots")


def weekly_boxes_chart(weekly):
    """Good boxes produced per week (Monday to Sunday), one column per week."""
    if weekly.empty or weekly["good"].sum() == 0:
        return None
    height = 360
    y_max = _nice_max(float(weekly["good"].max()))
    parts = _y_axis(y_max, t("dona"), WIDTH, height)
    slot = (WIDTH - RIGHT - LEFT) / len(weekly)
    bar = slot * 0.62
    for i, row in enumerate(weekly.itertuples()):
        x = LEFT + i * slot + (slot - bar) / 2
        end = row.week + timedelta(days=6)
        if row.good:
            top = _scale(row.good, 0, y_max, height - BOTTOM, TOP)
            tip = t("{start}–{end}: {good} ta sifatli quti, {orders} ta buyurtma, brak {defective}",
                    start=f"{row.week:%d.%m}", end=f"{end:%d.%m}", good=_number(row.good),
                    orders=row.orders, defective=_number(row.defective))
            parts.append(f'<rect x="{x:.1f}" y="{top:.1f}" width="{bar:.1f}" '
                         f'height="{height - BOTTOM - top:.1f}" rx="4" fill="{ORANGE}"><title>{escape(tip)}</title></rect>')
        if i % 2 == len(weekly) % 2 or len(weekly) <= 6:
            parts.append(f'<text x="{x + bar / 2:.1f}" y="{height - 8}" text-anchor="middle" '
                         f'font-size="{FONT}">{row.week:%d.%m}</text>')
    return _svg(parts, t("Haftalik ishlab chiqarilgan sifatli qutilar"), WIDTH, height)


def make_all(orders, now, days=30):
    return {
        "daily": daily_counts_chart(orders, now, days),
        "lead": order_trend_chart(orders, now, "lead_days", t("kun"),
                                  t("Har bir tayyor buyurtmaning muddati"), days=days),
        "defects": order_trend_chart(orders, now, "defect_rate", "%",
                                     t("Har bir tayyor buyurtmadagi brak"), multiplier=100, days=days),
    }
