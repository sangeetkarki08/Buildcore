"""Accounting changes of the web edition (keyboard voucher screen, ledgers and parties), applied around the engine.

The desktop files are not edited, so a desktop sync keeps these. Applied from webpatch.after_init.

  * A posted voucher entered by mistake can be deleted (accounts approvers only, with a reason): the voucher, its
    earlier versions and reversals and, for a payment, the payment record are removed from the books. The Edit Log
    and the audit trail keep a full copy. Refused when the period or the audit lock date is closed, when the voucher
    is reconciled with the bank, or when other entries depend on it (bills settled against it, an adjusted advance,
    a payment request). To erase it, the request drops the guard triggers bco_voucher_no_delete / bco_vline_no_delete
    and re-creates them before its transaction ends (also when the delete fails).
  * Payment vouchers post at once: "Manual vouchers need a second approver" no longer holds payments back
    (receipts, contra and journals still follow it).
  * A payment or receipt with a party line and a VAT line is held back with a warning (VAT_ON_PAYMENT): the party's
    bill already counted the VAT. Saved anyway when the screen sends vat_ok after the person confirms.
  * Code is optional for ledgers, groups and parties: left blank, the next free code is given.
  * A ledger can be created under any Tally group (tl_group_id): its type, BuildCore group and cash / bank role
    follow from the group, and it is filed under that group at once.
"""
import re

import core
import api_inventory as inv
from api_inventory import api
from core import ApiError, q, q1, val

FLAG = "_bcoweb_acc"

# ───────────────────────── small helpers ─────────────────────────


def _tables(c, names):
    """The subset of names that exist as tables (no query can then fail inside the request's transaction)."""
    names = [n for n in names if re.fullmatch(r"\w+", n)]
    if not names:
        return set()
    return {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name IN (%s)"
                                    % ",".join("'%s'" % n for n in names)).fetchall()}


def _tally():
    try:
        import api_tally
        return api_tally
    except ImportError:
        return None


def _wrap(name, factory):
    cur = inv.FUNCS.get(name)
    if not cur or getattr(cur[0], FLAG, False):
        return
    w = factory(cur[0])
    for k, v in getattr(cur[0], "__dict__", {}).items():
        if k.startswith("_bco"):
            setattr(w, k, v)
    setattr(w, FLAG, True)
    w._orig = cur[0]
    inv.FUNCS[name] = (w, cur[1], cur[2], cur[3])


# ───────────────────────── codes: optional, the next free one when blank ─────────────────────────
_TYPE_DIGIT = {"asset": "1", "liability": "2", "equity": "3", "income": "4", "expense": "5"}
_PARTY_PREFIX = {"vendor": "V", "subcontractor": "S", "client": "C"}


def _free(c, table, code):
    return not val(c, "SELECT COUNT(*) FROM %s WHERE code=?" % table, (code,))


def _next_prefixed(c, table, prefix, width):
    n = 0
    for r in q(c, "SELECT code FROM %s WHERE code LIKE ?" % table, (prefix + "%",)):
        m = re.fullmatch(re.escape(prefix) + r"(\d+)", r["code"] or "")
        if m:
            n = max(n, int(m.group(1)))
    while True:
        n += 1
        code = "%s%0*d" % (prefix, width, n)
        if _free(c, table, code):
            return code


def _account_code(c, row):
    """Next number after the highest numeric code in the ledger's BuildCore group (1001, 1002 -> 1003), else in its
    type's thousand (assets 1xxx, liabilities 2xxx, equity 3xxx, income 4xxx, expenses 5xxx)."""
    nums = []
    if row.get("group_id"):
        nums = [int(r["code"]) for r in q(c, "SELECT code FROM accounts WHERE group_id=?", (int(row["group_id"]),))
                if re.fullmatch(r"\d{1,6}", r["code"] or "")]
    if not nums:
        d = _TYPE_DIGIT.get(row.get("type") or "", "9")
        nums = [int(r["code"]) for r in q(c, "SELECT code FROM accounts WHERE code LIKE ?", (d + "%",))
                if re.fullmatch(r"\d{4}", r["code"] or "")] or [int(d) * 1000]
    n = max(nums)
    while True:
        n += 1
        if _free(c, "accounts", str(n)):
            return str(n)


def _auto_code(c, table, row):
    if table == "accounts":
        return _account_code(c, row)
    if table == "parties":
        return _next_prefixed(c, "parties", _PARTY_PREFIX.get(row.get("kind") or "", "P"), 4)
    return _next_prefixed(c, "account_groups", "G", 2)


