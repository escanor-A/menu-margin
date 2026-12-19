"""Tests for the month-over-month view."""

from __future__ import annotations

import csv
import json
import os
import tempfile
import unittest
from datetime import date

from menu_margin.audit import Contract
from menu_margin.audit_demo import write_demo_files
from menu_margin.trend import (
    MonthInput,
    TrendError,
    audit_month,
    build_trend,
    console_trend,
    load_manifest,
    render_trend_html,
    write_demo_trend,
    write_trend_csv,
)

CONTRACT = Contract(commission_pct=20.0)
TODAY = date(2026, 12, 19)


def months_in(tmp: str, count: int = 2):
    """Write `count` synthetic months into a temp dir and return MonthInputs."""
    out = []
    for index in range(count):
        start = date(2026, 9 + index, 1)
        label = "Month %d" % (index + 1)
        paths = write_demo_files(os.path.join(tmp, "m%d" % index), seed=7 + index,
                                 count=40, start=start, period=label)
        out.append(MonthInput(label=label, statement=paths["statement"],
                              orders=paths["orders"], meta=paths["meta"]))
    return out


class Manifest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, payload) -> str:
        path = os.path.join(self.dir, "months.json")
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(payload, fh)
        return path

    def test_object_with_months_key(self):
        path = self.write({"months": [{"label": "Nov", "statement": "s.csv", "orders": "o.csv"}]})
        months = load_manifest(path)
        self.assertEqual(months[0].label, "Nov")
        self.assertIsNone(months[0].meta)

    def test_bare_list_is_accepted(self):
        path = self.write([{"label": "Nov", "statement": "s.csv", "orders": "o.csv",
                            "meta": "m.json"}])
        self.assertEqual(load_manifest(path)[0].meta, "m.json")

    def test_missing_field_is_an_error(self):
        path = self.write({"months": [{"label": "Nov", "statement": "s.csv"}]})
        with self.assertRaises(TrendError):
            load_manifest(path)

    def test_empty_list_is_an_error(self):
        path = self.write({"months": []})
        with self.assertRaises(TrendError):
            load_manifest(path)


class Rows(unittest.TestCase):
    def test_one_month_carries_its_rates(self):
        with tempfile.TemporaryDirectory() as tmp:
            month = months_in(tmp, 1)[0]
            row = audit_month(month, CONTRACT, today=TODAY)
        self.assertGreater(row.gross, 0)
        self.assertAlmostEqual(row.charged_rate, 100.0 * row.commission_charged / row.gross)
        self.assertAlmostEqual(row.expected_rate, 100.0 * row.commission_expected / row.gross)

    def test_charged_rate_is_above_the_contract_in_the_demo(self):
        with tempfile.TemporaryDirectory() as tmp:
            row = audit_month(months_in(tmp, 1)[0], CONTRACT, today=TODAY)
        self.assertGreater(row.charged_rate, row.expected_rate)

    def test_at_stake_share(self):
        with tempfile.TemporaryDirectory() as tmp:
            row = audit_month(months_in(tmp, 1)[0], CONTRACT, today=TODAY)
        self.assertAlmostEqual(row.at_stake_pct, 100.0 * row.at_stake / row.gross)

    def test_months_are_sorted_by_statement_date(self):
        with tempfile.TemporaryDirectory() as tmp:
            months = months_in(tmp, 3)
            result = build_trend(list(reversed(months)), CONTRACT, today=TODAY)
        dates = [r.statement_date for r in result.rows]
        self.assertEqual(dates, sorted(dates))

    def test_totals_add_up(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = build_trend(months_in(tmp, 3), CONTRACT, today=TODAY)
        self.assertAlmostEqual(result.gross, sum(r.gross for r in result.rows))
        self.assertAlmostEqual(result.at_stake, sum(r.at_stake for r in result.rows))

    def test_worst_month_is_the_biggest_gap(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = build_trend(months_in(tmp, 3), CONTRACT, today=TODAY)
        self.assertEqual(result.worst().at_stake, max(r.at_stake for r in result.rows))

    def test_first_and_last(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = build_trend(months_in(tmp, 3), CONTRACT, today=TODAY)
        first, last = result.first_and_last()
        self.assertLessEqual(first.statement_date, last.statement_date)

    def test_missed_deadlines_are_counted(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = build_trend(months_in(tmp, 2), CONTRACT, today=date(2027, 6, 1))
        self.assertEqual(result.missed_deadlines(), 2)

    def test_open_deadline_is_not_counted_as_missed(self):
        with tempfile.TemporaryDirectory() as tmp:
            month = months_in(tmp, 1)[0]
            result = build_trend([month], CONTRACT, today=date(2026, 10, 4))
        self.assertEqual(result.missed_deadlines(), 0)
        self.assertEqual(result.rows[0].deadline_state, "open")

    def test_payout_state_is_unknown_without_a_bank_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = build_trend(months_in(tmp, 1), CONTRACT, today=TODAY)
        self.assertEqual(result.rows[0].payout_state, "unknown")
        self.assertIn("note_no_bank", result.notes)


class Rendering(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.result = build_trend(months_in(self.tmp.name, 2), CONTRACT, today=TODAY)

    def tearDown(self):
        self.tmp.cleanup()

    def test_console_lists_the_months_and_the_total(self):
        text = console_trend(self.result, "en", "Koshary")
        self.assertIn("Month 1", text)
        self.assertIn("Month 2", text)
        self.assertIn("All months", text)

    def test_arabic_console_is_arabic(self):
        text = console_trend(self.result, "ar", "كشري")
        self.assertIn("كل الشهور", text)

    def test_arabic_report_is_right_to_left(self):
        page = render_trend_html(self.result, "كشري", "ar", "2026-12-19 20:00")
        self.assertIn('dir="rtl"', page)
        self.assertIn("تدقيق الكشوف", page)

    def test_english_report_names_both_months(self):
        page = render_trend_html(self.result, "Koshary", "en", "2026-12-19 20:00")
        self.assertIn("Month 1", page)
        self.assertIn("Month 2", page)

    def test_csv_has_one_row_per_month_plus_a_total_free_header(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write_trend_csv(tmp, self.result)
            with open(path, encoding="utf-8") as fh:
                rows = list(csv.reader(fh))
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[0][0], "month")
        self.assertEqual(rows[1][0], "Month 1")


class Demo(unittest.TestCase):
    def test_demo_writes_three_months_and_audits_them(self):
        with tempfile.TemporaryDirectory() as tmp:
            manifest = write_demo_trend(tmp, "ar")
            months = load_manifest(manifest)
            result = build_trend(months, CONTRACT, today=TODAY)
        self.assertEqual(len(months), 3)
        self.assertEqual(len(result.rows), 3)
        self.assertGreater(result.at_stake, 0)
        self.assertIn("سبتمبر", months[0].label)

    def test_json_payload_has_totals(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = build_trend(load_manifest(write_demo_trend(tmp)), CONTRACT, today=TODAY)
        payload = result.as_dict()
        self.assertEqual(len(payload["months"]), 3)
        self.assertIn("at_stake", payload["totals"])


if __name__ == "__main__":
    unittest.main()
