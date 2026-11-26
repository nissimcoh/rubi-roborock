"""Turn raw consumable counters + cleaning history into a maintenance plan."""

from __future__ import annotations

import time

DAY = 86400

# key, Hebrew label, work field, left field, unit, resettable, what to do
ITEMS = [
    ("sensor", "ניקוי חיישנים", "sensor_dirty_time", "sensor_time_left", "hours", True,
     "לנגב את החיישנים במטלית יבשה"),
    ("side_brush", "מברשת צד", "side_brush_work_time", "side_brush_time_left", "hours", True,
     "להחליף מברשת צד"),
    ("filter", "מסנן", "filter_work_time", "filter_time_left", "hours", True,
     "להחליף מסנן"),
    ("main_brush", "מברשת ראשית", "main_brush_work_time", "main_brush_time_left", "hours", True,
     "להחליף מברשת ראשית"),
    ("strainer", "מסננת בתחנה", "strainer_work_times", "strainer_time_left", "washes", True,
     "לנקות את מסננת המים בתחנה"),
]


def usage_rates(records: list[dict], now: float | None = None, window_days: int = 30) -> dict:
    """Average usage per day over the last `window_days` (or since the first record)."""
    now = now or time.time()
    since = now - window_days * DAY
    recent = [r for r in records if (r.get("begin") or 0) >= since]
    if not recent:
        return {"hours": 0.0, "washes": 0.0, "times": 0.0, "days": 0}
    span_days = max((now - min(r["begin"] for r in recent)) / DAY, 1.0)
    span_days = min(span_days, window_days)
    hours = sum((r.get("duration") or 0) for r in recent) / 3600
    washes = sum((r.get("wash_count") or 0) for r in recent)
    dust = sum(1 for r in recent if r.get("dust_collected"))
    return {
        "hours": hours / span_days,
        "washes": washes / span_days,
        "times": dust / span_days,
        "days": round(span_days, 1),
        "cleans": len(recent),
    }


def plan(consumables: dict, rates: dict) -> list[dict]:
    out = []
    for key, label, wf, lf, unit, resettable, action in ITEMS:
        work, left = consumables.get(wf), consumables.get(lf)
        if work is None or left is None:
            continue
        if unit == "hours":
            work_u, left_u = work / 3600, left / 3600
        else:
            work_u, left_u = float(work), float(left)
        total = work_u + left_u
        pct = max(0.0, min(100.0, 100 * left_u / total)) if total > 0 else 0.0
        rate = rates.get(unit) or 0
        days_left = (left_u / rate) if (rate > 0 and left_u > 0) else (0 if left_u <= 0 else None)

        if left_u <= 0:
            level = "overdue"
        elif pct < 10 or (days_left is not None and days_left < 7):
            level = "soon"
        elif pct < 25 or (days_left is not None and days_left < 30):
            level = "plan"
        else:
            level = "ok"

        out.append({
            "key": key,
            "label": label,
            "action": action,
            "unit": unit,
            "used": round(work_u, 1),
            "left": round(left_u, 1),
            "total": round(total, 1),
            "percent": round(pct),
            "days_left": None if days_left is None else round(days_left),
            "level": level,
            "resettable": resettable,
        })
    order = {"overdue": 0, "soon": 1, "plan": 2, "ok": 3}
    out.sort(key=lambda i: (order[i["level"]], i["percent"]))
    return out