# ───────────────────────── a ledger made under a Tally group ─────────────────────────
# Tally group (or an ancestor) -> BuildCore group code, as the engine seeds them
_BC_GROUP = {"Bank Accounts": "A1", "Cash-in-Hand": "A1", "Bank OD A/c": "L", "Stock-in-Hand": "A2",
             "Sundry Debtors": "A3", "Loans & Advances (Asset)": "A3", "Deposits (Asset)": "A3",
             "Retention Receivable": "A3", "Advance to Subcontractors": "A3", "Contract Asset / WIP": "A3",
             "Fixed Assets": "A5", "Sundry Creditors": "L1", "Duties & Taxes": "L2",
             "Retention Payable": "L3", "Mobilization Advance Received": "L3", "Contract Liability": "L3",
             "Capital Account": "E", "Reserves & Surplus": "E",
             "Equipment Running Costs": "X2", "Direct Expenses": "X1", "Purchase Accounts": "X1",
             "Indirect Expenses": "X3", "Sales Accounts": "I", "Direct Incomes": "I", "Indirect Incomes": "I"}
_TOP = {"asset": "A", "liability": "L", "equity": "E", "income": "I", "expense": "X"}
_ROLE = {"Bank Accounts": "bank", "Cash-in-Hand": "cash", "Bank OD A/c": "bank"}


def _ledger_from_group(c, gid):
    """type, BuildCore group id and cash / bank role of a new ledger under Tally group gid."""
    chain, g = [], q1(c, "SELECT * FROM tl_groups WHERE id=?", (gid,))
    if not g:
        raise ApiError("Choose the group the ledger goes under.")
    while g:
        chain.append(g)
        g = q1(c, "SELECT * FROM tl_groups WHERE id=?", (g["parent_id"],)) if g["parent_id"] else None
    names = [x["name"] for x in chain]
    typ = "equity" if "Capital Account" in names else (chain[-1]["nature"] or "asset")
    bc = None
    for n in names:
        code = _BC_GROUP.get(n)
        if code:
            bc = val(c, "SELECT id FROM account_groups WHERE code=? AND type=?", (code, typ), None)
            if bc:
                break
    bc = bc or val(c, "SELECT id FROM account_groups WHERE code=? AND type=?", (_TOP.get(typ), typ), None) or \
        val(c, "SELECT id FROM account_groups WHERE type=? ORDER BY code LIMIT 1", (typ,), None)
    if not bc:
        raise ApiError("No %s group in Accounts › Chart of accounts to file this ledger under. Add one there first." % typ)
    role = next((_ROLE[n] for n in names if n in _ROLE), None)
    return typ, bc, role


def _w_master_save(orig):
    def master_save(c, u, a):
        t = a.get("table")
        row = dict(a.get("row") or {})
        rid = row.get("id")
        tl_gid = None
        if t == "accounts" and not rid and str(row.get("tl_group_id") or "").strip():
            tl_gid = int(row["tl_group_id"])
            typ, bc, role = _ledger_from_group(c, tl_gid)
            row["type"] = typ
            if not row.get("group_id"):
                row["group_id"] = bc
            if role and not row.get("role"):
                row["role"] = role
        if t in ("accounts", "parties", "account_groups"):
            if not str(row.get("code") or "").strip():
                if rid:
                    row.pop("code", None)                # blanked on an edit: keep the code it has
                elif str(row.get("name") or "").strip():
                    row["code"] = _auto_code(c, t, row)
        res = orig(c, u, dict(a, row=row))
        if tl_gid and res and res.get("id") and _tally():
            _tally().tl_map_save(c, u, {"rows": [{"account_id": res["id"], "tl_group_id": tl_gid}]})
        return res
    return master_save


# ───────────────────────── payments without a second approver ─────────────────────────
def _w_voucher_post(orig):
    def voucher_post(c, u, a):
        v = q1(c, "SELECT type, status FROM vouchers WHERE id=?", (a.get("id"),))
        if not v or v["type"] != "payment" or v["status"] != "draft" or core.setting(c, "voucher_approval") != "1":
            return orig(c, u, a)
        had = q1(c, "SELECT value FROM settings WHERE key='voucher_approval'")
        c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('voucher_approval', '0')")
        try:
            return orig(c, u, a)
        finally:
            if had:
                c.execute("UPDATE settings SET value=? WHERE key='voucher_approval'", (had["value"],))
            else:
                c.execute("DELETE FROM settings WHERE key='voucher_approval'")
    return voucher_post


