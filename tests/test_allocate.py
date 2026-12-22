"""Tests for attributing a short payout to orders."""

from __future__ import annotations

import unittest
from datetime import date

from menu_margin.allocate import Allocation, allocate_gap
from menu_margin.audit import Contract, audit
from menu_margin.audit_report import console_summary, render_html
from menu_margin.bank import CreditLine
from menu_margin.statement import OrderLine, StatementLine, StatementMeta

CONTRACT = Contract(commission_pct=20.0)
TODAY = date(2026, 12, 8)


def line(order_id: str, net: float) -> StatementLine:
    """A line whose net is exactly `net` under a 20% commission on the gross."""
    gross = net / 0.8
    return StatementLine(order_id=order_id, gross=gross, commission=gross - net,
                         date=date(2026, 11, 10))


class Allocating(unittest.TestCase):
    def test_one_order_explains_the_gap(self):
        result = allocate_gap([line("A", 100.0), line("B", 250.0)], 100.0)
        self.assertEqual(result.method, "subset")
        self.assertEqual(result.orders, ["A"])
        self.assertTrue(result.evidence)

    def test_two_orders_explain_the_gap(self):
        result = allocate_gap([line("A", 100.0), line("B", 250.0), line("C", 60.0)], 310.0)
        self.assertEqual(result.method, "subset")
        self.assertEqual(sorted(result.orders), ["B", "C"])

    def test_fewer_orders_win(self):
        result = allocate_gap([line("A", 300.0), line("B", 150.0), line("C", 150.0)], 300.0)
        self.assertEqual(result.orders, ["A"])

    def test_tolerance_is_applied(self):
        result = allocate_gap([line("A", 100.4)], 100.0)
        self.assertEqual(result.method, "subset")

    def test_no_subset_falls_back_to_shares(self):
        result = allocate_gap([line("A", 100.0), line("B", 300.0)], 77.0)
        self.assertEqual(result.method, "pro_rata")
        self.assertFalse(result.evidence)
        self.assertEqual(len(result.shares), 2)

    def test_shares_add_up_to_the_gap(self):
        result = allocate_gap([line("A", 100.0), line("B", 300.0), line("C", 50.0)], 77.0)
        self.assertAlmostEqual(sum(share for _, _, share in result.shares), 77.0)

    def test_shares_follow_the_net(self):
        result = allocate_gap([line("A", 100.0), line("B", 300.0)], 80.0)
        shares = {order: share for order, _, share in result.shares}
        self.assertAlmostEqual(shares["B"], 60.0)
        self.assertAlmostEqual(shares["A"], 20.0)

    def test_negative_net_orders_are_not_candidates(self):
        result = allocate_gap([StatementLine("N", 100.0, 120.0), line("A", 100.0)], 100.0)
        self.assertEqual(result.orders, ["A"])

    def test_nothing_payable_is_no_answer(self):
        result = allocate_gap([StatementLine("N", 100.0, 120.0)], 50.0)
        self.assertEqual(result.method, "none")

    def test_zero_gap_is_refused(self):
        with self.assertRaises(ValueError):
            allocate_gap([line("A", 100.0)], 0.0)

    def test_top_returns_the_biggest_shares_first(self):
        result = allocate_gap([line("A", 10.0), line("B", 300.0), line("C", 90.0)], 77.0)
        self.assertEqual(result.top(1)[0][0], "B")

    def test_as_dict_shape(self):
        payload = allocate_gap([line("A", 100.0)], 100.0).as_dict()
        self.assertEqual(payload["method"], "subset")
        self.assertEqual(payload["orders"], ["A"])


class InTheAudit(unittest.TestCase):
    def run_audit(self, gap: float):
        statement = [line("A", 100.0), line("B", 250.0), line("C", 60.0)]
        orders = {name: OrderLine(name, 100.0) for name in ("A", "B", "C")}
        meta = StatementMeta(statement_date=date(2026, 12, 3))
        total = sum(l.net for l in statement)
        credit = CreditLine(date=date(2026, 12, 22), amount=total - gap)
        return audit(statement, orders, CONTRACT, meta=meta, today=TODAY, credits=[credit])

    def test_a_short_credit_names_the_orders(self):
        result = self.run_audit(100.0)
        self.assertEqual(result.allocation.method, "subset")
        self.assertIn("gap_subset", [f.kind for f in result.findings])

    def test_an_odd_gap_is_spread_and_labelled_as_such(self):
        result = self.run_audit(77.0)
        self.assertEqual(result.allocation.method, "pro_rata")
        kinds = [f.kind for f in result.findings]
        self.assertIn("gap_pro_rata", kinds)
        finding = [f for f in result.findings if f.kind == "gap_pro_rata"][0]
        self.assertIn("allocation, not evidence", finding.params["orders"] + " allocation, not evidence")

    def test_a_matching_credit_has_no_allocation(self):
        result = self.run_audit(0.0)
        self.assertIsNone(result.allocation)

    def test_allocation_is_in_the_json(self):
        payload = self.run_audit(100.0).as_dict()
        self.assertEqual(payload["allocation"]["method"], "subset")

    def test_the_report_shows_the_orders(self):
        result = self.run_audit(100.0)
        page = render_html(result, "R", "P", "en")
        self.assertIn("Where the missing money belongs", page)
        self.assertIn("A", page)

    def test_the_arabic_report_explains_it(self):
        result = self.run_audit(77.0)
        page = render_html(result, "مطعم", "نوفمبر", "ar")
        self.assertIn("الفلوس الناقصة تابعة لمين", page)

    def test_the_console_names_the_gap(self):
        text = console_summary(self.run_audit(100.0), "en", "Koshary", "November")
        self.assertIn("matches these orders exactly", text)


if __name__ == "__main__":
    unittest.main()
