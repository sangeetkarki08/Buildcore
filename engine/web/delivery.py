"""PO delivery tracking (website only): delivered, in transit and pending for every purchase-order line.

Built on what BuildCore already keeps (po / po_lines, grn / grn_lines with po_line_id, proc_adjust returns, transfers,
mrq -> pr_lines.mrq_line_id -> po_lines.pr_line_id). Nothing in those tables is changed. This module adds:

    web_po_schedule      delivery lots of a PO line (none = one lot for the whole qty on the PO's delivery date)
    web_dispatch(_lines) what the vendor has sent: challan, vehicle, driver, expected arrival
    web_po_shortclose    the rest of ONE line closed, with a reason (BuildCore's own po.close closes a whole PO)
    web_grn_line_note    rejection reason and inspection note of a GRN line
    web_transfer_po      a transfer line that carries PO material from a central store to the site
    web_delivery_seen    alerts already sent (one per line and state)

Quantities are worked out from those records each time they are read (delivery_math.line_totals), so there is
nothing cached that could drift from the GRNs.
"""
from web import delivery_math as M

TABLES = (
    "CREATE TABLE IF NOT EXISTS web_po_schedule(id INTEGER PRIMARY KEY, po_line_id INTEGER, qty REAL, expected_date TEXT, "
    "remarks TEXT, created_by INTEGER, ts TEXT)",
    "CREATE TABLE IF NOT EXISTS web_dispatch(id INTEGER PRIMARY KEY, no TEXT, po_id INTEGER, project_id INTEGER, "
    "vendor_id INTEGER, challan_no TEXT, dispatch_date TEXT, vehicle_no TEXT, driver_name TEXT, driver_phone TEXT, "
    "transporter TEXT, eta TEXT, status TEXT DEFAULT 'in_transit', remarks TEXT, created_by INTEGER, ts TEXT)",
    "CREATE TABLE IF NOT EXISTS web_dispatch_lines(id INTEGER PRIMARY KEY, dispatch_id INTEGER, po_line_id INTEGER, qty REAL)",
    "CREATE TABLE IF NOT EXISTS web_po_shortclose(id INTEGER PRIMARY KEY, po_line_id INTEGER, qty REAL, reason TEXT, "
    "remarks TEXT, approved_by INTEGER, date TEXT, ts TEXT, cancelled INTEGER DEFAULT 0)",
    "CREATE TABLE IF NOT EXISTS web_grn_line_note(grn_line_id INTEGER PRIMARY KEY, reject_reason TEXT, note TEXT, "
    "by_user INTEGER, ts TEXT)",
    "CREATE TABLE IF NOT EXISTS web_transfer_po(id INTEGER PRIMARY KEY, transfer_line_id INTEGER, po_line_id INTEGER, "
    "qty REAL, by_user INTEGER, ts TEXT)",
    "CREATE TABLE IF NOT EXISTS web_delivery_seen(user_id INTEGER, key TEXT, ts TEXT, PRIMARY KEY(user_id, key))",
    "CREATE INDEX IF NOT EXISTS ix_web_po_schedule_line ON web_po_schedule(po_line_id)",
    "CREATE INDEX IF NOT EXISTS ix_web_dispatch_po ON web_dispatch(po_id)",
    "CREATE INDEX IF NOT EXISTS ix_web_dispatch_lines_d ON web_dispatch_lines(dispatch_id)",
    "CREATE INDEX IF NOT EXISTS ix_web_dispatch_lines_l ON web_dispatch_lines(po_line_id)",
    "CREATE INDEX IF NOT EXISTS ix_web_po_shortclose_line ON web_po_shortclose(po_line_id)",
    "CREATE INDEX IF NOT EXISTS ix_web_transfer_po_line ON web_transfer_po(po_line_id)",
    "CREATE INDEX IF NOT EXISTS ix_web_transfer_po_tl ON web_transfer_po(transfer_line_id)",
)

