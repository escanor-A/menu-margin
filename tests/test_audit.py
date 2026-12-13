"""Tests for the statement reader, the audit arithmetic and the audit report."""

from __future__ import annotations

import csv
import os
import tempfile
import unittest
from datetime import date

from menu_margin.audit import (
    Contract,
    add_business_days,
    audit,
    business_days_between,
    expected_commission,
    expected_net,
    implied_net,
    month_after,
)
from menu_margin.audit_demo import write_demo_files
from menu_margin.audit_report import console_summary, describe, render_html, write_findings_csv
from menu_margin.statement import (
    StatementError,
    StatementLine,
    StatementMeta,
    OrderLine,
    load_orders,
    load_statement,
    normalise_status,
    parse_amount,
    parse_date,
)

CONTRACT = Contract(commission_pct=20.0)


def line(order_id="A1", gross=100.0, commission=20.0, **kwargs) -> StatementLine:
    return StatementLine(order_id=order_id, gross=gross, commission=commission, **kwargs)


def kinds(result) -> list:
    return sorted(f.kind for f in result.findings)


class AmountParsing(unittest.TestCase):
    def test_plain_number(self):
        self.assertEqual(parse_amount("120.50", "gross", "row 2"), 120.5)

    def test_thousands_and_currency(self):
        self.assertEqual(parse_amount("1,240.00 EGP", "gross", "row 2"), 1240.0)

    def test_brackets_mean_negative(self):
        self.assertEqual(parse_amount("(45.00)", "net", "row 3"), -45.0)

    def test_arabic_indic_digits(self):
        self.assertEqual(parse_amount("١٢٣٤.٥", "gross", "row 4"), 1234.5)

    def test_blank_is_none(self):
        self.assertIsNone(parse_amount("  ", "refund", "row 5"))

    def test_dash_is_none(self):
        self.assertIsNone(parse_amount("-", "refund", "row 5"))

    def test_rubbish_raises_with_the_row(self):
        with self.assertRaises(StatementError) as ctx:
            parse_amount("abc", "gross", "statement.csv row 9")
        self.assertIn("row 9", str(ctx.exception))


class DateParsing(unittest.TestCase):
    def test_iso(self):
        self.assertEqual(parse_date("2026-11-04", "row 2"), date(2026, 11, 4))

    def test_day_first_slash(self):
        self.assertEqual(parse_date("04/11/2026", "row 2"), date(2026, 11, 4))

    def test_timestamp_is_trimmed(self):
        self.assertEqual(parse_date("2026-11-04T21:10:00", "row 2"), date(2026, 11, 4))

    def test_blank_is_none(self):
        self.assertIsNone(parse_date("", "row 2"))

    def test_bad_date_raises(self):
        with self.assertRaises(StatementError):
            parse_date("31/31/2026", "row 2")


class StatusParsing(unittest.TestCase):
    def test_english(self):
        self.assertEqual(normalise_status("Delivered"), "delivered")

    def test_arabic(self):
        self.assertEqual(normalise_status("ملغي"), "cancelled")

    def test_unknown_is_unknown(self):
        self.assertEqual(normalise_status("pending review"), "unknown")

    def test_empty_is_unknown(self):
        self.assertEqual(normalise_status(None), "unknown")


