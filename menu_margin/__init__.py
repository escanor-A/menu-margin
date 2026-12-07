"""menu_margin - true profit per dish for Egyptian restaurants.

The package answers one question a restaurant owner cannot answer from the
delivery-app dashboard: after commission, packaging, card fees and 14% VAT,
what does each dish actually leave in the till - and which dishes lose money.

Pure standard library. Python 3.9+.
"""

from .costing import CostingError, Ingredient, Recipe, RecipeLine, RecipeBook, load_recipes
from .channels import Channel, load_channels
from .menu import (
    ChannelResult,
    MenuItem,
    analyse_item,
    analyse_menu,
    break_even_price,
    menu_engineering,
    monthly_pnl,
    price_for_target_margin,
)

__version__ = "0.1.0"

__all__ = [
    "CostingError",
    "Ingredient",
    "Recipe",
    "RecipeLine",
    "RecipeBook",
    "load_recipes",
    "Channel",
    "load_channels",
    "ChannelResult",
    "MenuItem",
    "analyse_item",
    "analyse_menu",
    "break_even_price",
    "menu_engineering",
    "monthly_pnl",
    "price_for_target_margin",
    "__version__",
]
