"""A folder of months in, a folder of answers out.

The audit is only useful if it runs every month, and nobody remembers to run it.
This reads a folder where the app's exports land, pairs each statement with its
order log, and writes one month's outputs per pair plus the month-over-month
view. Point a cron job or a scheduled task at it and the work is done before the
objection window closes.

File naming, because guessing is worse than a convention:

    november-2026.statement.csv
    november-2026.orders.csv
    november-2026.meta.json      (optional)
    november-2026.bank.csv       (optional)

The part before the first dot is the month's label. A statement with no order
log is reported as a pair that cannot be checked, not skipped in silence.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import date
from typing import Dict, List, Optional, Sequence

from .audit import Contract, audit
from .audit_report import write_audit_report, write_findings_csv
from .bank import load_credits
from .dispute import write_letter
from .statement import StatementMeta, load_orders, load_statement
from .summary import write_summary_sheet
from .trend import MonthInput, TrendResult, build_trend, write_trend_csv, write_trend_report

STATEMENT_SUFFIX = ".statement.csv"
ORDERS_SUFFIX = ".orders.csv"
META_SUFFIX = ".meta.json"
BANK_SUFFIX = ".bank.csv"


@dataclass(frozen=True)
class BatchMonth:
    label: str
    statement: str
    orders: str
    meta: Optional[str] = None
    bank: Optional[str] = None

    def as_month_input(self) -> MonthInput:
        return MonthInput(label=self.label, statement=self.statement, orders=self.orders,
                          meta=self.meta)


@dataclass
class BatchResult:
    months: List[BatchMonth] = field(default_factory=list)
    unpaired: List[str] = field(default_factory=list)
    written: List[str] = field(default_factory=list)
    trend: Optional[TrendResult] = None


def scan_folder(path: str) -> BatchResult:
    """Pair up the files in `path`. Returns what it found and what it could not pair."""
    if not os.path.isdir(path):
        raise FileNotFoundError("%s is not a folder" % path)
    names = sorted(os.listdir(path))
    by_label: Dict[str, Dict[str, str]] = {}
    for name in names:
        full = os.path.join(path, name)
        for suffix, key in ((STATEMENT_SUFFIX, "statement"), (ORDERS_SUFFIX, "orders"),
                            (META_SUFFIX, "meta"), (BANK_SUFFIX, "bank")):
            if name.endswith(suffix):
                label = name[: -len(suffix)]
                by_label.setdefault(label, {})[key] = full
                break

    result = BatchResult()
    for label in sorted(by_label):
        files = by_label[label]
        if "statement" in files and "orders" in files:
            result.months.append(BatchMonth(
                label=label,
                statement=files["statement"],
                orders=files["orders"],
                meta=files.get("meta"),
                bank=files.get("bank"),
            ))
        else:
            result.unpaired.append(label)
    return result


def run_batch(result: BatchResult, contract: Contract, out_dir: str, lang: str = "en",
              today: Optional[date] = None, restaurant: str = "",
              generated_at: str = "") -> BatchResult:
    """Audit every paired month and write its outputs plus the overview."""
    os.makedirs(out_dir, exist_ok=True)
    for month in result.months:
        month_dir = os.path.join(out_dir, _safe(month.label))
        statement = load_statement(month.statement)
        orders = load_orders(month.orders)
        meta = StatementMeta.from_json(month.meta) if month.meta else StatementMeta()
        credits = load_credits(month.bank) if month.bank else ()
        audited = audit(statement, orders, contract, meta=meta, today=today, credits=credits)
        period = meta.period or month.label
        result.written.append(write_audit_report(month_dir, audited, restaurant, period, lang,
                                                 generated_at))
        result.written.append(write_findings_csv(month_dir, audited, lang))
        result.written.append(write_summary_sheet(month_dir, audited, restaurant, period, lang,
                                                  generated_at))
        result.written.append(write_letter(month_dir, audited, restaurant, period, lang,
                                           contract.label)["text"])

    result.trend = build_trend([m.as_month_input() for m in result.months], contract, today)
    result.written.append(write_trend_report(out_dir, result.trend, restaurant, lang, generated_at))
    result.written.append(write_trend_csv(out_dir, result.trend))
    return result


def _safe(label: str) -> str:
    keep = "-_. "
    cleaned = "".join(ch if (ch.isalnum() or ch in keep) else "_" for ch in label).strip()
    return cleaned or "month"
