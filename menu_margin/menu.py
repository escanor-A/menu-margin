"""Dish-level profitability, break-even pricing and menu engineering."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from .channels import Channel
from .costing import Recipe

THIN_MARGIN_PCT = 15.0
TARGET_FOOD_COST_PCT = 35.0


@dataclass
class MenuItem:
    name: str
    recipe: Recipe
    prices: Dict[str, float] = field(default_factory=dict)  # channel key -> menu price incl VAT

    def price_for(self, channel_key: str) -> Optional[float]:
        return self.prices.get(channel_key)


@dataclass
class ChannelResult:
    item: str
    channel: str
    price: float
    food_ex_vat: float
    vat: float
    commission: float
    payment_fee: float
    packaging: float
    net: float
    food_cost: float
    contribution: float
    margin_pct: float          # contribution / food revenue (ex VAT)
    food_cost_pct: float       # food cost / food revenue (ex VAT)
    take_rate_pct: float       # (commission + fees + packaging) / food revenue
    status: str                # "loss" | "thin" | "ok"

    def as_dict(self) -> Dict[str, object]:
        return self.__dict__.copy()


def analyse_item(
    item: MenuItem,
    channels: Sequence[Channel],
    thin_margin_pct: float = THIN_MARGIN_PCT,
) -> List[ChannelResult]:
    """Contribution margin for one dish in every channel it is sold in."""
    food_cost = item.recipe.cost_per_portion()
    results: List[ChannelResult] = []
    for channel in channels:
        price = item.prices.get(channel.key)
        if price is None:
            continue
        parts = channel.breakdown(price)
        contribution = parts["net"] - food_cost
        margin_pct = 100.0 * contribution / parts["food_ex_vat"]
        if contribution < 0:
            status = "loss"
        elif margin_pct < thin_margin_pct:
            status = "thin"
        else:
            status = "ok"
        results.append(
            ChannelResult(
                item=item.name,
                channel=channel.key,
                price=price,
                food_ex_vat=parts["food_ex_vat"],
                vat=parts["vat"],
                commission=parts["commission"],
                payment_fee=parts["payment_fee"],
                packaging=parts["packaging"],
                net=parts["net"],
                food_cost=food_cost,
                contribution=contribution,
                margin_pct=margin_pct,
                food_cost_pct=100.0 * food_cost / parts["food_ex_vat"],
                take_rate_pct=100.0
                * (parts["commission"] + parts["payment_fee"] + parts["packaging"])
                / parts["food_ex_vat"],
                status=status,
            )
        )
    return results


def analyse_menu(
    items: Sequence[MenuItem],
    channels: Sequence[Channel],
    thin_margin_pct: float = THIN_MARGIN_PCT,
) -> Dict[str, List[ChannelResult]]:
    return {item.name: analyse_item(item, channels, thin_margin_pct) for item in items}


def break_even_price(food_cost: float, channel: Channel, target_margin_pct: float = 0.0) -> float:
    """Menu price (incl VAT) that leaves `target_margin_pct` of food revenue.

    Solves for P in:  P/(1+v)*(1-c) - f*P - packaging - food_cost = t * P/(1+v)
    """
    vat_multiplier = 1 + channel.vat_pct / 100.0
    commission = channel.commission_pct / 100.0
    payment = channel.payment_fee_pct / 100.0
    target = target_margin_pct / 100.0
    slope = (1 - commission - target) / vat_multiplier - payment
    if slope <= 0:
        raise ValueError(
            "channel %r can never reach a %.1f%% margin: commission plus fees eat the price"
            % (channel.key, target_margin_pct)
        )
    return (channel.packaging_cost + food_cost) / slope


def price_for_target_margin(food_cost: float, channel: Channel, target_margin_pct: float) -> float:
    """Alias kept readable at call sites."""
    return break_even_price(food_cost, channel, target_margin_pct)


@dataclass
class EngineeringRow:
    item: str
    units: float
    contribution: float
    units_share_pct: float
    contribution_share_pct: float
    quadrant: str  # star | plowhorse | puzzle | dog

    def as_dict(self) -> Dict[str, object]:
        return self.__dict__.copy()


def menu_engineering(
    units_by_item_channel: Mapping[str, Mapping[str, float]],
    results: Mapping[str, Sequence[ChannelResult]],
    popularity_rule: float = 0.7,
) -> List[EngineeringRow]:
    """Classic 70%-rule menu engineering on money, not on gross sales.

    Popular = sold at least `popularity_rule` x the average units per dish.
    Profitable = contributes at least the average contribution per dish.
    """
    per_item: List[Tuple[str, float, float]] = []
    for item, by_channel in units_by_item_channel.items():
        units = float(sum(by_channel.values()))
        if units <= 0:
            continue
        contribution = 0.0
        for row in results.get(item, []):
            contribution += units_of(by_channel, row.channel) * row.contribution
        per_item.append((item, units, contribution))
    if not per_item:
        return []
    total_units = sum(u for _, u, _ in per_item)
    total_contribution = sum(c for _, _, c in per_item)
    avg_units = total_units / len(per_item)
    avg_contribution = total_contribution / len(per_item)
    rows: List[EngineeringRow] = []
    for item, units, contribution in per_item:
        popular = units >= popularity_rule * avg_units
        profitable = contribution >= avg_contribution
        if popular and profitable:
            quadrant = "star"
        elif popular and not profitable:
            quadrant = "plowhorse"
        elif not popular and profitable:
            quadrant = "puzzle"
        else:
            quadrant = "dog"
        rows.append(
            EngineeringRow(
                item=item,
                units=units,
                contribution=contribution,
                units_share_pct=100.0 * units / total_units,
                contribution_share_pct=100.0 * contribution / total_contribution if total_contribution else 0.0,
                quadrant=quadrant,
            )
        )
    return sorted(rows, key=lambda r: r.contribution, reverse=True)


def units_of(by_channel: Mapping[str, float], channel_key: str) -> float:
    return float(by_channel.get(channel_key, 0.0))


@dataclass
class ChannelPnl:
    channel: str
    units: float
    revenue: float          # customer-facing, incl VAT
    food_ex_vat: float
    commission: float
    payment_fee: float
    packaging: float
    food_cost: float
    contribution: float
    margin_pct: float
    take_rate_pct: float

    def as_dict(self) -> Dict[str, object]:
        return self.__dict__.copy()


def monthly_pnl(
    units_by_item_channel: Mapping[str, Mapping[str, float]],
    results: Mapping[str, Sequence[ChannelResult]],
    channels: Sequence[Channel],
) -> List[ChannelPnl]:
    """What each channel actually earned over the period in the sales file."""
    out: List[ChannelPnl] = []
    for channel in channels:
        units = revenue = food_ex = commission = payment = packaging = food_cost = contribution = 0.0
        for item, by_channel in units_by_item_channel.items():
            n = units_of(by_channel, channel.key)
            if n <= 0:
                continue
            row = next((r for r in results.get(item, []) if r.channel == channel.key), None)
            if row is None:
                continue
            units += n
            revenue += n * row.price
            food_ex += n * row.food_ex_vat
            commission += n * row.commission
            payment += n * row.payment_fee
            packaging += n * row.packaging
            food_cost += n * row.food_cost
            contribution += n * row.contribution
        if units <= 0:
            continue
        out.append(
            ChannelPnl(
                channel=channel.key,
                units=units,
                revenue=revenue,
                food_ex_vat=food_ex,
                commission=commission,
                payment_fee=payment,
                packaging=packaging,
                food_cost=food_cost,
                contribution=contribution,
                margin_pct=100.0 * contribution / food_ex if food_ex else 0.0,
                take_rate_pct=100.0 * (commission + payment + packaging) / food_ex if food_ex else 0.0,
            )
        )
    return out
