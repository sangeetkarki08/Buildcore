"""One rule for "is there a forecast?" on every forecast screen of the website.

A project with revenue (contract / BOQ) but no cost estimate (control budget, rate analysis) and no actual cost has
no forecast (open orders alone are not a forecast: they say what will be spent, not what the work will cost). Without this rule the engine showed, for the same project at the same moment: forecast cost = 1.5%
of the contract (the "Complete forecast" allowances: defects-period provision fc_defects_pct 1% and demobilisation
fc_demob_pct 0.5%, which are real cost lines but are not a forecast on their own), profit -1.5% (project cost, dashboard)
and margin 100% or 98.5% (CVR, BOQ by component, position, compare, forecast additions, cost to complete).

Every reply that carries a forecast gets
    forecast_reason   "no_budget_no_cost"  nothing costed and nothing booked: forecast cost, profit and margins are None
                      "partial_budget"     some revenue has no cost estimate: that revenue is left out of profit (the
                                           2.42 rule, so it cannot show as 100% margin); the figures are the engine's
                      "ok"                 every revenue line has a cost estimate
    forecast_reason_text   the same in words, for the screens

The pure functions below are unit-tested in tests/test_forecast.py; install() puts the rule on the engine's functions.
"""
EPS = 0.005
NO_FORECAST = "no_budget_no_cost"
PARTIAL = "partial_budget"
OK = "ok"
TEXT = {
    NO_FORECAST: "No forecast yet: no control budget or rate analysis and no cost on this project. Add a control "
                 "budget to see the forecast cost and profit.",
    PARTIAL: "Part of the revenue has no cost estimate yet; it is not counted as profit until it has one.",
    OK: "",
}
FLAG = "_bcoweb_fcrule"


def num(x):
    try:
        return float(x or 0)
    except (TypeError, ValueError):
        return 0.0


def reason(revenue, costed_revenue=None, cost=0.0, committed=0.0, eac_items=None):
    """The reason code from figures every forecast reply has.

    revenue          forecast revenue (contract / BOQ value)
    costed_revenue   revenue of the lines that have a cost estimate (None when the reply does not say)
    cost             actual cost to date (posted, waiting, accrued)
    committed        open orders: shown by the screens, but they do not make a forecast on their own
    eac_items        forecast cost of the BOQ lines alone, without project-level allowances (used when costed_revenue
                     is not given: zero means no line has a cost estimate)"""
    revenue = num(revenue)
    if revenue <= EPS:
        return OK                                   # nothing to forecast against: the engine's own figures
    booked = abs(num(cost)) > EPS
    if costed_revenue is not None:
        costed = num(costed_revenue) > EPS
        full = num(costed_revenue) >= revenue - EPS
    else:
        costed = num(eac_items) > EPS
        full = costed
    if not costed and not booked:
        return NO_FORECAST
    return OK if full else PARTIAL


def blank(d, keys):
    """Set the forecast keys present in d to None (in place)."""
    for k in keys:
        if k in d:
            d[k] = None
    return d


def mark(d, code):
    d["forecast_reason"] = code
    d["forecast_reason_text"] = TEXT[code]
    d["forecast_available"] = code != NO_FORECAST
    return d


# ── the replies of each screen ───────────────────────────────────────────────────────────────────────────────────────
def fix_position(pos):
    """pfp.position (Position / complete forecast) and each row of pfp.compare."""
    f = pos.get("forecast") or {}
    cost = pos.get("cost") or {}
    items = f.get("items") or []
    before = f.get("before_additions") or {}
    # forecast cost before the project-level allowances: the BOQ lines' cost to date plus cost to complete
    base = sum(num(i.get("eac")) for i in items) if items else num(before.get("eac", f.get("eac")))
    code = reason(f.get("value"), None, cost.get("total"), 0.0, base)
    if code == NO_FORECAST:
        blank(f, ("eac", "cost_to_complete", "profit", "margin_pct"))
        if isinstance(f.get("before_additions"), dict):
            blank(f["before_additions"], ("eac", "profit", "margin_pct"))
        for i in items:
            if num(i.get("eac")) <= EPS:
                blank(i, ("forecast_margin", "forecast_margin_pct", "margin_pct"))
    mark(f, code)
    return pos


def fix_additions(rep):
    """fc.additions: forecast before and after the allowances. 'before' already holds cost to date and cost to
    complete, so a zero there means nothing is costed or booked."""
    b = rep.get("before") or {}
    code = reason(b.get("value"), None, 0.0, 0.0, b.get("eac"))
    if code == NO_FORECAST:
        for part in ("before", "after"):
            if isinstance(rep.get(part), dict):
                blank(rep[part], ("eac", "profit", "margin_pct"))
    mark(rep, code)
    return rep


