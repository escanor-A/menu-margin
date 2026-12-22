"""Where a short payout belongs.

The bank says the app sent 1,295 EGP less than the statement claims. That number
is the end of one question and the start of another: which orders is it about?
Without an answer nobody can dispute anything, because the app's portal asks for
an order id.

Two answers are possible and they are not equally strong:

- A few orders add up to the gap exactly. Those are the ones to ask about: the
  app's own arithmetic named them.
- No small set of orders adds up to it. Then the gap can only be spread over the
  month in proportion to each order's net. That is an allocation, not evidence,
  and this module says so in as many words.
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass, field
from datetime import date
from typing import Dict, List, Sequence, Tuple

from .statement import StatementLine

MAX_ORDERS = 3
MAX_CANDIDATES = 60


@dataclass
class Allocation:
    """What the gap between the statement and the bank looks like, order by order."""

    gap: float
    method: str = "none"          # "subset", "pro_rata" or "none"
    orders: List[str] = field(default_factory=list)
    shares: List[Tuple[str, float, float]] = field(default_factory=list)  # id, net, share
    residual: float = 0.0

    @property
    def evidence(self) -> bool:
        return self.method == "subset"

    def top(self, count: int = 5) -> List[Tuple[str, float, float]]:
        return sorted(self.shares, key=lambda row: -row[2])[:count]

    def as_dict(self) -> Dict[str, object]:
        return {
            "gap": round(self.gap, 2),
            "method": self.method,
            "orders": list(self.orders),
            "residual": round(self.residual, 2),
            "shares": [
                {"order_id": order_id, "net": round(net, 2), "share": round(share, 2)}
                for order_id, net, share in self.shares
            ],
        }


def allocate_gap(lines: Sequence[StatementLine], gap: float, tolerance: float = 1.0,
                 max_orders: int = MAX_ORDERS) -> Allocation:
    """Attribute `gap` to orders.

    Exact subsets win over spreading, because an exact subset is something the
    app's own numbers support. When no subset up to `max_orders` fits, every
    order gets its proportional share and `method` says `pro_rata`.
    """
    if gap <= 0:
        raise ValueError("gap must be positive")
    payable = [line for line in lines if line.net > 0]
    if not payable:
        return Allocation(gap=gap, method="none")

    candidates = sorted(payable, key=lambda line: -line.net)[:MAX_CANDIDATES]
    for parts in range(1, max_orders + 1):
        best: Tuple[float, Tuple[StatementLine, ...]] | None = None
        for combo in itertools.combinations(candidates, parts):
            total = sum(line.net for line in combo)
            closeness = abs(total - gap)
            if closeness <= tolerance and (best is None or closeness < best[0]):
                best = (closeness, combo)
        if best is not None:
            chosen = list(best[1])
            chosen.sort(key=lambda line: (line.date is None, line.date or date.min))
            return Allocation(
                gap=gap,
                method="subset",
                orders=[line.order_id for line in chosen],
                shares=[(line.order_id, line.net, line.net) for line in chosen],
                residual=best[0],
            )

    total_payable = sum(line.net for line in payable)
    shares = [(line.order_id, line.net, gap * line.net / total_payable) for line in payable]
    return Allocation(gap=gap, method="pro_rata", shares=shares, residual=0.0)
