"""Ingredient and recipe costing.

Costs are computed per *usable* base unit, so trimming and cooking losses are
part of the dish cost instead of a surprise at the end of the month.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional


class CostingError(ValueError):
    """Raised when a recipe or ingredient row cannot be costed."""


# unit -> (dimension, factor to the dimension's base unit)
_UNITS = {
    "g": ("mass", 1.0),
    "gram": ("mass", 1.0),
    "kg": ("mass", 1000.0),
    "kilo": ("mass", 1000.0),
    "ml": ("volume", 1.0),
    "l": ("volume", 1000.0),
    "liter": ("volume", 1000.0),
    "litre": ("volume", 1000.0),
    "tsp": ("volume", 5.0),
    "tbsp": ("volume", 15.0),
    "piece": ("count", 1.0),
    "pcs": ("count", 1.0),
    "dozen": ("count", 12.0),
}


def to_base(qty: float, unit: str) -> tuple[str, float]:
    """Convert a quantity to its dimension's base unit (g, ml or piece)."""
    key = unit.strip().lower()
    if key not in _UNITS:
        raise CostingError("unknown unit %r - use one of: %s" % (unit, ", ".join(sorted(_UNITS))))
    dimension, factor = _UNITS[key]
    return dimension, float(qty) * factor


@dataclass(frozen=True)
class Ingredient:
    """A purchase line: what you pay, what you get, and how much survives prep."""

    name: str
    pack_price: float
    pack_qty: float
    pack_unit: str
    yield_pct: float = 100.0

    def __post_init__(self) -> None:
        if self.pack_price < 0:
            raise CostingError("negative pack price for %r" % self.name)
        if self.pack_qty <= 0:
            raise CostingError("pack quantity must be positive for %r" % self.name)
        if not 0 < self.yield_pct <= 100:
            raise CostingError("yield_pct must be in (0, 100] for %r" % self.name)

    @property
    def dimension(self) -> str:
        return to_base(1, self.pack_unit)[0]

    def cost_per_base_unit(self) -> float:
        """Cost of one usable gram / millilitre / piece after yield loss."""
        _, base_qty = to_base(self.pack_qty, self.pack_unit)
        usable = base_qty * (self.yield_pct / 100.0)
        if usable <= 0:
            raise CostingError("no usable quantity for %r" % self.name)
        return self.pack_price / usable

    def cost_of(self, qty: float, unit: str) -> float:
        dimension, base_qty = to_base(qty, unit)
        if dimension != self.dimension:
            raise CostingError(
                "%r is sold by %s but the recipe asks for %s"
                % (self.name, self.dimension, dimension)
            )
        return base_qty * self.cost_per_base_unit()


@dataclass(frozen=True)
class RecipeLine:
    ingredient: Ingredient
    qty: float
    unit: str

    def cost(self) -> float:
        return self.ingredient.cost_of(self.qty, self.unit)


@dataclass
class Recipe:
    """A dish as cooked, with the number of portions it yields."""

    name: str
    lines: List[RecipeLine] = field(default_factory=list)
    portions: float = 1.0

    def __post_init__(self) -> None:
        if self.portions <= 0:
            raise CostingError("portions must be positive for recipe %r" % self.name)

    def batch_cost(self) -> float:
        return sum(line.cost() for line in self.lines)

    def cost_per_portion(self) -> float:
        return self.batch_cost() / self.portions

    def ingredient_costs(self) -> Dict[str, float]:
        """Per-portion cost split by ingredient, highest first."""
        split: Dict[str, float] = {}
        for line in self.lines:
            split[line.ingredient.name] = split.get(line.ingredient.name, 0.0) + line.cost() / self.portions
        return dict(sorted(split.items(), key=lambda kv: kv[1], reverse=True))


@dataclass
class RecipeBook:
    recipes: Dict[str, Recipe] = field(default_factory=dict)

    def add(self, recipe: Recipe) -> None:
        if recipe.name in self.recipes:
            raise CostingError("duplicate recipe %r" % recipe.name)
        self.recipes[recipe.name] = recipe

    def get(self, name: str) -> Recipe:
        try:
            return self.recipes[name]
        except KeyError:
            raise CostingError(
                "recipe %r not found (have: %s)" % (name, ", ".join(sorted(self.recipes)) or "none")
            ) from None

    def __iter__(self):
        return iter(self.recipes.values())

    def __len__(self) -> int:
        return len(self.recipes)


RECIPE_FIELDS = [
    "recipe",
    "portions",
    "ingredient",
    "qty",
    "unit",
    "pack_price",
    "pack_qty",
    "pack_unit",
    "yield_pct",
]


def load_recipes(path: str) -> RecipeBook:
    """Read recipes.csv: one row per ingredient line, repeated recipe name."""
    book = RecipeBook()
    with open(path, newline="", encoding="utf-8-sig") as fh:
        reader = csv.DictReader(fh)
        missing = [f for f in RECIPE_FIELDS if f not in (reader.fieldnames or [])]
        if missing:
            raise CostingError("recipes file %s is missing columns: %s" % (path, ", ".join(missing)))
        for row in reader:
            name = (row["recipe"] or "").strip()
            if not name:
                continue
            if name not in book.recipes:
                portions = float(row["portions"] or 1)
                book.add(Recipe(name=name, portions=portions))
            ingredient = Ingredient(
                name=(row["ingredient"] or "").strip(),
                pack_price=float(row["pack_price"]),
                pack_qty=float(row["pack_qty"]),
                pack_unit=(row["pack_unit"] or "").strip(),
                yield_pct=float(row["yield_pct"] or 100),
            )
            book.recipes[name].lines.append(
                RecipeLine(ingredient=ingredient, qty=float(row["qty"]), unit=(row["unit"] or "").strip())
            )
    if not book.recipes:
        raise CostingError("no recipes found in %s" % path)
    return book
