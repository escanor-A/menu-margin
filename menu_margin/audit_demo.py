"""Synthetic statement and order log, so the audit can be run and read before
anyone hands over their own files.

Every number here is invented. The shapes are the ones a restaurant sees: a
month of delivery orders, a contract rate, and a statement that has been made a
little wrong in the ways statements go wrong.
"""

from __future__ import annotations

import csv
import json
import os
import random
from datetime import date, timedelta
from typing import Dict, List, Tuple

DEMO_CONTRACT = {
    "label": "talabat (synthetic)",
    "commission_pct": 20.0,
    "commission_base": "total_incl_vat",
    "psp_fee_pct": 0.0,
    "vat_pct": 14.0,
    "app_retains_delivery_fee": False,
    "tolerance": 1.0,
    "review_business_days": 5,
    "payment_business_days": 10,
    "payment_anchor_day": 10,
    "holidays": [],
}

DEMO_META = {
    "period": "November 2026 (synthetic)",
    "statement_date": "2026-12-03",
    "remitted_on": "2026-12-24",
}

STATEMENT_FIELDS = [
    "order_id", "date", "status", "gross_total", "food_value", "delivery_fee",
    "commission", "psp_fee", "refund", "compensation", "other_fees", "net_payout",
]
ORDER_FIELDS = ["order_id", "date", "status", "total"]


def _orders(rng: random.Random, count: int, start: date = date(2026, 11, 1)) -> List[Dict[str, object]]:
    orders: List[Dict[str, object]] = []
    day = start
    for i in range(1, count + 1):
        day = day + timedelta(days=1) if i % 9 == 0 else day
        gross = round(rng.choice([145, 168, 190, 212, 240, 275, 310, 355, 420, 485])
                      + rng.choice([0, 0, 0, 5, 10]), 2)
        orders.append({
            "order_id": "TB-2411-%04d" % i,
            "date": day.isoformat(),
            "status": "delivered",
            "total": gross,
            "delivery_fee": 15.0 if gross < 300 else 20.0,
        })
    return orders


