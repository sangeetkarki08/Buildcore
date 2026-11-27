"""PO delivery quantities: one place for the arithmetic, used by every tracker screen, report and alert.

Pure functions only (no database), so they can be tested on their own (tests/test_delivery_math.py) and every screen
shows the same figures. engine/web/delivery.py reads the records and calls these.

    ordered          the PO line's quantity now (after revisions)
    received         sum of posted GRN lines' received quantity
    accepted         sum of posted GRN lines' accepted quantity (a return to the vendor already lowers it)
    rejected         sum of posted GRN lines' rejected quantity
    dispatched       sum of dispatch notes that are not cancelled
    in_transit       max(0, dispatched - received)
    short_closed     sum of line short-closes
    pending          max(0, ordered - accepted - short_closed)       rejected quantity stays pending until
    over_delivered   max(0, accepted - ordered)                       replaced or short-closed
    delivered_to_site  accepted, or (two-stage) what transfers have brought to the site's store
"""
from datetime import date, timedelta

EPS = 1e-6

STATUSES = ("cancelled", "short_closed", "delivered", "over_delivered", "partially_delivered", "in_transit",
            "not_delivered")


def _f(x):
    try:
        return float(x or 0)
    except (TypeError, ValueError):
        return 0.0


def _r(x):
    return round(x + 0.0, 4)


def line_totals(ordered, grns=(), dispatched=0, short_closed=0, returned=0, two_stage=False, to_site=0,
                po_status="approved"):
    """grns: [(received, accepted, rejected)] of POSTED GRN lines. Returns the quantities and the status."""
    ordered = _f(ordered)
    received = sum(_f(g[0]) for g in grns)
    accepted = sum(_f(g[1]) for g in grns)
    rejected = sum(_f(g[2]) for g in grns)
    dispatched = _f(dispatched)
    short_closed = _f(short_closed)
    t = {
        "ordered": _r(ordered), "received": _r(received), "accepted": _r(accepted), "rejected": _r(rejected),
        "dispatched": _r(dispatched), "in_transit": _r(max(0.0, dispatched - received)),
        "short_closed": _r(short_closed), "returned": _r(_f(returned)),
        "pending": _r(max(0.0, ordered - accepted - short_closed)),
        "over_delivered": _r(max(0.0, accepted - ordered)),
        "two_stage": bool(two_stage),
    }
    t["delivered_to_site"] = _r(min(_f(to_site), accepted)) if two_stage else t["accepted"]
    t["at_central_store"] = _r(max(0.0, accepted - t["delivered_to_site"])) if two_stage else 0.0
    t["status"] = line_status(t, po_status)
    return t


def line_status(t, po_status="approved"):
    """The brief's priority order: cancelled, short-closed, delivered, over-delivered, partial, in transit, not yet."""
    if po_status == "cancelled":
        return "cancelled"
    if t["pending"] <= EPS and t["short_closed"] > EPS:
        return "short_closed"
    if t["over_delivered"] > EPS:
        return "over_delivered"
    if t["pending"] <= EPS:
        return "delivered"
    if t["accepted"] > EPS:
        return "partially_delivered"
    if t["in_transit"] > EPS:
        return "in_transit"
    return "not_delivered"


def schedule_or_default(lots, ordered, po_delivery_date):
    """The delivery lots [(qty, 'YYYY-MM-DD')], or one lot for the whole quantity on the PO's delivery date."""
    lots = [(_f(q), d) for q, d in (lots or []) if d]
    if lots:
        return sorted(lots, key=lambda x: x[1])
    return [(_f(ordered), po_delivery_date)] if po_delivery_date else []


def check_schedule(lots, ordered):
    """Error text, or None when the lots add up to the ordered quantity and each lot is above zero."""
    if any(_f(q) <= EPS for q, _d in lots):
        return "Every lot needs a quantity above zero."
    if any(not d for _q, d in lots):
        return "Every lot needs an expected date."
    total = sum(_f(q) for q, _d in lots)
    if abs(total - _f(ordered)) > 1e-4:
        return "The lots add up to %s but the PO line is for %s." % (_r(total), _r(_f(ordered)))
    return None


def overdue(lots, accepted, short_closed, today, grace_days=0):
    """Cumulative overdue on date `today` (YYYY-MM-DD).

    due_by_today = sum of lots whose expected date + grace days is before today. The line is overdue when
    accepted + short-closed is less than that. days = from the oldest lot not yet covered; qty = what is late.
    Also returns the next expected date of a lot not yet covered."""
    accepted, short_closed = _f(accepted), _f(short_closed)
    covered = accepted + short_closed
    t = date.fromisoformat(today)
    g = timedelta(days=int(grace_days or 0))
    due, cum, oldest_unmet, nxt = 0.0, 0.0, None, None
    for q, d in lots:
        cum += q
        exp = date.fromisoformat(d)
        if cum > covered + EPS and nxt is None and exp + g >= t:
            nxt = d                       # the first lot not covered yet that is still on time
        if exp + g < t:
            due = cum
            if cum > covered + EPS and oldest_unmet is None:
                oldest_unmet = exp
    late_qty = max(0.0, due - covered)
    if late_qty <= EPS:
        return {"overdue": False, "days": 0, "qty": 0.0, "due_by_today": _r(due), "next_expected": nxt}
    return {"overdue": True, "days": (t - oldest_unmet).days, "qty": _r(late_qty), "due_by_today": _r(due),
            "next_expected": nxt}


def ageing_bucket(days, is_overdue, not_yet_due_label="Not yet due"):
    if not is_overdue:
        return not_yet_due_label
    if days <= 7:
        return "1-7"
    if days <= 30:
        return "8-30"
    if days <= 60:
        return "31-60"
    return "60+"


def header_rollup(lines):
    """PO header figures from its lines (each a dict from line_totals plus rate and overdue)."""
    ordered = sum(l["ordered"] for l in lines)
    accepted = sum(min(l["accepted"], l["ordered"]) for l in lines)
    val_ordered = sum(l["ordered"] * _f(l.get("rate")) for l in lines)
    val_accepted = sum(min(l["accepted"], l["ordered"]) * _f(l.get("rate")) for l in lines)
    open_lines = [l for l in lines if l["status"] not in ("delivered", "short_closed", "over_delivered", "cancelled")]
    if lines and all(l["status"] == "cancelled" for l in lines):
        st = "cancelled"
    elif not open_lines and lines:
        st = "received"
    elif any(l["accepted"] > EPS for l in lines):
        st = "partially_received"
    else:
        st = "approved"
    return {"delivery_status": st, "pending_value": round(sum(l["pending"] * _f(l.get("rate")) for l in lines), 2),
            "overdue_lines": sum(1 for l in lines if (l.get("overdue") or {}).get("overdue")),
            "pct_qty": round(100 * accepted / ordered, 1) if ordered > EPS else 0.0,
            "pct_value": round(100 * val_accepted / val_ordered, 1) if val_ordered > EPS else 0.0}