_VAT_ROLES = ("vat_input", "vat_output")


def _vat_on_party_money(c, a):
    """A payment or receipt with a party line and a VAT line: (party name, VAT amount), else None. The party's bill
    already took the VAT into the VAT ledger, so a VAT line here counts it twice and leaves it on the party."""
    T = _tally()
    if not T:
        return None
    try:
        vt = q1(c, "SELECT * FROM tl_vtypes WHERE id=?", (int(a.get("vtype_id") or 0),))
        if not vt or T.vt_root(c, vt)["base"] not in ("payment", "receipt"):
            return None
        party, vat = None, 0.0
        for l in a.get("lines") or []:
            if not l.get("ledger"):
                continue
            acc, pt = T._resolve(c, l["ledger"])
            if pt:
                party = party or pt["name"]
            elif acc["role"] in _VAT_ROLES or (not acc["role"] and "vat" in (acc["name"] or "").lower()):
                vat += float(l.get("dr") or 0) + float(l.get("cr") or 0)
    except (ApiError, ValueError, TypeError):
        return None                           # tl.save itself says what is wrong with the voucher
    return (party, round(vat, 2)) if party and vat else None


def _w_tl_save(orig):
    def tl_save(c, u, a):
        hit = None if a.get("vat_ok") else _vat_on_party_money(c, a)
        if hit:
            raise ApiError("VAT_ON_PAYMENT: This voucher has a VAT line of %.2f together with %s. If the party's bill "
                           "already includes the VAT, the whole amount paid belongs on the party's line: a separate VAT "
                           "line counts the VAT twice and leaves it as a balance in the party statement." % (hit[1], hit[0]))
        res = orig(c, u, a)
        if isinstance(res, dict) and res.get("status") == "pending approval" and res.get("id"):
            v = q1(c, "SELECT * FROM vouchers WHERE id=?", (res["id"],))
            if v and v["type"] == "payment" and v["status"] == "draft":
                nid = inv.FUNCS["voucher.post"][0](c, u, {"id": v["id"]})["id"]
                nv = q1(c, "SELECT * FROM vouchers WHERE id=?", (nid,))
                T = _tally()
                res = dict(res, id=nid, no=T.disp_no(c, nv) if T else nv["no"], core_no=nv["no"], status="posted")
        return res
    return tl_save


# ───────────────────────── delete a posted voucher entered by mistake ─────────────────────────
# Tables the delete clears itself, and every other table that points at a voucher, a payment or a voucher line
# (from the engine's schema). A row in one of the others means something was built on the voucher: the delete is
# refused and says what.
_CLEARS = {("voucher_lines", "voucher_id"), ("tl_vmeta", "voucher_id"), ("tl_vmeta", "reversal_id"),
           ("tl_bills", "voucher_id"), ("post_queue", "voucher_id"), ("mg_tags", "voucher_id"), ("payments", "voucher_id")}
_VREFS = [("allocations", "voucher_id"), ("asset_disposals", "voucher_id"), ("asset_moves", "voucher_id"),
          ("cl_close_accruals", "reversal_id"), ("cl_close_accruals", "voucher_id"), ("dep_runs", "voucher_id"),
          ("eq_emi", "voucher_id"), ("fa_alloc", "voucher_id"), ("fa_costs", "voucher_id"), ("fa_deferred", "voucher_id"),
          ("fa_dep", "voucher_id"), ("fa_impair", "voucher_id"), ("fa_lease_rows", "voucher_id"), ("fa_leases", "voucher_id"),
          ("fc_payreq", "voucher_id"), ("grn", "voucher_id"), ("internal_bills", "voucher_id"), ("invoices", "voucher_id"),
          ("issues", "voucher_id"), ("mn_imprest", "voucher_id"), ("mn_salary_run", "pay_voucher_id"),
          ("mn_salary_run", "voucher_id"), ("mn_slips", "replenish_voucher_id"), ("mn_slips", "voucher_id"),
          ("mn_wage_sheet", "voucher_id"), ("mt_reclass", "voucher_id"), ("one_dep_fix", "voucher_id"),
          ("pfp_runs", "voucher_id"), ("plant_runs", "voucher_id"), ("proc_adjust", "voucher_id"), ("prov_moves", "voucher_id"),
          ("provisions", "reversed_voucher_id"), ("provisions", "voucher_id"), ("py_advances", "voucher_id"),
          ("returns", "voucher_id"), ("sa_runs", "voucher_id"), ("sc_moves", "voucher_id"), ("stock_counts", "voucher_id"),
          ("trade_moves", "cn_voucher_id"), ("trade_moves", "voucher_id"), ("transfers", "voucher_id")]
