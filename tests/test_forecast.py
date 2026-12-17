"""Unit tests for engine/web/forecast.py: the one "is there a forecast?" rule of the website's forecast screens.

    python -m unittest tests/test_forecast.py -v
"""
import copy
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "engine"))
from web import forecast as F  # noqa: E402

V = 1057670452.0


class Reason(unittest.TestCase):
    def test_empty_project(self):
        self.assertEqual(F.reason(V, None, 0, 0, 0), F.NO_FORECAST)

    def test_allowances_alone_are_not_a_forecast(self):
        # the 1% + 0.5% allowances are project-level, not BOQ lines: the BOQ lines' forecast cost is still 0
        self.assertEqual(F.reason(V, None, 0, 0, eac_items=0), F.NO_FORECAST)

    def test_budget_only(self):
        self.assertEqual(F.reason(V, None, 0, 0, eac_items=900e6), F.OK)
        self.assertEqual(F.reason(V, V, 0, 0), F.OK)

    def test_budget_on_part_of_the_boq(self):
        self.assertEqual(F.reason(V, 500e6, 0, 0), F.PARTIAL)

    def test_cost_only(self):
        # cost booked, no budget: a forecast exists (the cost), the revenue is uncosted
        self.assertEqual(F.reason(V, 0, cost=2e6), F.PARTIAL)
        self.assertEqual(F.reason(V, None, cost=2e6, eac_items=0), F.PARTIAL)

    def test_budget_and_cost(self):
        self.assertEqual(F.reason(V, V, cost=300e6), F.OK)       # under budget
        self.assertEqual(F.reason(V, V, cost=1200e6), F.OK)      # over budget

    def test_open_orders_only_are_not_a_forecast(self):
        self.assertEqual(F.reason(V, 0, cost=0, committed=50e6), F.NO_FORECAST)

    def test_no_revenue(self):
        self.assertEqual(F.reason(0, None, 0, 0, 0), F.OK)


def position(eac_items, cost=0.0, value=V, allowances=0.015 * V):
    eac = eac_items + allowances
    return {"cost": {"total": cost},
            "forecast": {"value": value, "cost_to_complete": eac - cost, "eac": eac, "profit": value - eac,
                         "margin_pct": round(100 * (value - eac) / value, 1),
                         "before_additions": {"eac": eac_items, "value": value, "profit": value - eac_items,
                                              "margin_pct": round(100 * (value - eac_items) / value, 1)},
                         "items": [{"code": "B1", "eac": eac_items, "forecast_margin": value - eac_items}]}}


class Position(unittest.TestCase):
    def test_empty_project_no_figures(self):
        p = F.fix_position(position(0))
        f = p["forecast"]
        self.assertEqual((f["eac"], f["profit"], f["margin_pct"], f["cost_to_complete"]), (None, None, None, None))
        self.assertEqual((f["before_additions"]["profit"], f["before_additions"]["margin_pct"]), (None, None))
        self.assertIsNone(f["items"][0]["forecast_margin"])
        self.assertEqual((f["forecast_reason"], f["forecast_available"]), (F.NO_FORECAST, False))
        self.assertTrue(f["forecast_reason_text"].startswith("No forecast yet"))

    def test_budget_only_untouched_and_profit_is_revenue_minus_cost(self):
        p = position(900e6)
        before = copy.deepcopy(p)
        F.fix_position(p)
        f = p["forecast"]
        for k in ("eac", "profit", "margin_pct", "cost_to_complete"):
            self.assertEqual(f[k], before["forecast"][k])
        self.assertAlmostEqual(f["profit"], f["value"] - f["eac"])
        self.assertEqual(f["forecast_reason"], F.OK)

    def test_cost_only_untouched(self):
        p = F.fix_position(position(0, cost=2e6) | {"cost": {"total": 2e6}})
        self.assertIsNotNone(p["forecast"]["eac"])
        self.assertEqual(p["forecast"]["forecast_reason"], F.PARTIAL)

    def test_over_budget(self):
        p = F.fix_position(position(1200e6, cost=1100e6))
        self.assertLess(p["forecast"]["profit"], 0)               # a real loss stays a loss
        self.assertEqual(p["forecast"]["forecast_reason"], F.OK)


class Additions(unittest.TestCase):
    def test_empty(self):
        r = {"before": {"eac": 0.0, "value": V, "profit": V, "margin_pct": 100.0},
             "after": {"eac": 0.015 * V, "value": V, "profit": 0.985 * V, "margin_pct": 98.5}}
        F.fix_additions(r)
        self.assertEqual((r["before"]["margin_pct"], r["after"]["margin_pct"], r["after"]["eac"]), (None, None, None))
        self.assertEqual(r["forecast_reason"], F.NO_FORECAST)

    def test_with_budget_untouched(self):
        r = {"before": {"eac": 900e6, "value": V, "profit": V - 900e6, "margin_pct": 14.9},
             "after": {"eac": 900e6 + 0.015 * V, "value": V, "profit": V - 900e6 - 0.015 * V, "margin_pct": 13.4}}
        before = copy.deepcopy(r)
        F.fix_additions(r)
        self.assertEqual((r["before"], r["after"]), (before["before"], before["after"]))
        self.assertEqual(r["forecast_reason"], F.OK)