def fix_ctc(t):
    """ctc.project (totals in t["total"]) and each project row of ctc.portfolio (cost to complete). Whether it is
    costed is read from the control budget, because the engine's eac here already includes open orders."""
    tot = t.get("total") if isinstance(t.get("total"), dict) else t
    budget = tot.get("budget_current", t.get("budget"))
    code = reason(t.get("revenue"), None, tot.get("cost", t.get("cost")), 0.0, budget)
    if code == NO_FORECAST:
        blank(t, ("eac", "gross", "gross_pct", "net", "net_pct"))
        if tot is not t:
            blank(tot, ("eac", "gross", "gross_pct"))
        for r in t.get("rows") or []:
            if num(r.get("budget_current")) <= EPS and num(r.get("cost")) <= EPS:
                blank(r, ("eac", "gross", "gross_pct", "net", "net_pct", "margin", "margin_pct"))
    mark(t, code)
    return t


def comp_totals(comp_rows, item_comp, cvr_rows):
    """BOQ by component from the CVR's item rows (the same rows as CVR and Position), so the component view does not
    keep its own forecast from the older rate-analysis figures. Sets eac, ac, forecast_revenue, forecast_margin and
    forecast_margin_pct on each component row (in place) and returns the totals of those keys.

    comp_rows   rows of comp.summary, each with "id" = component id (None = not assigned)
    item_comp   {boq_item_id: component_id}
    cvr_rows    the CVR's rows; the BOQ ones have kind "boq", boq_item_id, eac, cost and forecast_value"""
    agg = {}
    for r in cvr_rows or []:
        if r.get("kind") != "boq" or r.get("boq_item_id") is None:
            continue
        cid = item_comp.get(r["boq_item_id"])
        a = agg.setdefault(cid, {"eac": 0.0, "ac": 0.0, "fv": 0.0})
        a["eac"] += num(r.get("eac"))
        a["ac"] += num(r.get("cost"))
        a["fv"] += num(r.get("forecast_value"))
    tot = {"eac": 0.0, "ac": 0.0, "forecast_revenue": 0.0}
    for x in comp_rows:
        a = agg.get(x.get("id"))
        if a is None:
            continue
        x["eac"], x["ac"], x["forecast_revenue"] = round(a["eac"], 2), round(a["ac"], 2), round(a["fv"], 2)
        x["forecast_margin"] = round(a["fv"] - a["eac"], 2)
        x["forecast_margin_pct"] = round(100 * (a["fv"] - a["eac"]) / a["fv"], 1) if a["fv"] else None
        x["forecast_source"] = "cvr"
    for x in comp_rows:
        tot["eac"] += num(x.get("eac"))
        tot["ac"] += num(x.get("ac"))
        tot["forecast_revenue"] += num(x.get("forecast_revenue"))
    tot = {k: round(v, 2) for k, v in tot.items()}
    tot["forecast_margin"] = round(tot["forecast_revenue"] - tot["eac"], 2)
    tot["forecast_margin_pct"] = round(100 * tot["forecast_margin"] / tot["forecast_revenue"], 1) if tot["forecast_revenue"] else None
    return tot


def pct_text(v):
    return "—" if v is None else "%s%%" % v


def fix_score(res, pos):
    """api_allcost.score (data-quality score, CVR readiness and the monthly review pack): the "margin to date close to
    the forecast margin" line printed None% and the forecast margin of a project with no forecast."""
    f = fix_position(pos)["forecast"] if pos else {}
    mt = ((pos or {}).get("margin") or {}).get("certified_pct")
    for p in res.get("parts") or []:
        if p.get("key") != "plausible":
            continue
        if f.get("forecast_reason") == NO_FORECAST:
            p["detail"] = "margin to date %s, forecast — (no control budget or cost yet)" % pct_text(mt)
        else:
            p["detail"] = "margin to date %s, forecast %s" % (pct_text(mt), pct_text(f.get("margin_pct"))) + \
                ("" if p.get("ok") else ": cost is probably missing")
    return res


# ── on the engine ────────────────────────────────────────────────────────────────────────────────────────────────────
def _wrap_func(name, fix):
    from api_inventory import FUNCS
    f = FUNCS.get(name)
    if not f or getattr(f[0], FLAG, False):
        return

    def run(c, u, a):
        out = f[0](c, u, a)
        try:
            fix(out)
        except Exception:
            pass
        return out
    setattr(run, FLAG, True)
    FUNCS[name] = (run,) + tuple(f[1:])


def _compare(out):
    for r in out.get("rows") or []:
        if isinstance(r.get("position"), dict):
            fix_position(r["position"])
    return out


def _portfolio(out):
    for r in out.get("rows") or out.get("projects") or []:
        fix_ctc(r)
    return out


def _wrap_score():
    try:
        import api_allcost
        import api_pfp
    except ImportError:
        return
    orig = getattr(api_allcost, "score", None)
    if orig is None or getattr(orig, FLAG, False):
        return

    def score(c, pid, asof=None, mc=None):
        res = orig(c, pid, asof, mc)
        try:
            fix_score(res, api_pfp.position(c, int(pid), asof))
        except Exception:
            pass
        return res
    setattr(score, FLAG, True)
    api_allcost.score = score


def install():
    _wrap_score()
    _wrap_func("pfp.position", fix_position)
    _wrap_func("pfp.compare", _compare)
    _wrap_func("fc.additions", fix_additions)
    _wrap_func("ctc.project", fix_ctc)
    _wrap_func("ctc.portfolio", _portfolio)
