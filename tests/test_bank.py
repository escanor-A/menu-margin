"""Tests for bank credit matching and the audit's payout checks."""

from __future__ import annotations

import os
import tempfile
import unittest
from datetime import date

from menu_margin.audit import Contract, audit
from menu_margin.audit_report import describe, render_html
from menu_margin.bank import CreditLine, default_window, load_credits, match_payout
from menu_margin.statement import OrderLine, StatementError, StatementLine, StatementMeta, load_orders

CONTRACT = Contract(commission_pct=20.0)


def credit(day: int, amount: float, ref: str = "") -> CreditLine:
    return CreditLine(date=date(2026, 12, day), amount=amount, reference=ref)


def line(order_id: str = "A1", gross: float = 100.0, commission: float = 20.0, **kwargs) -> StatementLine:
    return StatementLine(order_id=order_id, gross=gross, commission=commission, **kwargs)


class BankFileReading(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, name: str, text: str) -> str:
        path = os.path.join(self.dir, name)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
        return path

    def test_reads_credit_column(self):
        path = self.write("b.csv", "Date,Description,Credit\n"
                                  "2026-12-12,talabat payout,12450.00\n"
                                  "2026-12-14,rent,-8000\n")
        credits = load_credits(path)
        self.assertEqual(len(credits), 1)
        self.assertEqual(credits[0].amount, 12450.0)
        self.assertEqual(credits[0].date, date(2026, 12, 12))

    def test_arabic_headers(self):
        path = self.write("b.csv", "التاريخ,البيان,المبلغ\n2026-12-12,تحويل طلبات,5000\n")
        credits = load_credits(path)
        self.assertEqual(credits[0].amount, 5000.0)
        self.assertIn("طلبات", credits[0].reference)

    def test_column_map_for_unusual_names(self):
        path = self.write("b.csv", "day;note;in\n12/12/2026;payout;900\n")
        credits = load_credits(path, {"date": "day", "reference": "note", "amount": "in"})
        self.assertEqual(credits[0].amount, 900.0)

    def test_file_without_credits_is_an_error(self):
        path = self.write("b.csv", "Date,Description,Credit\n2026-12-12,rent,-8000\n")
        with self.assertRaises(StatementError):
            load_credits(path)


class Matching(unittest.TestCase):
    def test_single_credit(self):
        match = match_payout(1000.0, [credit(12, 1000.0)])
        self.assertEqual(match.method, "single")
        self.assertAlmostEqual(match.difference, 0.0)

    def test_single_credit_within_tolerance(self):
        match = match_payout(1000.0, [credit(12, 1000.6)])
        self.assertEqual(match.method, "single")

    def test_pair_of_credits(self):
        match = match_payout(1000.0, [credit(12, 700.0), credit(14, 300.0)])
        self.assertEqual(match.method, "pair")
        self.assertEqual(len(match.matched), 2)

    def test_three_credits(self):
        match = match_payout(1000.0, [credit(12, 500.0), credit(13, 300.0), credit(14, 200.0)])
        self.assertEqual(match.method, "triple")

    def test_one_credit_is_preferred_over_two(self):
        match = match_payout(1000.0, [credit(12, 1000.0), credit(14, 600.0), credit(15, 400.0)])
        self.assertEqual(match.method, "single")

    def test_a_credit_below_the_statement_is_a_partial_match(self):
        match = match_payout(1000.0, [credit(12, 400.0)])
        self.assertEqual(match.method, "partial")
        self.assertAlmostEqual(match.difference, -600.0)
        self.assertEqual(len(match.matched), 1)

    def test_nothing_in_the_window_is_no_match_at_all(self):
        match = match_payout(1000.0, [credit(12, 400.0)], earliest=date(2026, 12, 20))
        self.assertEqual(match.method, "none")
        self.assertAlmostEqual(match.difference, -1000.0)
        self.assertEqual(match.matched, [])

    def test_credits_outside_the_window_are_ignored(self):
        match = match_payout(1000.0, [credit(1, 1000.0)], earliest=date(2026, 12, 5))
        self.assertEqual(match.method, "none")

    def test_unused_credits_are_kept_for_reporting(self):
        match = match_payout(1000.0, [credit(12, 1000.0), credit(20, 75.0)])
        self.assertEqual(len(match.unused), 1)
        self.assertAlmostEqual(match.unused[0].amount, 75.0)

    def test_zero_expected_is_refused(self):
        with self.assertRaises(ValueError):
            match_payout(0.0, [credit(12, 10.0)])

    def test_default_window_starts_at_the_statement(self):
        start, end = default_window(date(2026, 12, 3), 60)
        self.assertEqual(start, date(2026, 12, 3))
        self.assertEqual(end, date(2027, 2, 1))


