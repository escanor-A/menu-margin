import unittest

from menu_margin.channels import Channel
from menu_margin.costing import Ingredient, Recipe, RecipeLine
from menu_margin.menu import (
    MenuItem,
    analyse_item,
    break_even_price,
    menu_engineering,
    monthly_pnl,
)


def simple_recipe(food_cost=20.0, name="dish"):
    """A recipe that costs exactly food_cost per portion."""
    ingredient = Ingredient("bulk", pack_price=food_cost * 10, pack_qty=1000, pack_unit="g")
    return Recipe(name=name, lines=[RecipeLine(ingredient, 100, "g")])


DINE_IN = Channel("dine_in", "Dine-in", commission_pct=0.0, packaging_cost=0.0, payment_fee_pct=0.0)
DELIVERY = Channel("delivery", "Delivery app", commission_pct=20.0, packaging_cost=9.0)


class AnalyseItemTests(unittest.TestCase):
    def test_margin_per_channel(self):
        item = MenuItem("dish", simple_recipe(20.0), {"dine_in": 114.0, "delivery": 114.0})
        rows = {r.channel: r for r in analyse_item(item, [DINE_IN, DELIVERY])}
        self.assertAlmostEqual(rows["dine_in"].contribution, 80.0)
        self.assertAlmostEqual(rows["dine_in"].margin_pct, 80.0)
        self.assertAlmostEqual(rows["delivery"].contribution, 100.0 - 20.0 - 9.0 - 20.0)
        self.assertEqual(rows["delivery"].status, "ok")

    def test_loss_is_flagged(self):
        item = MenuItem("dish", simple_recipe(90.0), {"delivery": 100.0})
        row = analyse_item(item, [DELIVERY])[0]
        self.assertLess(row.contribution, 0)
        self.assertEqual(row.status, "loss")

    def test_thin_margin_is_flagged(self):
        item = MenuItem("dish", simple_recipe(70.0), {"dine_in": 100.0})
        row = analyse_item(item, [DINE_IN], thin_margin_pct=15)[0]
        self.assertAlmostEqual(row.margin_pct, 20.2, places=1)  # 100/1.14 = 87.7 food revenue, 17.7 contribution
        self.assertEqual(row.status, "ok")
        row = analyse_item(item, [DINE_IN], thin_margin_pct=25)[0]
        self.assertEqual(row.status, "thin")

    def test_channel_without_price_is_skipped(self):
        item = MenuItem("dish", simple_recipe(20.0), {"dine_in": 100.0})
        self.assertEqual(len(analyse_item(item, [DINE_IN, DELIVERY])), 1)

    def test_take_rate_covers_commission_and_packaging(self):
        item = MenuItem("dish", simple_recipe(20.0), {"delivery": 114.0})
        row = analyse_item(item, [DELIVERY])[0]
        self.assertAlmostEqual(row.take_rate_pct, 29.0)  # (20 + 9) / 100


class BreakEvenTests(unittest.TestCase):
    def test_price_hits_target_margin(self):
        price = break_even_price(20.0, DELIVERY, 15.0)
        item = MenuItem("dish", simple_recipe(20.0), {"delivery": price})
        row = analyse_item(item, [DELIVERY])[0]
        self.assertAlmostEqual(row.margin_pct, 15.0, places=6)

    def test_zero_margin_is_break_even(self):
        price = break_even_price(20.0, DELIVERY, 0.0)
        item = MenuItem("dish", simple_recipe(20.0), {"delivery": price})
        self.assertAlmostEqual(analyse_item(item, [DELIVERY])[0].contribution, 0.0, places=6)

    def test_free_channel_break_even(self):
        price = break_even_price(50.0, DINE_IN, 0.0)
        self.assertAlmostEqual(price, 50.0 * 1.14)

    def test_impossible_channel(self):
        brutal = Channel("brutal", "Brutal", commission_pct=90.0, packaging_cost=5.0)
        with self.assertRaises(ValueError):
            break_even_price(20.0, brutal, 15.0)


class EngineeringTests(unittest.TestCase):
    def test_quadrants(self):
        cheap = MenuItem("cheap", simple_recipe(10.0), {"dine_in": 114.0})
        dear = MenuItem("dear", simple_recipe(80.0), {"dine_in": 114.0})
        items = [cheap, dear]
        results = {i.name: analyse_item(i, [DINE_IN]) for i in items}
        units = {"cheap": {"dine_in": 300}, "dear": {"dine_in": 20}}
        rows = {r.item: r for r in menu_engineering(units, results)}
        self.assertEqual(rows["cheap"].quadrant, "star")
        self.assertEqual(rows["dear"].quadrant, "dog")

    def test_plowhorse_and_puzzle(self):
        # "thin" sells 200 portions at 5 EGP each; "rich" sells 20 at 90 EGP each.
        thin = MenuItem("thin", simple_recipe(95.0), {"dine_in": 114.0})
        rich = MenuItem("rich", simple_recipe(10.0), {"dine_in": 114.0})
        items = [thin, rich]
        results = {i.name: analyse_item(i, [DINE_IN]) for i in items}
        units = {"thin": {"dine_in": 200}, "rich": {"dine_in": 20}}
        rows = {r.item: r for r in menu_engineering(units, results)}
        self.assertEqual(rows["thin"].quadrant, "plowhorse")
        self.assertEqual(rows["rich"].quadrant, "puzzle")
        self.assertAlmostEqual(rows["thin"].contribution, 1000.0)
        self.assertAlmostEqual(rows["rich"].contribution, 1800.0)

    def test_empty_sales(self):
        self.assertEqual(menu_engineering({}, {}), [])


class PnlTests(unittest.TestCase):
    def test_totals(self):
        item = MenuItem("dish", simple_recipe(20.0), {"dine_in": 114.0, "delivery": 114.0})
        results = {"dish": analyse_item(item, [DINE_IN, DELIVERY])}
        units = {"dish": {"dine_in": 10, "delivery": 5}}
        pnl = {row.channel: row for row in monthly_pnl(units, results, [DINE_IN, DELIVERY])}
        self.assertAlmostEqual(pnl["dine_in"].revenue, 1140.0)
        self.assertAlmostEqual(pnl["dine_in"].contribution, 800.0)
        self.assertAlmostEqual(pnl["delivery"].commission, 5 * 20.0)
        self.assertAlmostEqual(pnl["delivery"].packaging, 5 * 9.0)
        self.assertAlmostEqual(pnl["delivery"].contribution, 5 * (100.0 - 20.0 - 9.0 - 20.0))

    def test_channel_with_no_sales_is_omitted(self):
        item = MenuItem("dish", simple_recipe(20.0), {"dine_in": 114.0})
        results = {"dish": analyse_item(item, [DINE_IN, DELIVERY])}
        pnl = monthly_pnl({"dish": {"dine_in": 3}}, results, [DINE_IN, DELIVERY])
        self.assertEqual([row.channel for row in pnl], ["dine_in"])


if __name__ == "__main__":
    unittest.main()