_PAY_REFS = [("fc_payreq", "a payment request"), ("chq_cheques", "the cheque register")]
_LINE_REFS = [("mn_stmt", "the bank statement match"), ("mn_capital", "the capital register"),
              ("mn_asset_link", "the asset register")]
_LINE_CLEARS = ("cl_alloc", "mg_tags")
_REF_LABEL = {"fc_payreq": "a payment request", "allocations": "an advance adjustment against a bill",
              "invoices": "a bill or invoice", "grn": "a goods receipt", "provisions": "a provision",
              "cl_close_accruals": "a month-end close", "py_advances": "a staff advance", "mn_imprest": "an imprest"}


def _family(c, vid):
    """The voucher, its earlier versions (keyboard-screen alterations) and every reversal of any of them."""
    v = q1(c, "SELECT * FROM vouchers WHERE id=?", (vid,))
    if not v:
        raise ApiError("Voucher not found.")
    if v["source"] == "reversal" and (v.get("reversal_of") or v.get("source_id")):
        v = q1(c, "SELECT * FROM vouchers WHERE id=?", (v.get("reversal_of") or v["source_id"],)) or v
    ids = {v["id"]}
    if _tables(c, ["tl_vmeta"]):
        root = val(c, "SELECT root_id FROM tl_vmeta WHERE voucher_id=?", (v["id"],), None) or v["id"]
        ids.add(root)
        ids |= {r["voucher_id"] for r in q(c, "SELECT voucher_id FROM tl_vmeta WHERE root_id=?", (root,))}
    while True:
        ph = ",".join("?" * len(ids))
        more = {r["id"] for r in q(c, "SELECT id FROM vouchers WHERE source='reversal' AND (source_id IN (%s) OR "
                                      "reversal_of IN (%s))" % (ph, ph), list(ids) * 2)} - ids
        if not more:
            break
        ids |= more
    return v, sorted(ids)


def _in(ids):
    return ",".join("?" * len(ids))


_GUARDS = ("bco_vline_no_delete", "bco_voucher_no_delete")


def _guard_sql():
    """The engine's CREATE TRIGGER statements that keep posted vouchers and their lines from being deleted."""
    try:
        import api_sched
        text = api_sched.TRIGGERS
    except (ImportError, AttributeError):
        return {}
    out = {}
    for m in re.finditer(r"CREATE TRIGGER IF NOT EXISTS (\w+).*?END;", text, re.S):
        if m.group(1) in _GUARDS:
            out[m.group(1)] = m.group(0)
    return out


def _erase(c, work):
    """Run work() with the two delete guards lifted, inside the request's transaction: they are put back before it
    ends, and if anything fails the whole transaction (the dropped guards included) is rolled back."""
    guards = _guard_sql()
    for name in guards:
        c.execute("DROP TRIGGER IF EXISTS %s" % name)
    try:
        work()
    finally:
        for sql in guards.values():
            c.execute(sql)