# Procurement > Delivery settings (the over-delivery tolerance stays BuildCore's own over_receipt_pct)
SETTINGS = {
    "dl_grace_days": "0",            # overdue only after the expected date plus these days
    "dl_due_soon_days": "3",         # "due soon" reminder this many days ahead
    "dl_escalate_days": "7",         # overdue this long: also the procurement manager / director
    "dl_transit_grace_days": "2",    # dispatch not received this long after its expected arrival: "stuck"
    "dl_auto_shortclose_pct": "0",   # 0 = off; else a remainder under this % of the line may be closed at receipt
    "dl_require_photo": "1",         # receiving against a PO asks for the challan photo
    "dl_allow_grn_without_po": "1",  # GRNs without a PO stay allowed (shown as "Received without PO")
}
SHORTCLOSE_REASONS = ("vendor_cannot_supply", "requirement_reduced", "rejected_not_replaced", "substitute_ordered", "other")
REJECT_REASONS = ("damaged", "wrong_spec", "short_weight", "expired", "other")
OPEN_PO = ("approved", "partially_received")
SHOWN_PO = ("approved", "partially_received", "received", "closed", "cancelled")

_READY = set()


def ensure(c):
    """The tables and settings of the current company (each statement is safe to repeat). A restore replaces the
    company's data, so the tables are looked for each time (one quick query) rather than remembered."""
    key = getattr(c, "schema", None) or id(c)
    if key in _READY and c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='web_delivery_seen'").fetchone():
        return
    for sql in TABLES:
        c.execute(sql)
    for k, v in SETTINGS.items():
        c.execute("INSERT OR IGNORE INTO settings(key, value) VALUES(?, ?)", (k, v))
    c.commit()
    _READY.add(key)


def settings(c):
    import core
    out = {}
    for k, v in SETTINGS.items():
        try:
            out[k] = float(core.setting(c, k) or v)
        except ValueError:
            out[k] = float(v)
    try:
        out["over_receipt_pct"] = float(core.setting(c, "over_receipt_pct") or 0)
    except ValueError:
        out["over_receipt_pct"] = 0.0
    return out


def _in(ids):
    ids = sorted({int(i) for i in ids if i})
    return ",".join(str(i) for i in ids) or "NULL"


def _table(c, name):
    try:
        return bool(c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone())
    except Exception:
        return False