class FileReading(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, name, text):
        path = os.path.join(self.dir, name)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
        return path

    def test_reads_common_column_names(self):
        path = self.write("s.csv", "Order ID,Total,Commission,Status\n"
                                  "A1,100,20,Delivered\nA2,250,50,Delivered\n")
        lines = load_statement(path)
        self.assertEqual(len(lines), 2)
        self.assertEqual(lines[1].gross, 250.0)
        self.assertEqual(lines[0].status, "delivered")

    def test_net_is_rebuilt_when_the_export_has_no_net_column(self):
        path = self.write("s.csv", "order_id,gross,commission,refund\nA1,100,20,10\n")
        lines = load_statement(path)
        self.assertAlmostEqual(lines[0].net, 70.0)

    def test_column_map_names_unusual_columns(self):
        path = self.write("s.csv", "ref;bill;our cut\nA1;100;20\n")
        mapping = {"order_id": "ref", "gross": "bill", "commission": "our cut"}
        lines = load_statement(path, mapping)
        self.assertEqual(lines[0].gross, 100.0)

    def test_missing_required_column_says_how_to_fix_it(self):
        path = self.write("s.csv", "order_id,commission\nA1,20\n")
        with self.assertRaises(StatementError) as ctx:
            load_statement(path)
        self.assertIn("--map", str(ctx.exception))

    def test_map_pointing_at_a_missing_column_is_an_error(self):
        path = self.write("s.csv", "order_id,gross,commission\nA1,100,20\n")
        with self.assertRaises(StatementError):
            load_statement(path, {"gross": "not here"})

    def test_empty_statement_is_an_error(self):
        path = self.write("s.csv", "order_id,gross,commission\n")
        with self.assertRaises(StatementError):
            load_statement(path)

    def test_negative_gross_is_an_error(self):
        path = self.write("s.csv", "order_id,gross,commission\nA1,-100,20\n")
        with self.assertRaises(StatementError):
            load_statement(path)

    def test_order_log_keeps_one_row_per_order(self):
        path = self.write("o.csv", "order_id,total\nA1,100\nA1,100\nA2,50\n")
        orders = load_orders(path)
        self.assertEqual(sorted(orders), ["A1", "A2"])

    def test_order_log_without_total_is_an_error(self):
        path = self.write("o.csv", "order_id\nA1\n")
        with self.assertRaises(StatementError):
            load_orders(path)


class BusinessDays(unittest.TestCase):
    def test_skips_friday_and_saturday(self):
        # Thursday 3 December 2026 + 1 business day = Sunday 6 December.
        self.assertEqual(add_business_days(date(2026, 12, 3), 1), date(2026, 12, 6))

    def test_five_business_days_from_a_thursday(self):
        self.assertEqual(add_business_days(date(2026, 12, 3), 5), date(2026, 12, 10))

    def test_holiday_is_skipped(self):
        holiday = (date(2026, 12, 6),)
        self.assertEqual(add_business_days(date(2026, 12, 3), 1, holiday), date(2026, 12, 7))

    def test_between_counts_only_business_days(self):
        self.assertEqual(business_days_between(date(2026, 12, 3), date(2026, 12, 10)), 5)

    def test_between_is_negative_when_the_end_is_earlier(self):
        self.assertEqual(business_days_between(date(2026, 12, 10), date(2026, 12, 3)), -5)

    def test_between_same_day_is_zero(self):
        self.assertEqual(business_days_between(date(2026, 12, 3), date(2026, 12, 3)), 0)

    def test_month_after_wraps_the_year(self):
        self.assertEqual(month_after(date(2026, 12, 3), 10), date(2027, 1, 10))

    def test_negative_count_is_refused(self):
        with self.assertRaises(ValueError):
            add_business_days(date(2026, 12, 3), -1)


class ContractRules(unittest.TestCase):
    def test_commission_on_the_full_bill(self):
        self.assertAlmostEqual(expected_commission(line(gross=100.0), CONTRACT), 20.0)

    def test_commission_on_the_food_value(self):
        contract = Contract(commission_pct=20.0, commission_base="food_ex_vat")
        self.assertAlmostEqual(expected_commission(line(gross=114.0), contract), 20.0)

    def test_no_commission_on_a_cancelled_order(self):
        self.assertEqual(expected_commission(line(status="cancelled"), CONTRACT), 0.0)

    def test_refund_does_not_reduce_the_commission_base(self):
        charged = line(gross=200.0, commission=40.0, refund=50.0)
        self.assertAlmostEqual(expected_commission(charged, CONTRACT), 40.0)

    def test_app_retaining_the_delivery_fee_lowers_the_net(self):
        contract = Contract(commission_pct=20.0, app_retains_delivery_fee=True)
        order = line(gross=120.0, commission=24.0, delivery_fee=20.0)
        self.assertAlmostEqual(implied_net(order, contract), 76.0)

    def test_expected_net_matches_a_clean_line(self):
        order = line(gross=100.0, commission=20.0)
        self.assertAlmostEqual(expected_net(order, CONTRACT), 80.0)

    def test_bad_commission_base_is_refused(self):
        with self.assertRaises(StatementError):
            Contract(commission_pct=20.0, commission_base="whatever")

    def test_negative_commission_is_refused(self):
        with self.assertRaises(StatementError):
            Contract(commission_pct=-1)

    def test_contract_json_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "contract.json")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write('{"commission_pct": 22.5, "psp_fee_pct": 1.5, '
                         '"holidays": ["2026-12-06"]}')
            contract = Contract.from_json(path)
        self.assertEqual(contract.commission_pct, 22.5)
        self.assertEqual(contract.holidays, (date(2026, 12, 6),))