class CostToComplete(unittest.TestCase):
    def test_orders_only_portfolio_row(self):
        # an approved order and nothing else: the engine showed 99.91% gross margin
        t = {"revenue": V, "cost": 0.0, "committed": 900e3, "eac": 900e3, "budget": None, "gross": V - 900e3,
             "gross_pct": 99.91, "net": V - 900e3, "net_pct": 99.91}
        F.fix_ctc(t)
        self.assertEqual((t["gross_pct"], t["eac"], t["forecast_reason"]), (None, None, F.NO_FORECAST))

    def test_empty(self):
        t = {"revenue": V, "gross": V, "gross_pct": 100.0, "net": V, "net_pct": 100.0,
             "total": {"budget_current": 0.0, "cost": 0.0, "committed": 0.0, "eac": 0.0},
             "rows": [{"eac": 0.0, "cost": 0.0, "budget_current": None, "gross": V}]}
        F.fix_ctc(t)
        self.assertEqual((t["gross"], t["gross_pct"], t["net_pct"], t["rows"][0]["gross"]), (None, None, None, None))
        self.assertEqual(t["forecast_reason"], F.NO_FORECAST)

    def test_open_orders_larger_than_cost_to_complete(self):
        # orders of 50 M against a remaining budget of 20 M: the engine's figures (a real overrun) are kept
        t = {"revenue": V, "cost": 100e6, "committed": 50e6, "eac": 1080e6, "budget": 1000e6, "gross": V - 1080e6,
             "gross_pct": -2.1, "net": V - 1080e6, "net_pct": -2.1, "rows": []}
        before = dict(t)
        F.fix_ctc(t)
        for k in ("eac", "gross", "gross_pct", "net_pct"):
            self.assertEqual(t[k], before[k])
        self.assertEqual(t["forecast_reason"], F.OK)


class Score(unittest.TestCase):
    def test_no_none_and_no_forecast_margin_on_an_empty_project(self):
        res = {"parts": [{"key": "plausible", "ok": True, "detail": "margin to date None%, forecast 98.5%"}]}
        pos = position(0)
        pos["margin"] = {"certified_pct": None}
        F.fix_score(res, pos)
        d = res["parts"][0]["detail"]
        self.assertNotIn("None", d)
        self.assertNotIn("98.5", d)
        self.assertIn("forecast —", d)

    def test_budgeted_project_keeps_its_numbers(self):
        res = {"parts": [{"key": "plausible", "ok": True, "detail": "x"}]}
        pos = position(900e6)
        pos["margin"] = {"certified_pct": 12.0}
        F.fix_score(res, pos)
        self.assertEqual(res["parts"][0]["detail"], "margin to date 12.0%%, forecast %s%%" % pos["forecast"]["margin_pct"])


class Components(unittest.TestCase):
    def test_components_add_up_the_cvr_rows(self):
        comps = [{"id": 1, "eac": 0.0, "ac": 0.0, "forecast_revenue": 600.0}, {"id": None, "eac": 0.0, "ac": 0.0, "forecast_revenue": 400.0}]
        cvr = [{"kind": "boq", "boq_item_id": 11, "eac": 480.0, "cost": 100.0, "forecast_value": 600.0},
               {"kind": "boq", "boq_item_id": 12, "eac": 300.0, "cost": 0.0, "forecast_value": 400.0},
               {"kind": "indirect", "boq_item_id": None, "eac": 50.0, "cost": 0.0, "forecast_value": 0.0}]
        t = F.comp_totals(comps, {11: 1, 12: None}, cvr)
        self.assertEqual((comps[0]["eac"], comps[0]["ac"], comps[0]["forecast_margin_pct"]), (480.0, 100.0, 20.0))
        self.assertEqual((comps[1]["eac"], comps[1]["forecast_margin_pct"]), (300.0, 25.0))
        self.assertEqual((t["eac"], t["forecast_revenue"], t["forecast_margin"]), (780.0, 1000.0, 220.0))

    def test_no_budget_leaves_zero_cost_for_the_blanking_rule(self):
        comps = [{"id": 1, "eac": 0.0, "ac": 0.0, "forecast_revenue": 600.0}]
        F.comp_totals(comps, {11: 1}, [{"kind": "boq", "boq_item_id": 11, "eac": 0.0, "cost": 0.0, "forecast_value": 600.0}])
        self.assertEqual(comps[0]["eac"], 0.0)


if __name__ == "__main__":
    unittest.main()
