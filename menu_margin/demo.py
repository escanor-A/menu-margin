"""Synthetic demo restaurant so the tool runs with no data at all.

Every number here is invented for demonstration. The ingredient prices are
plausible Egyptian wholesale prices in EGP as of late 2026, but they are not
quotations - replace them with your own supplier invoices.
"""

from __future__ import annotations

import csv
import os
from typing import Dict, List, Sequence

from .channels import Channel
from .costing import RECIPE_FIELDS, RecipeBook, load_recipes
from .menu import MenuItem

DEMO_CHANNELS: List[Channel] = [
    Channel(key="dine_in", label="Dine-in", commission_pct=0.0, packaging_cost=0.0, payment_fee_pct=2.5),
    Channel(key="takeaway", label="Takeaway", commission_pct=0.0, packaging_cost=6.0, payment_fee_pct=2.5),
    Channel(
        key="delivery",
        label="Delivery app",
        commission_pct=20.0,
        packaging_cost=9.0,
        payment_fee_pct=0.0,
        commission_base="food_ex_vat",
    ),
]

# recipe, portions, ingredient, qty, unit, pack_price, pack_qty, pack_unit, yield
DEMO_RECIPE_ROWS: List[List[object]] = [
    ["Chicken shawarma plate", 1, "Chicken breast", 180, "g", 210.0, 1, "kg", 85],
    ["Chicken shawarma plate", 1, "Baladi bread", 1, "piece", 45.0, 10, "piece", 100],
    ["Chicken shawarma plate", 1, "Rice", 90, "g", 42.0, 1, "kg", 100],
    ["Chicken shawarma plate", 1, "Garlic sauce", 40, "g", 68.0, 1, "kg", 100],
    ["Chicken shawarma plate", 1, "Packaging (plate)", 1, "piece", 9.0, 1, "piece", 100],
    ["Beef kofta plate", 1, "Minced beef", 200, "g", 420.0, 1, "kg", 95],
    ["Beef kofta plate", 1, "Rice", 90, "g", 42.0, 1, "kg", 100],
    ["Beef kofta plate", 1, "Tahini", 35, "g", 95.0, 1, "kg", 100],
    ["Beef kofta plate", 1, "Packaging (plate)", 1, "piece", 9.0, 1, "piece", 100],
    ["Grilled chicken half", 1, "Chicken (whole)", 700, "g", 145.0, 1, "kg", 72],
    ["Grilled chicken half", 1, "Marinade & spices", 20, "g", 120.0, 1, "kg", 100],
    ["Grilled chicken half", 1, "Packaging (box)", 1, "piece", 11.0, 1, "piece", 100],
    ["Hawawshi", 1, "Minced beef", 120, "g", 420.0, 1, "kg", 95],
    ["Hawawshi", 1, "Baladi bread", 1, "piece", 45.0, 10, "piece", 100],
    ["Hawawshi", 1, "Onion & pepper", 40, "g", 25.0, 1, "kg", 80],
    ["Hawawshi", 1, "Packaging (foil)", 1, "piece", 4.0, 1, "piece", 100],
    ["Koshari bowl", 1, "Rice", 70, "g", 42.0, 1, "kg", 100],
    ["Koshari bowl", 1, "Lentils", 50, "g", 58.0, 1, "kg", 100],
    ["Koshari bowl", 1, "Macaroni", 40, "g", 32.0, 1, "kg", 100],
    ["Koshari bowl", 1, "Tomato sauce", 90, "g", 28.0, 1, "kg", 100],
    ["Koshari bowl", 1, "Crispy onion", 15, "g", 160.0, 1, "kg", 100],
    ["Koshari bowl", 1, "Packaging (bowl)", 1, "piece", 7.0, 1, "piece", 100],
    ["Fattoush salad", 1, "Mixed vegetables", 220, "g", 38.0, 1, "kg", 78],
    ["Fattoush salad", 1, "Baladi bread", 0.5, "piece", 45.0, 10, "piece", 100],
    ["Fattoush salad", 1, "Dressing", 30, "g", 70.0, 1, "kg", 100],
    ["Fattoush salad", 1, "Packaging (bowl)", 1, "piece", 7.0, 1, "piece", 100],
    ["French fries", 1, "Frozen potatoes", 200, "g", 55.0, 1, "kg", 100],
    ["French fries", 1, "Oil", 25, "ml", 90.0, 1, "l", 100],
    ["French fries", 1, "Packaging (bag)", 1, "piece", 3.0, 1, "piece", 100],
    ["Om Ali", 1, "Milk", 150, "ml", 38.0, 1, "l", 100],
    ["Om Ali", 1, "Pastry & nuts", 70, "g", 180.0, 1, "kg", 100],
    ["Om Ali", 1, "Packaging (cup)", 1, "piece", 6.0, 1, "piece", 100],
    ["Soft drink", 1, "Can 330ml", 1, "piece", 12.0, 1, "piece", 100],
    ["Soft drink", 1, "Packaging (cup)", 0.0, "piece", 0.0, 1, "piece", 100],
]

