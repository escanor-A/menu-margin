"""Matching the money that actually arrived against the money the statement says.

A statement total is a claim. The bank is the other side of it. A restaurant
sees one or two credits a month on its bank account, sometimes split because the
app netted a negative order or a device charge, sometimes arriving days after the
date the terms set.

This module reads a bank export (the credit advice or the account statement) and
looks for the credit, or the small set of credits, that add up to the statement's
net. It does not assume the transfer carries the statement's reference: banks in
Egypt rarely pass it through.
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Dict, List, Mapping, Optional, Sequence, Tuple

from .statement import (
    StatementError,
    _reader,
    _resolve,
    parse_amount,
    parse_date,
)

BANK_ALIASES = {
    "date": ("date", "value date", "value_date", "transaction date", "posting date",
             "التاريخ", "تاريخ العملية", "تاريخ القيمة"),
    "amount": ("amount", "credit", "credit amount", "credit_amount", "deposit", "value",
               "paid in", "المبلغ", "دائن", "إيداع", "المبلغ الدائن"),
    "reference": ("reference", "ref", "description", "details", "narration", "particulars",
                  "البيان", "المرجع", "التفاصيل"),
}

# How many credits may be added together before the match stops being believable.
MAX_PARTS = 3
# Only this many candidate credits are combined, so the search stays instant.
MAX_CANDIDATES = 40


@dataclass(frozen=True)
class CreditLine:
    """One credit on the bank account."""

    date: Optional[date]
    amount: float
    reference: str = ""
    row: int = 0


@dataclass
class PayoutMatch:
    """What the bank credits say about one statement's net."""

    expected: float
    matched: List[CreditLine] = field(default_factory=list)
    unused: List[CreditLine] = field(default_factory=list)
    difference: float = 0.0
    method: str = "none"
    window: Tuple[Optional[date], Optional[date]] = (None, None)

    @property
    def total(self) -> float:
        return sum(c.amount for c in self.matched)

    @property
    def last_date(self) -> Optional[date]:
        dates = [c.date for c in self.matched if c.date is not None]
        return max(dates) if dates else None

    def as_dict(self) -> Dict[str, object]:
        return {
            "expected": round(self.expected, 2),
            "matched_total": round(self.total, 2),
            "difference": round(self.difference, 2),
            "method": self.method,
            "matched": [
                {"date": c.date.isoformat() if c.date else None, "amount": round(c.amount, 2),
                 "reference": c.reference}
                for c in self.matched
            ],
            "unused": [
                {"date": c.date.isoformat() if c.date else None, "amount": round(c.amount, 2),
                 "reference": c.reference}
                for c in self.unused
            ],
            "window": [d.isoformat() if d else None for d in self.window],
        }


def load_credits(path: str, mapping: Optional[Mapping[str, str]] = None) -> List[CreditLine]:
    """Read a bank export. Only credits are kept; debits are ignored."""
    mapping = mapping or {}
    credits: List[CreditLine] = []
    fh, reader = _reader(path)
    with fh:
        fields = list(reader.fieldnames or [])
        if not fields:
            raise StatementError("%s looks empty" % path)
        cols = {
            key: _resolve(fields, key, BANK_ALIASES, mapping,
                          required=key in ("date", "amount"), where=path)
            for key in BANK_ALIASES
        }
        for number, row in enumerate(reader, start=2):
            where = "%s row %d" % (path, number)
            amount = parse_amount(row.get(cols["amount"]) if cols["amount"] else None,
                                  "amount", where)
            if amount is None or amount <= 0:
                continue
            credits.append(
                CreditLine(
                    date=parse_date(row.get(cols["date"]) if cols["date"] else None, where),
                    amount=amount,
                    reference=str(row.get(cols["reference"]) or "").strip() if cols["reference"] else "",
                    row=number,
                )
            )
    if not credits:
        raise StatementError("%s has no credit lines to match" % path)
    return credits


def _within(credit: CreditLine, earliest: Optional[date], latest: Optional[date]) -> bool:
    if credit.date is None:
        return True
    if earliest is not None and credit.date < earliest:
        return False
    if latest is not None and credit.date > latest:
        return False
    return True


def match_payout(
    expected: float,
    credits: Sequence[CreditLine],
    earliest: Optional[date] = None,
    latest: Optional[date] = None,
    tolerance: float = 1.0,
    max_parts: int = MAX_PARTS,
) -> PayoutMatch:
    """Find the credit, or the few credits, that add up to `expected`.

    One credit is preferred over two, two over three: the smallest believable
    explanation wins. Credits outside the date window are left alone.
    """
    if expected <= 0:
        raise ValueError("expected amount must be positive")
    in_window = [c for c in credits if _within(c, earliest, latest)]
    match = PayoutMatch(expected=expected, unused=list(in_window), window=(earliest, latest))
    if not in_window:
        match.difference = -expected
        return match

    candidates = sorted(in_window, key=lambda c: (c.date or date.min))[:MAX_CANDIDATES]
    closest_below: Optional[Tuple[float, Tuple[CreditLine, ...]]] = None
    for parts in range(1, max_parts + 1):
        best: Optional[Tuple[float, Tuple[CreditLine, ...]]] = None
        for combo in itertools.combinations(candidates, parts):
            total = sum(c.amount for c in combo)
            gap = abs(total - expected)
            if gap <= tolerance and (best is None or gap < best[0]):
                best = (gap, combo)
            elif total < expected and (closest_below is None or total > closest_below[0]):
                closest_below = (total, combo)
        if best is not None:
            chosen = list(best[1])
            match.matched = chosen
            match.unused = [c for c in in_window if c not in chosen]
            match.difference = match.total - expected
            match.method = {1: "single", 2: "pair", 3: "triple"}.get(parts, "many")
            return match
    if closest_below is not None:
        chosen = list(closest_below[1])
        match.matched = chosen
        match.unused = [c for c in in_window if c not in chosen]
        match.difference = match.total - expected
        match.method = "partial"
        return match
    match.difference = -expected
    return match


def default_window(statement_date: Optional[date], days: int = 60) -> Tuple[Optional[date], Optional[date]]:
    """Nothing arrives before the statement, and the terms pay well inside two
    months of it, so that is the window a credit has to fall in."""
    if statement_date is None:
        return (None, None)
    return (statement_date, statement_date + timedelta(days=days))