def build_demo(seed: int = 7, count: int = 60, start: date = date(2026, 11, 1),
               period: str = "November 2026 (synthetic)") -> Tuple[List[Dict[str, object]], List[Dict[str, object]], Dict[str, object]]:
    """Return (statement rows, order-log rows, meta)."""
    rng = random.Random(seed)
    log = _orders(rng, count, start)
    statement: List[Dict[str, object]] = []

    for order in log:
        gross = float(order["total"])
        delivery = float(order["delivery_fee"])
        status = "delivered"
        refund = 0.0
        compensation = 0.0
        commission = round(gross * 0.20, 2)
        other = 0.0
        row = {
            "order_id": order["order_id"],
            "date": order["date"],
            "status": status,
            "gross_total": "%.2f" % gross,
            "food_value": "%.2f" % (gross - delivery),
            "delivery_fee": "%.2f" % delivery,
            "commission": "%.2f" % commission,
            "psp_fee": "0.00",
            "refund": "%.2f" % refund,
            "compensation": "%.2f" % compensation,
            "other_fees": "%.2f" % other,
            "net_payout": "%.2f" % (gross - commission - delivery * 0 - refund - compensation - other),
        }
        statement.append(row)

    def find(order_id: str) -> Dict[str, object]:
        for row in statement:
            if row["order_id"] == order_id:
                return row
        raise KeyError(order_id)

    # Which orders carry the planted problems: spread through the month, so the
    # demo works for any order count.
    ids = [str(order["order_id"]) for order in log]

    def pick(share: float) -> str:
        return ids[min(len(ids) - 1, max(0, int(len(ids) * share)))]

    overcharge_ids = [pick(0.10), pick(0.30), pick(0.60)]
    cancelled_id = pick(0.20)
    duplicate_id = pick(0.40)
    psp_id = pick(0.50)
    unexplained_id = pick(0.70)
    refund_id = pick(0.75)
    missing_id = pick(0.90)

    # 1. Three orders charged 25% instead of the contracted 20%.
    for order_id in overcharge_ids:
        row = find(order_id)
        gross = float(row["gross_total"])
        row["commission"] = "%.2f" % round(gross * 0.25, 2)
        row["net_payout"] = "%.2f" % round(gross - gross * 0.25, 2)

    # 2. One order the statement marks cancelled, with commission still taken.
    row = find(cancelled_id)
    gross = float(row["gross_total"])
    row["status"] = "cancelled"
    row["refund"] = "%.2f" % gross
    row["net_payout"] = "%.2f" % round(-gross * 0.20, 2)

    # 3. One order duplicated in the statement.
    duplicate = dict(find(duplicate_id))
    statement.append(duplicate)

    # 4. Two orders in the statement that the restaurant never saw.
    for extra_id, gross in (("TB-2411-0901", 275.0), ("TB-2411-0902", 190.0)):
        commission = round(gross * 0.20, 2)
        statement.append({
            "order_id": extra_id,
            "date": "2026-11-22",
            "status": "delivered",
            "gross_total": "%.2f" % gross,
            "food_value": "%.2f" % (gross - 20.0),
            "delivery_fee": "20.00",
            "commission": "%.2f" % commission,
            "psp_fee": "0.00",
            "refund": "0.00",
            "compensation": "0.00",
            "other_fees": "0.00",
            "net_payout": "%.2f" % (gross - commission),
        })

    # 5. One order the statement simply does not list.
    statement = [row for row in statement if row["order_id"] != missing_id]

    # 6. One line whose net is lower than its own deductions explain.
    row = find(unexplained_id)
    row["net_payout"] = "%.2f" % (float(row["net_payout"]) - 250.0)
    row["other_fees"] = "0.00"

    # 7. One order charged a 30 EGP payment fee the contract does not mention.
    row = find(psp_id)
    row["psp_fee"] = "30.00"
    row["net_payout"] = "%.2f" % (float(row["net_payout"]) - 30.0)

    # 8. One refund larger than the bill, which nobody should ever see.
    row = find(refund_id)
    row["status"] = "refunded"
    row["refund"] = "%.2f" % (float(row["gross_total"]) + 120.0)
    row["net_payout"] = "%.2f" % (float(row["gross_total"]) - float(row["commission"])
                                  - float(row["refund"]))

    # The log does not agree with the statement on the cancelled order.
    log_rows = []
    for order in log:
        item = dict(order)
        if item["order_id"] == cancelled_id:
            item["status"] = "delivered"
        log_rows.append(item)

    # What the app actually sent to the bank: the statement's own total, less one
    # order it dropped. That is the case the allocation can name exactly.
    stated_total = sum(float(row["net_payout"]) for row in statement)
    dropped = statement[len(statement) // 2]
    meta = dict(DEMO_META)
    meta["period"] = period
    meta["statement_date"] = _statement_date(start).isoformat()
    meta["remitted_total"] = round(stated_total - float(dropped["net_payout"]), 2)
    meta["note"] = ("synthetic: the bank transfer is exactly one order (%s) below the "
                    "statement total" % dropped["order_id"])
    return statement, log_rows, meta


def _statement_date(start: date) -> date:
    """Statements arrive in the first days of the following month."""
    year = start.year + (1 if start.month == 12 else 0)
    month = 1 if start.month == 12 else start.month + 1
    return date(year, month, 3)


def write_demo_files(out_dir: str, seed: int = 7, count: int = 60,
                     start: date = date(2026, 11, 1),
                     period: str = "November 2026 (synthetic)") -> Dict[str, str]:
    os.makedirs(out_dir, exist_ok=True)
    statement, log_rows, meta = build_demo(seed=seed, count=count, start=start, period=period)

    statement_path = os.path.join(out_dir, "statement.csv")
    with open(statement_path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=STATEMENT_FIELDS)
        writer.writeheader()
        for row in statement:
            writer.writerow(row)

    orders_path = os.path.join(out_dir, "orders.csv")
    with open(orders_path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=ORDER_FIELDS)
        writer.writeheader()
        for row in log_rows:
            writer.writerow({key: row[key] for key in ORDER_FIELDS})

    contract_path = os.path.join(out_dir, "contract.json")
    with open(contract_path, "w", encoding="utf-8") as fh:
        json.dump(DEMO_CONTRACT, fh, indent=2, ensure_ascii=False)
        fh.write("\n")

    meta_path = os.path.join(out_dir, "statement-meta.json")
    with open(meta_path, "w", encoding="utf-8") as fh:
        json.dump(meta, fh, indent=2, ensure_ascii=False)
        fh.write("\n")

    return {
        "statement": statement_path,
        "orders": orders_path,
        "contract": contract_path,
        "meta": meta_path,
    }
