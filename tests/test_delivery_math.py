"""Unit tests for engine/web/delivery_math.py (PO delivery quantities).

    python -m unittest tests/test_delivery_math.py -v
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "engine"))
from web import delivery_math as D  # noqa: E402


class LineTotals(unittest.TestCase):
    def test_nothing_received(self):
        t = D.line_totals(500)
        self.assertEqual((t["pending"], t["status"]), (500, "not_delivered"))

    def test_partial_receipts_over_several_grns(self):
        t = D.line_totals(500, [(200, 200, 0), (150, 150, 0)])
        self.assertEqual((t["accepted"], t["pending"], t["status"]), (350, 150, "partially_delivered"))

    def test_rejection_stays_pending(self):
        t = D.line_totals(500, [(500, 450, 50)])
        self.assertEqual((t["rejected"], t["pending"], t["status"]), (50, 50, "partially_delivered"))

    def test_rejection_then_replacement(self):
        t = D.line_totals(500, [(500, 450, 50), (50, 50, 0)])
        self.assertEqual((t["pending"], t["status"]), (0, "delivered"))

    def test_rejection_then_short_close(self):
        t = D.line_totals(500, [(500, 450, 50)], short_closed=50)
        self.assertEqual((t["pending"], t["status"]), (0, "short_closed"))

    def test_over_delivery(self):
        t = D.line_totals(500, [(520, 520, 0)])
        self.assertEqual((t["pending"], t["over_delivered"], t["status"]), (0, 20, "over_delivered"))

    def test_amendment_reducing_quantity(self):
        # PO revised from 500 to 300 after 250 arrived
        t = D.line_totals(300, [(250, 250, 0)])
        self.assertEqual((t["pending"], t["status"]), (50, "partially_delivered"))

    def test_grn_cancellation_restores_pending(self):
        before = D.line_totals(500, [(200, 200, 0), (100, 100, 0)])
        after = D.line_totals(500, [(200, 200, 0)])       # the second GRN was cancelled: no longer posted
        self.assertEqual((before["pending"], after["pending"]), (200, 300))

    def test_in_transit(self):
        t = D.line_totals(500, [], dispatched=200)
        self.assertEqual((t["in_transit"], t["status"]), (200, "in_transit"))
        t = D.line_totals(500, [(150, 150, 0)], dispatched=200)
        self.assertEqual((t["in_transit"], t["status"]), (50, "partially_delivered"))

    def test_cancelled_po(self):
        self.assertEqual(D.line_totals(500, po_status="cancelled")["status"], "cancelled")

    def test_two_stage_central_store_to_site(self):
        t = D.line_totals(500, [(500, 500, 0)], two_stage=True, to_site=300)
        self.assertEqual((t["accepted"], t["delivered_to_site"], t["at_central_store"]), (500, 300, 200))
        t = D.line_totals(500, [(500, 500, 0)])
        self.assertEqual((t["delivered_to_site"], t["at_central_store"]), (500, 0))

    def test_identity_ordered_equals_accepted_plus_pending_plus_shortclosed_minus_over(self):
        for o, g, sc in ((500, [(200, 180, 20)], 0), (500, [(520, 520, 0)], 0), (500, [(400, 400, 0)], 100),
                         (300, [(100, 90, 10)], 50)):
            t = D.line_totals(o, g, short_closed=sc)
            self.assertAlmostEqual(t["ordered"], t["accepted"] + t["pending"] + t["short_closed"] - t["over_delivered"])


class Schedule(unittest.TestCase):
    def test_default_one_lot(self):
        self.assertEqual(D.schedule_or_default([], 500, "2026-12-01"), [(500, "2026-12-01")])

    def test_lots_must_add_up(self):
        self.assertIsNone(D.check_schedule([(200, "2026-12-01"), (300, "2026-12-15")], 500))
        self.assertIn("add up", D.check_schedule([(200, "2026-12-01"), (200, "2026-12-15")], 500))
        self.assertIn("above zero", D.check_schedule([(0, "2026-12-01"), (500, "2026-12-15")], 500))


class Overdue(unittest.TestCase):
    LOTS = [(200, "2026-12-01"), (300, "2026-12-15")]

    def test_not_yet_due(self):
        o = D.overdue(self.LOTS, 0, 0, "2026-11-30")
        self.assertEqual((o["overdue"], o["next_expected"]), (False, "2026-12-01"))

    def test_first_lot_late(self):
        o = D.overdue(self.LOTS, 150, 0, "2026-12-05")
        self.assertEqual((o["overdue"], o["days"], o["qty"], o["next_expected"]), (True, 4, 50, "2026-12-15"))

    def test_cumulative_across_lots(self):
        # 250 received: the first lot is covered, the second (due 15 Dec) is not
        o = D.overdue(self.LOTS, 250, 0, "2026-12-20")
        self.assertEqual((o["overdue"], o["days"], o["qty"], o["due_by_today"]), (True, 5, 250, 500))

    def test_covered_by_short_close(self):
        self.assertFalse(D.overdue(self.LOTS, 400, 100, "2026-12-20")["overdue"])

    def test_grace_days(self):
        self.assertFalse(D.overdue(self.LOTS, 0, 0, "2026-12-03", grace_days=2)["overdue"])
        self.assertTrue(D.overdue(self.LOTS, 0, 0, "2026-12-04", grace_days=2)["overdue"])

    def test_ageing(self):
        self.assertEqual([D.ageing_bucket(d, True) for d in (3, 10, 45, 90)], ["1-7", "8-30", "31-60", "60+"])
        self.assertEqual(D.ageing_bucket(0, False), "Not yet due")


class Header(unittest.TestCase):
    def test_rollup(self):
        a = dict(D.line_totals(100, [(100, 100, 0)]), rate=10)
        b = dict(D.line_totals(100, [(40, 40, 0)]), rate=20, overdue={"overdue": True})
        h = D.header_rollup([a, b])
        self.assertEqual((h["delivery_status"], h["pending_value"], h["overdue_lines"], h["pct_qty"]),
                         ("partially_received", 1200.0, 1, 70.0))
        self.assertEqual(D.header_rollup([a])["delivery_status"], "received")


if __name__ == "__main__":
    unittest.main()