class AuditChecks(unittest.TestCase):
    def test_clean_statement_has_nothing_to_report(self):
        statement = [line("A1", 100.0, 20.0), line("A2", 250.0, 50.0)]
        orders = {"A1": OrderLine("A1", 100.0), "A2": OrderLine("A2", 250.0)}
        result = audit(statement, orders, CONTRACT)
        self.assertEqual(result.findings, [])
        self.assertEqual(result.at_stake, 0.0)

    def test_commission_overcharge_is_caught(self):
        statement = [line("A1", 100.0, 25.0)]
        result = audit(statement, {"A1": OrderLine("A1", 100.0)}, CONTRACT)
        self.assertEqual(kinds(result), ["commission_overcharge"])
        self.assertAlmostEqual(result.at_stake, 5.0)

    def test_difference_inside_the_tolerance_is_ignored(self):
        statement = [line("A1", 100.0, 20.5)]
        result = audit(statement, {"A1": OrderLine("A1", 100.0)}, CONTRACT)
        self.assertEqual(result.findings, [])

    def test_undercharge_is_low_severity_and_not_at_stake(self):
        statement = [line("A1", 100.0, 15.0)]
        result = audit(statement, {"A1": OrderLine("A1", 100.0)}, CONTRACT)
        self.assertEqual(kinds(result), ["commission_undercharge"])
        self.assertEqual(result.findings[0].severity, "low")
        self.assertEqual(result.at_stake, 0.0)

    def test_commission_on_a_cancelled_order_is_high_severity(self):
        statement = [line("A1", 100.0, 20.0, status="cancelled", refund=100.0)]
        result = audit(statement, {"A1": OrderLine("A1", 100.0)}, CONTRACT)
        overcharges = [f for f in result.findings if f.kind == "commission_overcharge"]
        self.assertEqual(len(overcharges), 1)
        self.assertEqual(overcharges[0].severity, "high")

    def test_duplicate_order_is_caught(self):
        statement = [line("A1", 100.0, 20.0), line("A1", 100.0, 20.0)]
        result = audit(statement, {"A1": OrderLine("A1", 100.0)}, CONTRACT)
        self.assertIn("duplicate_order", kinds(result))

    def test_order_in_the_statement_only_is_flagged(self):
        statement = [line("A1", 100.0, 20.0)]
        result = audit(statement, {"A9": OrderLine("A9", 100.0)}, CONTRACT)
        self.assertIn("unknown_order", kinds(result))
        self.assertIn("missing_order", kinds(result))

    def test_order_missing_from_the_statement_carries_its_net(self):
        statement = [line("A1", 100.0, 20.0)]
        orders = {"A1": OrderLine("A1", 100.0), "A2": OrderLine("A2", 200.0)}
        result = audit(statement, orders, CONTRACT)
        missing = [f for f in result.findings if f.kind == "missing_order"]
        self.assertEqual(len(missing), 1)
        self.assertAlmostEqual(missing[0].amount, 160.0)

    def test_cancelled_orders_in_the_log_are_not_missing_from_the_statement(self):
        statement = [line("A1", 100.0, 20.0)]
        orders = {"A1": OrderLine("A1", 100.0), "A2": OrderLine("A2", 200.0, status="cancelled")}
        result = audit(statement, orders, CONTRACT)
        self.assertEqual([f for f in result.findings if f.kind == "missing_order"], [])

    def test_status_disagreement_is_flagged(self):
        statement = [line("A1", 100.0, 20.0, status="cancelled")]
        result = audit(statement, {"A1": OrderLine("A1", 100.0, status="delivered")}, CONTRACT)
        self.assertIn("status_mismatch", kinds(result))

    def test_refund_larger_than_the_bill_is_flagged(self):
        statement = [line("A1", 100.0, 0.0, status="refunded", refund=150.0)]
        result = audit(statement, {"A1": OrderLine("A1", 100.0)}, CONTRACT)
        refunds = [f for f in result.findings if f.kind == "refund_over_total"]
        self.assertEqual(len(refunds), 1)
        self.assertAlmostEqual(refunds[0].amount, 50.0)

    def test_a_net_below_the_line_items_is_flagged(self):
        statement = [line("A1", 100.0, 20.0, net_stated=70.0)]
        result = audit(statement, {"A1": OrderLine("A1", 100.0)}, CONTRACT)
        deduction = [f for f in result.findings if f.kind == "unexplained_deduction"]
        self.assertEqual(len(deduction), 1)
        self.assertAlmostEqual(deduction[0].amount, 10.0)

    def test_a_net_above_the_line_items_is_a_credit_not_money_owed(self):
        statement = [line("A1", 100.0, 20.0, net_stated=90.0)]
        result = audit(statement, {"A1": OrderLine("A1", 100.0)}, CONTRACT)
        self.assertEqual(kinds(result), ["unexplained_credit"])
        self.assertEqual(result.at_stake, 0.0)

    def test_payment_fee_above_the_contract_is_flagged(self):
        contract = Contract(commission_pct=20.0, psp_fee_pct=1.0)
        statement = [line("A1", 100.0, 20.0, psp_fee=5.0, net_stated=75.0)]
        result = audit(statement, {"A1": OrderLine("A1", 100.0)}, contract)
        fees = [f for f in result.findings if f.kind == "psp_overcharge"]
        self.assertEqual(len(fees), 1)
        self.assertAlmostEqual(fees[0].amount, 4.0)

    def test_negative_net_is_reported_but_not_counted_as_money_to_chase(self):
        statement = [line("A1", 100.0, 20.0, status="cancelled", refund=100.0)]
        result = audit(statement, {"A1": OrderLine("A1", 100.0)}, CONTRACT)
        negatives = [f for f in result.findings if f.kind == "negative_net"]
        self.assertEqual(len(negatives), 1)
        self.assertLess(negatives[0].amount, 0)

    def test_remittance_below_the_statement_is_flagged(self):
        statement = [line("A1", 100.0, 20.0)]
        meta = StatementMeta(remitted_total=60.0)
        result = audit(statement, {"A1": OrderLine("A1", 100.0)}, CONTRACT, meta=meta)
        short = [f for f in result.findings if f.kind == "payout_short"]
        self.assertEqual(len(short), 1)
        self.assertAlmostEqual(short[0].amount, 20.0)

    def test_deadline_and_payment_date_follow_the_terms(self):
        statement = [line("A1", 100.0, 20.0)]
        meta = StatementMeta(statement_date=date(2026, 12, 3))
        result = audit(statement, {"A1": OrderLine("A1", 100.0)}, CONTRACT,
                       meta=meta, today=date(2026, 12, 8))
        self.assertEqual(result.deadline, date(2026, 12, 10))
        self.assertEqual(result.payment_due, date(2027, 1, 24))
        self.assertEqual(result.days_left, 2)

    def test_a_closed_deadline_is_reported(self):
        statement = [line("A1", 100.0, 20.0)]
        meta = StatementMeta(statement_date=date(2026, 12, 3))
        result = audit(statement, {"A1": OrderLine("A1", 100.0)}, CONTRACT,
                       meta=meta, today=date(2026, 12, 20))
        self.assertIn("review_deadline_passed", kinds(result))
        self.assertLess(result.days_left, 0)

    def test_a_late_remittance_is_reported(self):
        statement = [line("A1", 100.0, 20.0)]
        meta = StatementMeta(statement_date=date(2026, 12, 3), remitted_total=80.0,
                             remitted_on=date(2027, 2, 1))
        result = audit(statement, {"A1": OrderLine("A1", 100.0)}, CONTRACT, meta=meta,
                       today=date(2027, 2, 2))
        self.assertIn("payout_late", kinds(result))

    def test_findings_are_sorted_worst_first(self):
        statement = [line("A1", 100.0, 25.0), line("A2", 100.0, 20.0, net_stated=50.0)]
        result = audit(statement, {"A1": OrderLine("A1", 100.0), "A2": OrderLine("A2", 100.0)},
                       CONTRACT)
        self.assertEqual(result.sorted_findings()[0].severity, "high")

    def test_statement_without_a_net_column_says_so(self):
        statement = [line("A1", 100.0, 20.0)]
        result = audit(statement, {"A1": OrderLine("A1", 100.0)}, CONTRACT)
        self.assertTrue(any("net column" in note for note in result.notes))

    def test_totals_add_up(self):
        statement = [line("A1", 100.0, 20.0), line("A2", 200.0, 40.0)]
        orders = {"A1": OrderLine("A1", 100.0), "A2": OrderLine("A2", 200.0)}
        result = audit(statement, orders, CONTRACT)
        self.assertAlmostEqual(result.totals["gross"], 300.0)
        self.assertAlmostEqual(result.totals["net_stated"], 240.0)
        self.assertAlmostEqual(result.totals["difference"], 0.0)


