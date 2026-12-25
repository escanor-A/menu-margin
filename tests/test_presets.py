"""Tests for the shipped column presets and the one-page summary."""

from __future__ import annotations

import os
import tempfile
import unittest
from datetime import date

from menu_margin.audit import Contract, audit
from menu_margin.summary import render_summary, write_summary_sheet
from menu_margin.statement import StatementLine, OrderLine, load_mapping, load_orders, load_statement

PRESETS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "presets")
CONTRACT = Contract(commission_pct=20.0)


def preset(name: str) -> dict:
    mapping = load_mapping(os.path.join(PRESETS, name))
    mapping.pop("_comment", None)
    return mapping


class PresetFiles(unittest.TestCase):
    def test_every_preset_is_readable(self):
        for name in ("orders-one-row", "orders-item-lines", "orders-arabic", "statement-english"):
            with self.subTest(preset=name):
                self.assertTrue(preset(name + ".json"))

    def test_arabic_preset_reads_an_arabic_export(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "orders.csv")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("رقم الفاتورة,الإجمالي,الحالة,التاريخ\n"
                         "A1,240,تم التسليم,2026-11-04\n")
            orders = load_orders(path, preset("orders-arabic.json"))
        self.assertEqual(orders["A1"].total, 240.0)
        self.assertEqual(orders["A1"].status, "delivered")

    def test_item_preset_sums_rows(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "orders.csv")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("Order No,Item Total,Business Date\n"
                         "A1,120,2026-11-04\nA1,130,2026-11-04\n")
            orders = load_orders(path, preset("orders-item-lines.json"), item_level=True)
        self.assertEqual(orders["A1"].total, 250.0)

    def test_statement_preset_reads_the_apps_wording(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "statement.csv")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("Order ID,Total Order Value,Commission,Order Status,Net Payout,Refund,PSP Fees\n"
                         "A1,250,50,Delivered,200,0,0\n")
            lines = load_statement(path, preset("statement-english.json"))
        self.assertEqual(lines[0].gross, 250.0)
        self.assertEqual(lines[0].net_stated, 200.0)

    def test_a_preset_pointing_at_a_missing_column_says_so(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "orders.csv")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("id,total\nA1,100\n")
            with self.assertRaises(Exception):
                load_orders(path, preset("orders-arabic.json"))


class SummarySheet(unittest.TestCase):
    def result(self):
        statement = [StatementLine("A1", 100.0, 25.0), StatementLine("A2", 200.0, 40.0)]
        orders = {"A1": OrderLine("A1", 100.0), "A2": OrderLine("A2", 200.0)}
        return audit(statement, orders, CONTRACT, today=date(2026, 12, 8))

    def test_summary_carries_the_headline_numbers(self):
        page = render_summary(self.result(), "Koshary", "November 2026", "en", "2026-12-25")
        self.assertIn("Money to chase", page)
        self.assertIn("5.00", page)

    def test_arabic_summary_is_right_to_left(self):
        page = render_summary(self.result(), "كشري", "نوفمبر 2026", "ar", "2026-12-25")
        self.assertIn('dir="rtl"', page)
        self.assertIn("تدقيق الكشف", page)

    def test_summary_shows_at_most_five_findings(self):
        statement = [StatementLine("O%d" % i, 100.0, 30.0) for i in range(8)]
        orders = {l.order_id: OrderLine(l.order_id, 100.0) for l in statement}
        result = audit(statement, orders, CONTRACT, today=date(2026, 12, 8))
        page = render_summary(result, "R", "P", "en", "now")
        self.assertEqual(page.count("<tr><td>Commission above the contract"), 5)

    def test_summary_file_name_follows_the_language(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write_summary_sheet(tmp, self.result(), "R", "P", "ar", "now")
            self.assertTrue(os.path.basename(path).endswith("-ar.html"))
            self.assertTrue(os.path.exists(path))


if __name__ == "__main__":
    unittest.main()