def lines(c, where="", params=(), today=None):
    """Every shown PO line matching `where` (SQL on po_lines pl / po p), with its delivery figures.

    One query per kind of record for all the lines together, so a tracker of a few thousand lines stays quick."""
    import core
    ensure(c)
    today = today or core.today()
    cfg = settings(c)
    rows = core.q(c, "SELECT pl.id, pl.po_id, pl.material_id, pl.description, pl.qty, pl.unit, pl.rate, pl.vat_rate, "
                     "pl.pr_line_id, pl.boq_item_id, p.no po_no, p.date po_date, p.delivery_date, p.vendor_id, "
                     "p.project_id, p.store_id, p.status po_status, p.revision FROM po_lines pl JOIN po p ON p.id=pl.po_id "
                     "WHERE p.status IN (%s)%s ORDER BY p.date, p.id, pl.id"
                  % (",".join("'%s'" % s for s in SHOWN_PO), (" AND " + where) if where else ""), params)
    if not rows:
        return []
    ids = _in(r["id"] for r in rows)
    grn = {}
    for r in core.q(c, "SELECT gl.po_line_id l, gl.received_qty rec, gl.accepted_qty acc, gl.rejected_qty rej, g.date "
                       "FROM grn_lines gl JOIN grn g ON g.id=gl.grn_id WHERE g.status='posted' AND gl.po_line_id IN (%s)" % ids):
        grn.setdefault(r["l"], []).append(r)
    disp = {r["l"]: r["q"] for r in core.q(
        c, "SELECT dl.po_line_id l, SUM(dl.qty) q FROM web_dispatch_lines dl JOIN web_dispatch d ON d.id=dl.dispatch_id "
           "WHERE d.status<>'cancelled' AND dl.po_line_id IN (%s) GROUP BY dl.po_line_id" % ids)}
    sc = {r["l"]: r["q"] for r in core.q(
        c, "SELECT po_line_id l, SUM(qty) q FROM web_po_shortclose WHERE cancelled=0 AND po_line_id IN (%s) "
           "GROUP BY po_line_id" % ids)}
    ret = {}
    if _table(c, "proc_adjust"):
        ret = {r["l"]: r["q"] for r in core.q(
            c, "SELECT gl.po_line_id l, SUM(a.qty) q FROM proc_adjust a JOIN grn_lines gl ON gl.id=a.grn_line_id "
               "WHERE a.kind='return' AND gl.po_line_id IN (%s) GROUP BY gl.po_line_id" % ids)}
    lots = {}
    for r in core.q(c, "SELECT po_line_id l, qty, expected_date FROM web_po_schedule WHERE po_line_id IN (%s) "
                       "ORDER BY expected_date, id" % ids):
        lots.setdefault(r["l"], []).append((r["qty"], r["expected_date"]))
    # the store of the requisition each PO line serves (PR line -> requisition line -> requisition)
    site = {r["l"]: r["s"] for r in core.q(
        c, "SELECT pl.id l, MAX(m.store_id) s FROM po_lines pl JOIN pr_lines prl ON prl.id=pl.pr_line_id "
           "JOIN mrq_lines ml ON ml.id=prl.mrq_line_id JOIN mrq m ON m.id=ml.mrq_id WHERE pl.id IN (%s) "
           "GROUP BY pl.id" % ids)}
    to_site = {}
    for r in core.q(c, "SELECT tp.po_line_id l, tp.qty link, tl.received_qty got, t.to_store FROM web_transfer_po tp "
                       "JOIN transfer_lines tl ON tl.id=tp.transfer_line_id JOIN transfers t ON t.id=tl.transfer_id "
                       "WHERE t.status='received' AND tp.po_line_id IN (%s)" % ids):
        to_site.setdefault(r["l"], []).append(r)
    out = []
    for r in rows:
        g = grn.get(r["id"], [])
        site_store = site.get(r["id"])
        two = bool(site_store and r["store_id"] and site_store != r["store_id"])
        moved = sum(min(M._f(x["link"]), M._f(x["got"])) for x in to_site.get(r["id"], []) if x["to_store"] == site_store)
        short = M._f(sc.get(r["id"]))
        t = M.line_totals(r["qty"], [(x["rec"], x["acc"], x["rej"]) for x in g], disp.get(r["id"]), short,
                          ret.get(r["id"]), two, moved, r["po_status"])
        if r["po_status"] == "closed" and t["pending"] > M.EPS:
            # BuildCore's "Close PO" short-closes what was still to come on every line
            t = M.line_totals(r["qty"], [(x["rec"], x["acc"], x["rej"]) for x in g], disp.get(r["id"]),
                              short + t["pending"], ret.get(r["id"]), two, moved, r["po_status"])
            t["closed_with_po"] = True
        sched = M.schedule_or_default(lots.get(r["id"]), t["ordered"], r["delivery_date"])
        if t["status"] in ("delivered", "short_closed", "over_delivered", "cancelled"):
            od = {"overdue": False, "days": 0, "qty": 0.0, "due_by_today": t["ordered"], "next_expected": None}
        else:
            od = M.overdue(sched, t["accepted"], t["short_closed"], today, cfg["dl_grace_days"])
        dates = sorted(x["date"] for x in g if x["date"])
        row = dict(r)
        row.update(t)
        row.update({"overdue": od, "is_overdue": od["overdue"], "days_overdue": od["days"], "overdue_qty": od["qty"],
                    "next_expected": od["next_expected"], "schedule": [{"qty": q, "date": d} for q, d in sched],
                    "first_receipt": dates[0] if dates else None, "last_receipt": dates[-1] if dates else None,
                    "site_store_id": site_store, "pending_value": round(t["pending"] * M._f(r["rate"]), 2),
                    "ageing": M.ageing_bucket(od["days"], od["overdue"])})
        out.append(row)
    return out


def line(c, po_line_id):
    """One PO line's figures, worked out from its records (the brief's recomputePoLineTotals)."""
    r = lines(c, "pl.id=?", (int(po_line_id),))
    return r[0] if r else None


def po_summary(c, po_id):
    ls = lines(c, "p.id=?", (int(po_id),))
    return {"lines": ls, "header": M.header_rollup(ls)}


def install():
    """Called once at start-up (webpatch.after_init): makes the tables in the main company."""
    import core
    k = core.connect()
    try:
        ensure(k)
    except Exception:
        k.rollback()
    finally:
        k.close()

