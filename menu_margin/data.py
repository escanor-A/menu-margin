"""Reading the three input files a restaurant actually has.

recipes.csv - what goes into each dish and what the ingredients cost
menu.csv    - the price shown to the customer in each channel
sales.csv   - how many of each dish sold, per channel, over a period
"""

from __future__ import annotations

import csv
from typing import Dict, List, Mapping, Sequence

from .costing import CostingError, RecipeBook
from .menu import MenuItem

MENU_FIELDS = ["item", "recipe"]
SALES_FIELDS = ["date", "item", "channel", "units"]


def load_menu(path: str, book: RecipeBook, channel_keys: Sequence[str]) -> List[MenuItem]:
    items: List[MenuItem] = []
    with open(path, newline="", encoding="utf-8-sig") as fh:
        reader = csv.DictReader(fh)
        fields = reader.fieldnames or []
        missing = [f for f in MENU_FIELDS if f not in fields]
        if missing:
            raise CostingError("menu file %s is missing columns: %s" % (path, ", ".join(missing)))
        for row in reader:
            name = (row.get("item") or "").strip()
            if not name:
                continue
            prices: Dict[str, float] = {}
            for key in channel_keys:
                raw = (row.get(key) or "").strip()
                if raw:
                    prices[key] = float(raw)
            if not prices:
                raise CostingError("dish %r has no price in any channel" % name)
            items.append(MenuItem(name=name, recipe=book.get((row.get("recipe") or "").strip()), prices=prices))
    if not items:
        raise CostingError("no dishes found in %s" % path)
    return items


def load_sales(path: str) -> Dict[str, Dict[str, float]]:
    """units[item][channel] = units sold."""
    units: Dict[str, Dict[str, float]] = {}
    with open(path, newline="", encoding="utf-8-sig") as fh:
        reader = csv.DictReader(fh)
        fields = reader.fieldnames or []
        missing = [f for f in SALES_FIELDS if f not in fields]
        if missing:
            raise CostingError("sales file %s is missing columns: %s" % (path, ", ".join(missing)))
        for row in reader:
            item = (row.get("item") or "").strip()
            channel = (row.get("channel") or "").strip()
            if not item or not channel:
                continue
            n = float(row.get("units") or 0)
            if n <= 0:
                continue
            units.setdefault(item, {})
            units[item][channel] = units[item].get(channel, 0.0) + n
    if not units:
        raise CostingError("no sales rows found in %s" % path)
    return units