class PayoutFindings(unittest.TestCase):
    def base(self, **kwargs):
        statement = [line("A1", 100.0, 20.0), line("A2", 200.0, 40.0)]
        orders = {"A1": OrderLine("A1", 100.0), "A2": OrderLine("A2", 200.0)}
        meta = StatementMeta(statement_date=date(2026, 12, 3))
        return audit(statement, orders, CONTRACT, meta=meta, today=date(2026, 12, 8), **kwargs)

    def kinds(self, result):
        return sorted(f.kind for f in result.findings)

    def test_a_matching_credit_produces_no_payout_finding(self):
        result = self.base(credits=[credit(20, 240.0)])
        self.assertNotIn("payout_missing", self.kinds(result))
        self.assertNotIn("payout_partial", self.kinds(result))
        self.assertAlmostEqual(result.payout.total, 240.0)

    def test_no_credit_at_all_is_flagged(self):
        result = self.base(credits=[credit(20, 999.0)])
        self.assertIn("payout_missing", self.kinds(result))
        missing = [f for f in result.findings if f.kind == "payout_missing"][0]
        self.assertAlmostEqual(missing.amount, 240.0)

    def test_short_credit_is_flagged_with_the_gap(self):
        result = self.base(credits=[credit(20, 200.0)])
        partial = [f for f in result.findings if f.kind == "payout_partial"]
        self.assertEqual(len(partial), 1)
        self.assertAlmostEqual(partial[0].amount, 40.0)

    def test_extra_credit_in_the_window_is_reported_but_not_counted(self):
        result = self.base(credits=[credit(20, 240.0), credit(22, 500.0)])
        unmatched = [f for f in result.findings if f.kind == "credit_unmatched"]
        self.assertEqual(len(unmatched), 1)
        self.assertEqual(unmatched[0].severity, "low")

    def test_a_credit_after_the_due_date_is_late(self):
        late_credit = CreditLine(date=date(2027, 1, 30), amount=240.0)
        result = self.base(credits=[late_credit])
        late = [f for f in result.findings if f.kind == "payout_late"]
        self.assertEqual(len(late), 1)

    def test_without_credits_the_payout_is_not_reported(self):
        result = self.base()
        self.assertIsNone(result.payout)

    def test_payout_is_in_the_json_payload(self):
        payload = self.base(credits=[credit(20, 240.0)]).as_dict()
        self.assertIsNotNone(payload["payout"])
        self.assertEqual(payload["payout"]["matched_total"], 240.0)


class Wording(unittest.TestCase):
    def test_commission_on_a_cancelled_order_says_why(self):
        statement = [line("A1", 100.0, 20.0, status="cancelled", refund=100.0)]
        result = audit(statement, {"A1": OrderLine("A1", 100.0)}, CONTRACT)
        finding = [f for f in result.findings if f.kind == "commission_overcharge"][0]
        self.assertIn("cancelled", describe(finding, "en"))
        self.assertIn("ملغي", describe(finding, "ar"))


class ItemLevelLogs(unittest.TestCase):
    def test_item_rows_are_added_up_per_order(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "orders.csv")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("order_id,total\nA1,60\nA1,40\nA2,50\n")
            summed = load_orders(path, item_level=True)
            plain = load_orders(path)
        self.assertAlmostEqual(summed["A1"].total, 100.0)
        self.assertAlmostEqual(plain["A1"].total, 60.0)


class PrintLayout(unittest.TestCase):
    def test_print_mode_adds_an_a4_page_rule(self):
        statement = [line("A1", 100.0, 25.0)]
        result = audit(statement, {"A1": OrderLine("A1", 100.0)}, CONTRACT)
        page = render_html(result, "R", "P", "ar", print_mode=True)
        self.assertIn("@page", page)
        self.assertIn("dir=\"rtl\"", page)


if __name__ == "__main__":
    unittest.main()