# item, recipe, dine_in, takeaway, delivery
DEMO_MENU_ROWS: List[List[object]] = [
    ["Chicken shawarma plate", "Chicken shawarma plate", 145, 145, 135],
    ["Beef kofta plate", "Beef kofta plate", 195, 195, 185],
    ["Grilled chicken half", "Grilled chicken half", 210, 210, 205],
    ["Hawawshi", "Hawawshi", 95, 95, 90],
    ["Koshari bowl", "Koshari bowl", 75, 75, 70],
    ["Fattoush salad", "Fattoush salad", 70, 70, 65],
    ["French fries", "French fries", 35, 35, 35],
    ["Om Ali", "Om Ali", 60, 60, 55],
    ["Soft drink", "Soft drink", 20, 20, 20],
]

# item, dine_in units/day, takeaway units/day, delivery units/day
DEMO_DAILY_UNITS: List[List[object]] = [
    ["Chicken shawarma plate", 18, 6, 22],
    ["Beef kofta plate", 12, 4, 14],
    ["Grilled chicken half", 9, 3, 11],
    ["Hawawshi", 16, 5, 19],
    ["Koshari bowl", 22, 8, 26],
    ["Fattoush salad", 8, 3, 6],
    ["French fries", 25, 9, 21],
    ["Om Ali", 7, 4, 5],
    ["Soft drink", 30, 10, 24],
]

DEMO_DAYS = 30


def write_demo_files(out_dir: str, days: int = DEMO_DAYS) -> Dict[str, str]:
    """Write recipes.csv, menu.csv and sales.csv with synthetic data."""
    os.makedirs(out_dir, exist_ok=True)
    paths = {
        "recipes": os.path.join(out_dir, "recipes.csv"),
        "menu": os.path.join(out_dir, "menu.csv"),
        "sales": os.path.join(out_dir, "sales.csv"),
    }
    with open(paths["recipes"], "w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(RECIPE_FIELDS)
        writer.writerows(DEMO_RECIPE_ROWS)
    with open(paths["menu"], "w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(["item", "recipe"] + [c.key for c in DEMO_CHANNELS])
        writer.writerows(DEMO_MENU_ROWS)
    with open(paths["sales"], "w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(["date", "item", "channel", "units"])
        for day in range(1, days + 1):
            # a mild deterministic wave so the demo does not look like a flat average
            factor = 1.0 + 0.18 * ((day % 7) - 3) / 3.0
            for item, dine_in, takeaway, delivery in DEMO_DAILY_UNITS:
                for channel, base in zip(("dine_in", "takeaway", "delivery"), (dine_in, takeaway, delivery)):
                    writer.writerow(["2026-11-%02d" % day, item, channel, max(0, round(base * factor))])
    return paths


def demo_book() -> RecipeBook:
    """Recipe book built straight from the in-memory demo rows."""
    from .costing import Ingredient, Recipe, RecipeLine

    book = RecipeBook()
    for recipe, portions, ingredient, qty, unit, price, pack_qty, pack_unit, yield_pct in DEMO_RECIPE_ROWS:
        if recipe not in book.recipes:
            book.add(Recipe(name=str(recipe), portions=float(portions)))
        book.recipes[recipe].lines.append(
            RecipeLine(
                ingredient=Ingredient(
                    name=str(ingredient),
                    pack_price=float(price),
                    pack_qty=float(pack_qty),
                    pack_unit=str(pack_unit),
                    yield_pct=float(yield_pct),
                ),
                qty=float(qty),
                unit=str(unit),
            )
        )
    return book


def demo_menu(book: RecipeBook) -> List[MenuItem]:
    items = []
    for item, recipe, dine_in, takeaway, delivery in DEMO_MENU_ROWS:
        items.append(
            MenuItem(
                name=str(item),
                recipe=book.get(str(recipe)),
                prices={
                    "dine_in": float(dine_in),
                    "takeaway": float(takeaway),
                    "delivery": float(delivery),
                },
            )
        )
    return items