class AuditReport(unittest.TestCase):
    def result(self):
        statement = [line("A1", 100.0, 25.0, status="delivered")]
        return audit(statement, {"A1": OrderLine("A1", 100.0)}, CONTRACT)

    def test_english_detail_names_the_amounts(self):
        finding = self.result().findings[0]
        text = describe(finding, "en")
        self.assertIn("25", text)
        self.assertIn("20", text)

    def test_arabic_detail_is_arabic(self):
        finding = self.result().findings[0]
        self.assertNotEqual(describe(finding, "ar"), describe(finding, "en"))

    def test_arabic_report_is_right_to_left(self):
        html = render_html(self.result(), "مطعم", "نوفمبر 2026", "ar")
        self.assertIn('dir="rtl"', html)
        self.assertIn("تدقيق", html)

    def test_order_ids_are_escaped(self):
        statement = [line("<script>alert(1)</script>", 100.0, 25.0)]
        result = audit(statement, {}, CONTRACT)
        html = render_html(result, "R", "P", "en")
        self.assertNotIn("<script>alert(1)</script>", html)
        self.assertIn("&lt;script&gt;", html)

    def test_console_summary_names_the_money(self):
        text = console_summary(self.result(), "en", "Koshary", "November 2026")
        self.assertIn("Koshary", text)
        self.assertIn("5", text)

    def test_findings_csv_is_written(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write_findings_csv(tmp, self.result(), "en")
            with open(path, encoding="utf-8") as fh:
                rows = list(csv.reader(fh))
        self.assertEqual(rows[0][0], "severity")
        self.assertEqual(len(rows), 2)

    def test_demo_files_run_end_to_end(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = write_demo_files(tmp, count=20)
            statement = load_statement(paths["statement"])
            orders = load_orders(paths["orders"])
            contract = Contract.from_json(paths["contract"])
            meta = StatementMeta.from_json(paths["meta"])
            result = audit(statement, orders, contract, meta=meta, today=date(2026, 12, 8))
        found = set(kinds(result))
        for expected in ("commission_overcharge", "duplicate_order", "unknown_order",
                         "missing_order", "unexplained_deduction", "payout_short"):
            self.assertIn(expected, found)
        self.assertGreater(result.at_stake, 0)
        self.assertEqual(result.deadline, date(2026, 12, 10))


if __name__ == "__main__":
    unittest.main()
