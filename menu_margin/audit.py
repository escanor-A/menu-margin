"""The audit: recompute what the app should have deducted, and what it did.

The app's statement is a set of line items, and the restaurant's own log is the
other half. Checking one against the other answers the question a restaurant
owner actually asks at month end: is the money that reached the bank the money
this month's orders should have produced?

Everything here is arithmetic over two files. The rules it applies come from the
restaurant's own contract (the LOA), because Talabat and the other apps set the
rate per restaurant and do not publish one. The defaults follow Talabat's Egypt
restaurant terms, where commission is charged on the Total Order Value including
the delivery fee, and where a refund does not reduce the commission (clause 6.12).
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from .allocate import Allocation, allocate_gap
from .bank import CreditLine, PayoutMatch, default_window, match_payout
from .statement import (
    CANCELLED,
    DELIVERED,
    PARTIAL_REFUND,
    REFUNDED,
    UNKNOWN_STATUS,
    OrderLine,
    StatementError,
    StatementLine,
    StatementMeta,
)

# Egypt's weekend is Friday and Saturday, so a business day is any other day.
EGYPT_WEEKEND = (4, 5)

SEVERITY_ORDER = {"high": 3, "medium": 2, "low": 1}

# Kinds that mean the restaurant is owed money, in the order a person should
# deal with them.
KIND_ORDER = (
    "payout_missing",
    "payout_partial",
    "gap_subset",
    "duplicate_order",
    "missing_order",
    "unexplained_deduction",
    "commission_overcharge",
    "payout_short",
    "refund_over_total",
    "psp_overcharge",
    "unknown_order",
    "status_mismatch",
    "review_deadline_passed",
    "payout_late",
    "negative_net",
    "commission_undercharge",
    "unexplained_credit",
    "payout_overpaid",
    "credit_unmatched",
    "gap_pro_rata",
)


def is_business_day(day: date, holidays: Iterable[date] = ()) -> bool:
    return day.weekday() not in EGYPT_WEEKEND and day not in set(holidays)


def add_business_days(start: date, count: int, holidays: Iterable[date] = ()) -> date:
    """The date `count` business days after `start`, not counting `start` itself."""
    if count < 0:
        raise ValueError("count cannot be negative")
    holidays = set(holidays)
    day = start
    added = 0
    while added < count:
        day += timedelta(days=1)
        if is_business_day(day, holidays):
            added += 1
    return day


def business_days_between(start: date, end: date, holidays: Iterable[date] = ()) -> int:
    """Business days from `start` to `end`, not counting `start`. Negative if
    `end` is before `start`."""
    if end == start:
        return 0
    holidays = set(holidays)
    sign = 1 if end > start else -1
    first, last = (start, end) if sign > 0 else (end, start)
    count = 0
    day = first
    while day < last:
        day += timedelta(days=1)
        if is_business_day(day, holidays):
            count += 1
    return sign * count


def month_after(day: date, anchor_day: int) -> date:
    year = day.year + (1 if day.month == 12 else 0)
    month = 1 if day.month == 12 else day.month + 1
    return date(year, month, anchor_day)


@dataclass(frozen=True)
class Contract:
    """The commercial terms the restaurant signed, as far as the audit needs them."""

    commission_pct: float
    commission_base: str = "total_incl_vat"
    psp_fee_pct: float = 0.0
    vat_pct: float = 14.0
    app_retains_delivery_fee: bool = False
    tolerance: float = 1.0
    review_business_days: int = 5
    payment_business_days: int = 10
    payment_anchor_day: int = 10
    holidays: Tuple[date, ...] = ()
    label: str = "delivery app"

    def __post_init__(self) -> None:
        if not 0 <= self.commission_pct < 100:
            raise StatementError("commission_pct must be between 0 and 100")
        if not 0 <= self.psp_fee_pct < 100:
            raise StatementError("psp_fee_pct must be between 0 and 100")
        if self.commission_base not in ("total_incl_vat", "food_ex_vat"):
            raise StatementError(
                "commission_base must be 'total_incl_vat' or 'food_ex_vat', not %r"
                % self.commission_base
            )
        if self.tolerance < 0:
            raise StatementError("tolerance cannot be negative")
        if self.review_business_days < 0 or self.payment_business_days < 0:
            raise StatementError("business day counts cannot be negative")

    @classmethod
    def from_json(cls, path: str) -> "Contract":
        with open(path, encoding="utf-8-sig") as fh:
            raw = json.load(fh)
        if not isinstance(raw, dict):
            raise StatementError("contract %s must be a JSON object" % path)
        if "commission_pct" not in raw:
            raise StatementError("contract %s needs commission_pct" % path)
        holidays: List[date] = []
        for item in raw.get("holidays") or []:
            try:
                holidays.append(date.fromisoformat(str(item)))
            except ValueError:
                raise StatementError("contract %s: %r is not a YYYY-MM-DD date" % (path, item)) from None
        return cls(
            commission_pct=float(raw["commission_pct"]),
            commission_base=str(raw.get("commission_base", "total_incl_vat")),
            psp_fee_pct=float(raw.get("psp_fee_pct", 0.0)),
            vat_pct=float(raw.get("vat_pct", 14.0)),
            app_retains_delivery_fee=bool(raw.get("app_retains_delivery_fee", False)),
            tolerance=float(raw.get("tolerance", 1.0)),
            review_business_days=int(raw.get("review_business_days", 5)),
            payment_business_days=int(raw.get("payment_business_days", 10)),
            payment_anchor_day=int(raw.get("payment_anchor_day", 10)),
            holidays=tuple(holidays),
            label=str(raw.get("label", "delivery app")),
        )

    def as_dict(self) -> Dict[str, object]:
        return {
            "commission_pct": self.commission_pct,
            "commission_base": self.commission_base,
            "psp_fee_pct": self.psp_fee_pct,
            "vat_pct": self.vat_pct,
            "app_retains_delivery_fee": self.app_retains_delivery_fee,
            "tolerance": self.tolerance,
            "review_business_days": self.review_business_days,
            "payment_business_days": self.payment_business_days,
            "payment_anchor_day": self.payment_anchor_day,
            "holidays": [d.isoformat() for d in self.holidays],
            "label": self.label,
        }


@dataclass(frozen=True)
class Finding:
    """One thing in the statement that does not match the contract or the log."""

    kind: str
    order_id: str
    amount: float
    severity: str
    params: Mapping[str, object] = field(default_factory=dict)
    row: int = 0

    @property
    def rank(self) -> Tuple[int, int, float]:
        try:
            kind_rank = len(KIND_ORDER) - KIND_ORDER.index(self.kind)
        except ValueError:
            kind_rank = 0
        return (SEVERITY_ORDER.get(self.severity, 0), kind_rank, abs(self.amount))

    def as_dict(self) -> Dict[str, object]:
        payload = {
            "kind": self.kind,
            "order_id": self.order_id,
            "amount": round(self.amount, 2),
            "severity": self.severity,
            "row": self.row,
        }
        payload.update({k: (v.isoformat() if isinstance(v, date) else v) for k, v in self.params.items()})
        return payload


def commission_base_amount(line: StatementLine, contract: Contract) -> float:
    """The amount commission is charged on.

    Talabat's Egypt terms define commission on the Total Order Value, which
    includes the delivery fee and is taken before any partial refund (clause
    6.12). A contract written on the food value alone is handled by taking the
    VAT out of the bill first.
    """
    if contract.commission_base == "total_incl_vat":
        return line.gross
    return line.gross / (1 + contract.vat_pct / 100.0)


def expected_commission(line: StatementLine, contract: Contract) -> float:
    """What the contract says commission should be on this order."""
    if line.status in (CANCELLED, REFUNDED):
        # Nothing was delivered, so there is nothing to take commission on.
        return 0.0
    return commission_base_amount(line, contract) * contract.commission_pct / 100.0


def expected_psp(line: StatementLine, contract: Contract) -> float:
    return line.gross * contract.psp_fee_pct / 100.0


def implied_net(line: StatementLine, contract: Contract) -> float:
    """What the line items on the statement add up to, before trusting its net."""
    retained_delivery = line.delivery_fee if contract.app_retains_delivery_fee else 0.0
    return (line.gross - line.commission - line.psp_fee - line.other_fees
            - line.refund - line.compensation - retained_delivery)


def expected_net(line: StatementLine, contract: Contract) -> float:
    """What the restaurant should receive for this order under the contract."""
    retained_delivery = line.delivery_fee if contract.app_retains_delivery_fee else 0.0
    return (line.gross - expected_commission(line, contract) - expected_psp(line, contract)
            - line.other_fees - line.refund - line.compensation - retained_delivery)


@dataclass
class AuditResult:
    contract: Contract
    findings: List[Finding]
    totals: Dict[str, float]
    statement_lines: int
    orders_in_log: int
    matched: int
    deadline: Optional[date] = None
    payment_due: Optional[date] = None
    days_left: Optional[int] = None
    meta: StatementMeta = field(default_factory=StatementMeta)
    notes: List[str] = field(default_factory=list)
    payout: Optional[PayoutMatch] = None
    allocation: Optional[Allocation] = None

    @property
    def at_stake(self) -> float:
        """Money that looks like it should have reached the restaurant, in EGP."""
        return sum(f.amount for f in self.findings if f.amount > 0 and f.severity != "low")

    def by_kind(self) -> Dict[str, float]:
        totals: Dict[str, float] = {}
        for finding in self.findings:
            if finding.amount > 0 and finding.severity != "low":
                totals[finding.kind] = totals.get(finding.kind, 0.0) + finding.amount
        return totals

    def count_by_kind(self) -> Dict[str, int]:
        counts: Dict[str, int] = {}
        for finding in self.findings:
            counts[finding.kind] = counts.get(finding.kind, 0) + 1
        return counts

    def sorted_findings(self) -> List[Finding]:
        return sorted(self.findings, key=lambda f: f.rank, reverse=True)

    def as_dict(self) -> Dict[str, object]:
        return {
            "contract": self.contract.as_dict(),
            "statement_lines": self.statement_lines,
            "orders_in_log": self.orders_in_log,
            "matched": self.matched,
            "totals": {k: round(v, 2) for k, v in self.totals.items()},
            "at_stake": round(self.at_stake, 2),
            "at_stake_by_kind": {k: round(v, 2) for k, v in self.by_kind().items()},
            "deadline": self.deadline.isoformat() if self.deadline else None,
            "payment_due": self.payment_due.isoformat() if self.payment_due else None,
            "days_left": self.days_left,
            "findings": [f.as_dict() for f in self.sorted_findings()],
            "payout": self.payout.as_dict() if self.payout else None,
            "allocation": self.allocation.as_dict() if self.allocation else None,
            "notes": list(self.notes),
        }


def audit(
    statement: Sequence[StatementLine],
    orders: Mapping[str, OrderLine],
    contract: Contract,
    meta: Optional[StatementMeta] = None,
    today: Optional[date] = None,
    credits: Sequence[CreditLine] = (),
    credit_window_days: int = 60,
) -> AuditResult:
    """Check the statement against the contract and the restaurant's own log."""
    meta = meta or StatementMeta()
    today = today or date.today()
    tol = contract.tolerance
    findings: List[Finding] = []

    seen: Dict[str, int] = {}
    totals = {
        "gross": 0.0,
        "commission_charged": 0.0,
        "commission_expected": 0.0,
        "psp_charged": 0.0,
        "psp_expected": 0.0,
        "refunds": 0.0,
        "compensation": 0.0,
        "other_fees": 0.0,
        "delivery_retained": 0.0,
        "net_stated": 0.0,
        "net_implied": 0.0,
        "net_expected": 0.0,
    }
    matched = 0
    statement_ids = set()

    for line in statement:
        statement_ids.add(line.order_id)
        seen[line.order_id] = seen.get(line.order_id, 0) + 1
        order = orders.get(line.order_id)
        if order is not None:
            matched += 1

        totals["gross"] += line.gross
        totals["commission_charged"] += line.commission
        totals["commission_expected"] += expected_commission(line, contract)
        totals["psp_charged"] += line.psp_fee
        totals["psp_expected"] += expected_psp(line, contract)
        totals["refunds"] += line.refund
        totals["compensation"] += line.compensation
        totals["other_fees"] += line.other_fees
        totals["delivery_retained"] += line.delivery_fee if contract.app_retains_delivery_fee else 0.0
        totals["net_stated"] += line.net
        totals["net_implied"] += implied_net(line, contract)
        totals["net_expected"] += expected_net(line, contract)

        if seen[line.order_id] > 1:
            findings.append(Finding(
                kind="duplicate_order",
                order_id=line.order_id,
                amount=line.deductions,
                severity="high",
                params={"times": seen[line.order_id], "net": round(line.net, 2)},
                row=line.row,
            ))

        expected = expected_commission(line, contract)
        diff = line.commission - expected
        if diff > tol:
            share = diff / expected if expected > 0 else 1.0
            severity = "high" if line.status in (CANCELLED, REFUNDED) or share > 0.05 else "medium"
            findings.append(Finding(
                kind="commission_overcharge",
                order_id=line.order_id,
                amount=diff,
                severity=severity,
                params={
                    "charged": round(line.commission, 2),
                    "expected": round(expected, 2),
                    "gross": round(line.gross, 2),
                    "status": line.status,
                },
                row=line.row,
            ))
        elif -diff > tol:
            findings.append(Finding(
                kind="commission_undercharge",
                order_id=line.order_id,
                amount=-diff,
                severity="low",
                params={
                    "charged": round(line.commission, 2),
                    "expected": round(expected, 2),
                    "gross": round(line.gross, 2),
                },
                row=line.row,
            ))

        psp_expected = expected_psp(line, contract)
        psp_diff = line.psp_fee - psp_expected
        if psp_diff > tol:
            findings.append(Finding(
                kind="psp_overcharge",
                order_id=line.order_id,
                amount=psp_diff,
                severity="medium",
                params={"charged": round(line.psp_fee, 2), "expected": round(psp_expected, 2)},
                row=line.row,
            ))

        if line.net_stated is not None:
            short = implied_net(line, contract) - line.net_stated
            if short > tol:
                findings.append(Finding(
                    kind="unexplained_deduction",
                    order_id=line.order_id,
                    amount=short,
                    severity="high",
                    params={
                        "expected": round(implied_net(line, contract), 2),
                        "charged": round(line.net_stated, 2),
                    },
                    row=line.row,
                ))
            elif -short > tol:
                findings.append(Finding(
                    kind="unexplained_credit",
                    order_id=line.order_id,
                    amount=-short,
                    severity="low",
                    params={
                        "expected": round(implied_net(line, contract), 2),
                        "charged": round(line.net_stated, 2),
                    },
                    row=line.row,
                ))

        if line.refund > line.gross + tol:
            findings.append(Finding(
                kind="refund_over_total",
                order_id=line.order_id,
                amount=line.refund - line.gross,
                severity="high",
                params={"refund": round(line.refund, 2), "gross": round(line.gross, 2)},
                row=line.row,
            ))

        if order is None:
            findings.append(Finding(
                kind="unknown_order",
                order_id=line.order_id,
                amount=max(line.net, 0.0),
                severity="medium",
                params={"gross": round(line.gross, 2), "net": round(line.net, 2)},
                row=line.row,
            ))
        elif (line.status in (DELIVERED, UNKNOWN_STATUS)
              and order.status in (CANCELLED, REFUNDED)):
            # The statement paid for an order the restaurant says it cancelled.
            findings.append(Finding(
                kind="status_mismatch",
                order_id=line.order_id,
                amount=-max(line.net, 0.0),
                severity="low",
                params={"statement": line.status, "log": order.status},
                row=line.row,
            ))
        elif (line.status in (CANCELLED, REFUNDED, PARTIAL_REFUND)
              and order.status in (DELIVERED, UNKNOWN_STATUS)):
            findings.append(Finding(
                kind="status_mismatch",
                order_id=line.order_id,
                amount=max(line.net, 0.0),
                severity="medium",
                params={"statement": line.status, "log": order.status},
                row=line.row,
            ))

        if line.net < -tol:
            # A negative net is money the app will take from a later payout, not
            # money to chase, so its amount stays negative and is not counted in
            # what is at stake.
            findings.append(Finding(
                kind="negative_net",
                order_id=line.order_id,
                amount=line.net,
                severity="medium",
                params={"net": round(line.net, 2)},
                row=line.row,
            ))

    for order_id, order in orders.items():
        if order_id in statement_ids:
            continue
        if order.status in (CANCELLED, REFUNDED):
            continue
        gross = order.total
        base = gross if contract.commission_base == "total_incl_vat" else gross / (1 + contract.vat_pct / 100.0)
        commission = base * contract.commission_pct / 100.0
        psp = gross * contract.psp_fee_pct / 100.0
        findings.append(Finding(
            kind="missing_order",
            order_id=order_id,
            amount=gross - commission - psp,
            severity="high",
            params={"gross": round(gross, 2), "commission": round(commission, 2)},
            row=order.row,
        ))

    totals["difference"] = totals["net_expected"] - totals["net_stated"]

    # The bank is better evidence than a number typed into a meta file, so when
    # credits were supplied the remittance is checked against them instead.
    if meta.remitted_total is not None and not credits:
        short = totals["net_stated"] - meta.remitted_total
        if short > tol:
            findings.append(Finding(
                kind="payout_short",
                order_id="",
                amount=short,
                severity="high",
                params={
                    "charged": round(meta.remitted_total, 2),
                    "expected": round(totals["net_stated"], 2),
                },
            ))
        elif -short > tol:
            findings.append(Finding(
                kind="payout_short",
                order_id="",
                amount=short,
                severity="low",
                params={
                    "charged": round(meta.remitted_total, 2),
                    "expected": round(totals["net_stated"], 2),
                },
            ))

    deadline = None
    payment_due = None
    days_left = None
    if meta.statement_date is not None:
        deadline = add_business_days(meta.statement_date, contract.review_business_days,
                                     contract.holidays)
        payment_due = add_business_days(month_after(meta.statement_date, contract.payment_anchor_day),
                                        contract.payment_business_days, contract.holidays)
        days_left = business_days_between(today, deadline, contract.holidays)
        if days_left < 0:
            findings.append(Finding(
                kind="review_deadline_passed",
                order_id="",
                amount=0.0,
                severity="high",
                params={"deadline": deadline.isoformat(), "days": -days_left},
            ))
        if meta.remitted_on is not None and meta.remitted_on > payment_due:
            findings.append(Finding(
                kind="payout_late",
                order_id="",
                amount=0.0,
                severity="medium",
                params={
                    "remitted_on": meta.remitted_on.isoformat(),
                    "due": payment_due.isoformat(),
                    "days": business_days_between(payment_due, meta.remitted_on, contract.holidays),
                },
            ))

    payout: Optional[PayoutMatch] = None
    allocation: Optional[Allocation] = None
    if credits:
        window = default_window(meta.statement_date, credit_window_days)
        payout = match_payout(totals["net_stated"], credits,
                              earliest=window[0], latest=window[1], tolerance=tol)
        if payout.method == "none":
            findings.append(Finding(
                kind="payout_missing",
                order_id="",
                amount=max(totals["net_stated"], 0.0),
                severity="high",
                params={
                    "expected": round(totals["net_stated"], 2),
                    "start": window[0].isoformat() if window[0] else "-",
                    "end": window[1].isoformat() if window[1] else "-",
                },
            ))
        elif payout.difference < -tol:
            short = -payout.difference
            findings.append(Finding(
                kind="payout_partial",
                order_id="",
                amount=short,
                severity="high",
                params={
                    "charged": round(payout.total, 2),
                    "expected": round(totals["net_stated"], 2),
                },
            ))
            allocation = allocate_gap(statement, short, tolerance=tol)
            if allocation.method == "subset":
                findings.append(Finding(
                    kind="gap_subset",
                    order_id="",
                    amount=0.0,
                    severity="high",
                    params={
                        "orders": ", ".join(allocation.orders),
                        "count": len(allocation.orders),
                        "gap": round(short, 2),
                        "residual": round(allocation.residual, 2),
                    },
                ))
            elif allocation.method == "pro_rata":
                findings.append(Finding(
                    kind="gap_pro_rata",
                    order_id="",
                    amount=0.0,
                    severity="medium",
                    params={
                        "orders": ", ".join(o for o, _, _ in allocation.top(3)),
                        "count": len(allocation.shares),
                        "gap": round(short, 2),
                    },
                ))
        elif payout.difference > tol:
            findings.append(Finding(
                kind="payout_overpaid",
                order_id="",
                amount=payout.difference,
                severity="low",
                params={
                    "charged": round(payout.total, 2),
                    "expected": round(totals["net_stated"], 2),
                },
            ))
        for credit in payout.unused:
            findings.append(Finding(
                kind="credit_unmatched",
                order_id="",
                amount=credit.amount,
                severity="low",
                params={
                    "amount": round(credit.amount, 2),
                    "date": credit.date.isoformat() if credit.date else "-",
                },
                row=credit.row,
            ))
        if (payment_due is not None and payout.last_date is not None
                and payout.last_date > payment_due
                and meta.remitted_on is None):
            findings.append(Finding(
                kind="payout_late",
                order_id="",
                amount=0.0,
                severity="medium",
                params={
                    "remitted_on": payout.last_date.isoformat(),
                    "due": payment_due.isoformat(),
                    "days": business_days_between(payment_due, payout.last_date, contract.holidays),
                },
            ))

    notes: List[str] = []
    if not any(line.net_stated is not None for line in statement):
        notes.append("The statement has no net column, so the payout was rebuilt from its own "
                     "line items and cannot be checked against what the app says it paid.")
    if not any(line.status != UNKNOWN_STATUS for line in statement):
        notes.append("The statement has no order status, so cancelled and refunded orders could "
                     "not be separated from delivered ones.")
    if not any(line.date is not None for line in statement):
        notes.append("The statement has no order dates.")

    return AuditResult(
        contract=contract,
        findings=findings,
        totals=totals,
        statement_lines=len(statement),
        orders_in_log=len(orders),
        matched=matched,
        deadline=deadline,
        payment_due=payment_due,
        days_left=days_left,
        meta=meta,
        notes=notes,
        payout=payout,
        allocation=allocation,
    )