@api("web.voucher_delete", "accounts", "approve")
def voucher_delete(c, u, a):
    """Delete a voucher entered by mistake, with its earlier versions and reversals, as if it had never been entered."""
    reason = (a.get("reason") or "").strip()
    if not reason:
        raise ApiError("Give the reason for deleting the voucher.")
    v, ids = _family(c, int(a.get("id") or 0))
    if v["status"] in ("draft", "submitted") and len(ids) == 1:
        return inv.FUNCS["voucher.delete"][0](c, u, {"id": v["id"]})
    rows = q(c, "SELECT * FROM vouchers WHERE id IN (%s)" % _in(ids), ids)
    for r in rows:
        if r["source"] not in ("manual", "payment", "reversal"):
            raise ApiError("This voucher was posted from %s. Cancel or delete that document instead."
                           % (r["source"] or "another screen").replace("_", " "))
    for r in rows:
        core.assert_open(c, u, r["date"])                # closed period or audit lock date: refused
    if val(c, "SELECT COUNT(*) FROM voucher_lines WHERE voucher_id IN (%s) AND cleared_date IS NOT NULL" % _in(ids), ids):
        raise ApiError("A line of this voucher is reconciled with the bank statement. Undo the reconciliation first.")
    T = _tally()
    have = _tables(c, sorted({t for t, _ in _VREFS} | {t for t, _ in _PAY_REFS} | {t for t, _ in _LINE_REFS} |
                             set(_LINE_CLEARS) | {"tl_vmeta", "tl_bills", "post_queue", "allocations", "proc_pay_alloc",
                                                  "mg_tags"}))
    if T and "tl_bills" in have:
        for x in ids:
            for (_pid, name), amt in T._settled(c, x).items():
                raise ApiError("Bill %s of this voucher is already settled (%s) by another voucher. Delete or alter that "
                               "voucher first." % (name, core.r2(amt)))
    pays = sorted({r["source_id"] for r in rows if r["source"] == "payment" and r["source_id"]})
    for pid in pays:
        p = q1(c, "SELECT * FROM payments WHERE id=?", (pid,))
        if p and p["status"] == "posted" and (p.get("advance") or 0) > 0:
            import api_finance
            kind = "purchase" if p["kind"] == "pay" else "sales"
            if api_finance.party_advance_balance(c, p["party_id"], kind) + 0.004 < p["advance"]:
                raise ApiError("The advance in this payment has already been adjusted against bills. Undo that first.")
        for t, label in _PAY_REFS:
            if t in have and val(c, "SELECT COUNT(*) FROM %s WHERE payment_id=?" % t, (pid,)):
                raise ApiError("This payment is linked to %s. Cancel it from there instead." % label)
    for t, col in _VREFS:
        if t in have and val(c, "SELECT COUNT(*) FROM %s WHERE %s IN (%s)" % (t, col, _in(ids)), ids):
            raise ApiError("This voucher is used by %s. Cancel it there instead." % _REF_LABEL.get(t, t.replace("_", " ")))
    lines = [r["id"] for r in q(c, "SELECT id FROM voucher_lines WHERE voucher_id IN (%s)" % _in(ids), ids)]
    for t, label in _LINE_REFS:
        if t in have and lines and val(c, "SELECT COUNT(*) FROM %s WHERE line_id IN (%s)" % (t, _in(lines)), lines):
            raise ApiError("A line of this voucher is linked in %s. Undo that link first." % label)

    # every check passed: keep a full copy in the Edit Log and the audit trail, then remove
    shown = (T.disp_no(c, v) if T and "tl_vmeta" in have else None) or v["no"] or "#%s" % v["id"]
    snaps = {x: T.voucher_snap(c, x) for x in ids} if T else {}
    root = (val(c, "SELECT root_id FROM tl_vmeta WHERE voucher_id=?", (v["id"],), None) if "tl_vmeta" in have else None) or v["id"]

    def work():
        for t in _LINE_CLEARS:
            if t in have and lines:
                c.execute("DELETE FROM %s WHERE line_id IN (%s)" % (t, _in(lines)), lines)
        for t in ("post_queue", "tl_bills", "tl_vmeta", "mg_tags"):
            if t in have:
                c.execute("DELETE FROM %s WHERE voucher_id IN (%s)" % (t, _in(ids)), ids)
        for pid in pays:
            for t in ("allocations", "proc_pay_alloc"):
                if t in have:
                    c.execute("DELETE FROM %s WHERE payment_id=?" % t, (pid,))
            c.execute("DELETE FROM payments WHERE id=?", (pid,))
        c.execute("DELETE FROM voucher_lines WHERE voucher_id IN (%s)" % _in(ids), ids)
        c.execute("DELETE FROM vouchers WHERE id IN (%s)" % _in(ids), ids)
    _erase(c, work)
    if T and T.on(c):
        T._log(c, u, "voucher", root, "deleted", snaps.get(v["id"]) or {"no": shown}, reason)
    core.audit(c, u, "delete_posted", "vouchers", v["id"], {"no": shown, "reason": reason, "removed": ids,
                                                             "payments": pays, "snapshot": snaps.get(v["id"])})
    return {"deleted": len(ids), "no": shown}


# ───────────────────────── start-up ─────────────────────────
def patch():
    _wrap("master.save", _w_master_save)
    _wrap("voucher.post", _w_voucher_post)
    _wrap("tl.save", _w_tl_save)
