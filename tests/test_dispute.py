"""Tests for the dispute letter."""

from __future__ import annotations

import os
import tempfile
import unittest
from datetime import date

from menu_margin.audit import Contract, audit
from menu_margin.dispute import build_letter, render_letter_html, write_letter
from menu_margin.statement import OrderLine, StatementLine, StatementMeta

CONTRACT = Contract(commission_pct=20.0)


def result_with(findings: bool = True, today: date = date(2026, 12, 8)):
    statement = [
        StatementLine("A1", 100.0, 25.0 if findings else 20.0),
        StatementLine("A2", 200.0, 40.0),
    ]
    orders = {"A1": OrderLine("A1", 100.0), "A2": OrderLine("A2", 200.0)}
    meta = StatementMeta(statement_date=date(2026, 12, 3), period="November 2026")
    return audit(statement, orders, CONTRACT, meta=meta, today=today)


class Letter(unittest.TestCase):
    def test_subject_names_the_amount(self):
        letter = build_letter(result_with(), "Koshary", "November 2026", "en")
        self.assertIn("Koshary", letter["subject"])
        self.assertIn("5.00", letter["subject"])

    def test_body_carries_the_order_id(self):
        letter = build_letter(result_with(), "Koshary", "November 2026", "en")
        self.assertIn("A1", letter["body"])

    def test_body_cites_the_review_window_and_deadline(self):
        letter = build_letter(result_with(), "Koshary", "November 2026", "en")
        self.assertIn("clause 5.4", letter["body"])
        self.assertIn("2026-12-10", letter["body"])

    def test_a_closed_window_asks_for_a_reopening(self):
        letter = build_letter(result_with(today=date(2027, 2, 1)), "Koshary", "November 2026", "en")
        self.assertIn("reopen", letter["body"])

    def test_arabic_letter_is_arabic(self):
        letter = build_letter(result_with(), "كشري", "نوفمبر 2026", "ar")
        self.assertIn("اعتراض", letter["subject"])
        self.assertIn("بند 5.4", letter["body"])

    def test_support_address_is_left_for_the_owner(self):
        letter = build_letter(result_with(), "K", "P", "en")
        self.assertIn("(-)", letter["body"])
        with_address = build_letter(result_with(), "K", "P", "en", address="partners@example.com")
        self.assertIn("partners@example.com", with_address["body"])

    def test_a_clean_statement_produces_no_claim(self):
        letter = build_letter(result_with(findings=False), "Koshary", "November 2026", "en")
        self.assertIn("nothing to dispute", letter["body"])

    def test_order_ids_are_capped_and_counted(self):
        statement = [StatementLine("O%d" % i, 100.0, 30.0) for i in range(12)]
        orders = {l.order_id: OrderLine(l.order_id, 100.0) for l in statement}
        result = audit(statement, orders, CONTRACT, today=date(2026, 12, 8))
        letter = build_letter(result, "K", "P", "en")
        self.assertIn("and 4 more", letter["body"])

    def test_singular_and_plural_units(self):
        letter = build_letter(result_with(), "K", "P", "en")
        self.assertIn("1 order,", letter["body"])

    def test_html_wraps_the_body_and_is_rtl_in_arabic(self):
        page = render_letter_html(build_letter(result_with(), "ك", "ن", "ar"), "ar", "خطاب")
        self.assertIn('dir="rtl"', page)
        self.assertIn("خطاب", page)

    def test_files_are_written_in_both_languages(self):
        with tempfile.TemporaryDirectory() as tmp:
            en = write_letter(tmp, result_with(), "K", "P", "en")
            ar = write_letter(tmp, result_with(), "K", "P", "ar")
            self.assertTrue(os.path.exists(en["text"]) and os.path.exists(en["html"]))
            self.assertTrue(ar["text"].endswith("-ar.txt"))
            with open(en["text"], encoding="utf-8") as fh:
                first = fh.readline()
        self.assertTrue(first.startswith("Subject:"))


if __name__ == "__main__":
    unittest.main()
