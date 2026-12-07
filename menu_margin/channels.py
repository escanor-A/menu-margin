"""Sales channels and the money each one takes before it reaches the till.

A channel is one way a dish is sold: dine-in, takeaway, or a delivery app.
Each has its own cut (commission), its own packaging, its own card fee, and the
same 14% VAT on restaurant services in Egypt.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Dict, Iterable, List

DEFAULT_VAT_PCT = 14.0


@dataclass(frozen=True)
class Channel:
    key: str
    label: str
    commission_pct: float = 0.0
    packaging_cost: float = 0.0
    payment_fee_pct: float = 0.0
    vat_pct: float = DEFAULT_VAT_PCT
    # "food_ex_vat" (commission on the food value before VAT) or
    # "total_incl_vat" (commission on the customer's full bill).
    commission_base: str = "food_ex_vat"

    def __post_init__(self) -> None:
        if self.commission_pct < 0 or self.commission_pct >= 100:
            raise ValueError("commission_pct for %r must be in [0, 100)" % self.key)
        if self.packaging_cost < 0:
            raise ValueError("packaging_cost for %r cannot be negative" % self.key)
        if self.payment_fee_pct < 0 or self.payment_fee_pct >= 100:
            raise ValueError("payment_fee_pct for %r must be in [0, 100)" % self.key)
        if self.vat_pct < 0:
            raise ValueError("vat_pct for %r cannot be negative" % self.key)
        if self.commission_base not in ("food_ex_vat", "total_incl_vat"):
            raise ValueError(
                "commission_base for %r must be 'food_ex_vat' or 'total_incl_vat'" % self.key
            )

    def breakdown(self, price_incl_vat: float) -> Dict[str, float]:
        """Split a menu price into what each party takes and what is left."""
        if price_incl_vat <= 0:
            raise ValueError("price must be positive (channel %r)" % self.key)
        vat_multiplier = 1 + self.vat_pct / 100.0
        food_ex_vat = price_incl_vat / vat_multiplier
        vat = price_incl_vat - food_ex_vat
        if self.commission_base == "total_incl_vat":
            commission = price_incl_vat * self.commission_pct / 100.0
        else:
            commission = food_ex_vat * self.commission_pct / 100.0
        payment_fee = price_incl_vat * self.payment_fee_pct / 100.0
        packaging = self.packaging_cost
        net = food_ex_vat - commission - payment_fee - packaging
        return {
            "price_incl_vat": price_incl_vat,
            "food_ex_vat": food_ex_vat,
            "vat": vat,
            "commission": commission,
            "payment_fee": payment_fee,
            "packaging": packaging,
            "net": net,
        }

    def net_revenue(self, price_incl_vat: float) -> float:
        return self.breakdown(price_incl_vat)["net"]

    def as_dict(self) -> Dict[str, object]:
        return {
            "key": self.key,
            "label": self.label,
            "commission_pct": self.commission_pct,
            "packaging_cost": self.packaging_cost,
            "payment_fee_pct": self.payment_fee_pct,
            "vat_pct": self.vat_pct,
            "commission_base": self.commission_base,
        }


def load_channels(path: str) -> List[Channel]:
    """Read channels.json: {key: {label, commission_pct, ...}, ...}."""
    with open(path, encoding="utf-8") as fh:
        raw = json.load(fh)
    if not isinstance(raw, dict) or not raw:
        raise ValueError("channels file %s must be a non-empty object" % path)
    channels: List[Channel] = []
    for key, cfg in raw.items():
        if not isinstance(cfg, dict):
            raise ValueError("channel %r must be an object" % key)
        channels.append(
            Channel(
                key=key,
                label=str(cfg.get("label", key)),
                commission_pct=float(cfg.get("commission_pct", 0.0)),
                packaging_cost=float(cfg.get("packaging_cost", 0.0)),
                payment_fee_pct=float(cfg.get("payment_fee_pct", 0.0)),
                vat_pct=float(cfg.get("vat_pct", DEFAULT_VAT_PCT)),
                commission_base=str(cfg.get("commission_base", "food_ex_vat")),
            )
        )
    return channels
