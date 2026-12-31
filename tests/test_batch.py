"""Tests for the folder batch and the phone script."""

from __future__ import annotations

import os
import shutil
import tempfile
import unittest
from datetime import date

from menu_margin.audit import Contract, audit
from menu_margin.audit_demo import write_demo_files
from menu_margin.batch import run_batch, scan_folder
from menu_margin.phonescript import build_call_script, write_call_script
from menu_margin.statement import OrderLine, StatementLine, StatementMeta

CONTRACT = Contract(commission_pct=20.0)


def make_month(folder: str, label: str, start: date, count: int = 20) -> None:
    tmp = os.path.join(folder, "src-" + label)
    paths = write_demo_files(tmp, seed=5, count=count, start=start, period=label)
    shutil.copy(paths["statement"], os.path.join(folder, label + ".statement.csv"))
    shutil.copy(paths["orders"], os.path.join(folder, label + ".orders.csv"))
    shutil.copy(paths["meta"], os.path.join(folder, label + ".meta.json"))
    shutil.rmtree(tmp)


class Scanning(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def test_pairs_a_statement_with_its_log(self):
        make_month(self.dir, "november-2026", date(2026, 11, 1))
        found = scan_folder(self.dir)
        self.assertEqual([m.label for m in found.months], ["november-2026"])
        self.assertTrue(found.months[0].meta)

    def test_a_statement_without_a_log_is_reported_not_skipped(self):
        make_month(self.dir, "november-2026", date(2026, 11, 1))
        os.remove(os.path.join(self.dir, "november-2026.orders.csv"))
        found = scan_folder(self.dir)
        self.assertEqual(found.months, [])
        self.assertEqual(found.unpaired, ["november-2026"])

    def test_a_log_without_a_statement_is_reported(self):
        make_month(self.dir, "november-2026", date(2026, 11, 1))
        os.remove(os.path.join(self.dir, "november-2026.statement.csv"))
        self.assertEqual(scan_folder(self.dir).unpaired, ["november-2026"])

    def test_months_are_sorted_by_label(self):
        make_month(self.dir, "october-2026", date(2026, 10, 1))
        make_month(self.dir, "november-2026", date(2026, 11, 1))
        labels = [m.label for m in scan_folder(self.dir).months]
        self.assertEqual(labels, ["november-2026", "october-2026"])

    def test_missing_folder_raises(self):
        with self.assertRaises(FileNotFoundError):
            scan_folder(os.path.join(self.dir, "nope"))

    def test_bank_file_is_picked_up_when_present(self):
        make_month(self.dir, "november-2026", date(2026, 11, 1))
        bank = os.path.join(self.dir, "november-2026.bank.csv")
        with open(bank, "w", encoding="utf-8") as fh:
            fh.write("Date,Description,Credit\n2026-12-22,transfer,1000\n")
        self.assertTrue(scan_folder(self.dir).months[0].bank)


class Running(unittest.TestCase):
    def test_each_month_gets_its_files_and_the_overview_is_written(self):
        with tempfile.TemporaryDirectory() as folder:
            make_month(folder, "october-2026", date(2026, 10, 1))
            make_month(folder, "november-2026", date(2026, 11, 1))
            with tempfile.TemporaryDirectory() as out:
                done = run_batch(scan_folder(folder), CONTRACT, out, "ar", date(2026, 12, 31),
                                 "Koshary", "2026-12-31 20:00")
                names = sorted(os.listdir(out))
                month_files = sorted(os.listdir(os.path.join(out, "november-2026")))
        self.assertEqual(len(done.months), 2)
        self.assertIn("trend-ar.html", names)
        self.assertIn("trend.csv", names)
        self.assertIn("audit-report-ar.html", month_files)
        self.assertIn("audit-summary-ar.html", month_files)
        self.assertIn("dispute-letter-ar.txt", month_files)
        self.assertGreaterEqual(len(done.written), 10)

    def test_the_overview_has_both_months(self):
        with tempfile.TemporaryDirectory() as folder:
            make_month(folder, "october-2026", date(2026, 10, 1))
            make_month(folder, "november-2026", date(2026, 11, 1))
            with tempfile.TemporaryDirectory() as out:
                done = run_batch(scan_folder(folder), CONTRACT, out, "en", date(2026, 12, 31))
        self.assertEqual(len(done.trend.rows), 2)
        self.assertGreater(done.trend.at_stake, 0)


def one_month_result():
    statement = [StatementLine("A1", 100.0, 25.0), StatementLine("A2", 200.0, 40.0)]
    orders = {"A1": OrderLine("A1", 100.0), "A2": OrderLine("A2", 200.0)}
    meta = StatementMeta(statement_date=date(2026, 12, 3), period="November 2026")
    return audit(statement, orders, CONTRACT, meta=meta, today=date(2026, 12, 8))


class CallScript(unittest.TestCase):
    def test_script_opens_with_the_total(self):
        script = build_call_script(one_month_result(), "Koshary", "November 2026", "en")
        self.assertIn("5.00 EGP", script)
        self.assertIn("November 2026", script)

    def test_script_names_at_most_three_items(self):
        statement = [StatementLine("O%d" % i, 100.0, 30.0) for i in range(6)]
        orders = {l.order_id: OrderLine(l.order_id, 100.0) for l in statement}
        result = audit(statement, orders, CONTRACT, today=date(2026, 12, 8))
        script = build_call_script(result, "K", "P", "en")
        self.assertEqual(script.count('  - "'), 3)

    def test_script_has_the_deadline_line(self):
        script = build_call_script(one_month_result(), "K", "P", "en")
        self.assertIn("2026-12-10", script)
        self.assertIn("clause 5.4", script)

    def test_a_closed_window_asks_for_a_reopening(self):
        statement = [StatementLine("A1", 100.0, 25.0)]
        orders = {"A1": OrderLine("A1", 100.0)}
        meta = StatementMeta(statement_date=date(2026, 12, 3))
        result = audit(statement, orders, CONTRACT, meta=meta, today=date(2027, 2, 1))
        self.assertIn("reopen", build_call_script(result, "K", "P", "en"))

    def test_arabic_script_is_arabic(self):
        script = build_call_script(one_month_result(), "كشري", "نوفمبر 2026", "ar")
        self.assertIn("سكريبت المكالمة", script)
        self.assertIn("بند 5.4", script)

    def test_clean_month_says_there_is_nothing_to_dispute(self):
        statement = [StatementLine("A1", 100.0, 20.0)]
        orders = {"A1": OrderLine("A1", 100.0)}
        result = audit(statement, orders, CONTRACT, today=date(2026, 12, 8))
        self.assertIn("Nothing to dispute", build_call_script(result, "K", "P", "en"))

    def test_file_name_follows_the_language(self):
        with tempfile.TemporaryDirectory() as tmp:
            en = write_call_script(tmp, one_month_result(), "K", "P", "en")
            ar = write_call_script(tmp, one_month_result(), "K", "P", "ar")
            self.assertTrue(en["path"].endswith("call-script.txt"))
            self.assertTrue(ar["path"].endswith("call-script-ar.txt"))


if __name__ == "__main__":
    unittest.main()
