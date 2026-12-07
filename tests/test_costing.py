import os
import tempfile
import unittest

from menu_margin.costing import (
    CostingError,
    Ingredient,
    Recipe,
    RecipeBook,
    RecipeLine,
    load_recipes,
    to_base,
)


class UnitConversionTests(unittest.TestCase):
    def test_kg_to_grams(self):
        self.assertEqual(to_base(1, "kg"), ("mass", 1000.0))

    def test_litres_to_ml(self):
        self.assertEqual(to_base(0.5, "L"), ("volume", 500.0))

    def test_unknown_unit(self):
        with self.assertRaises(CostingError):
            to_base(1, "cup")


class IngredientTests(unittest.TestCase):
    def test_cost_per_gram_without_loss(self):
        chicken = Ingredient("chicken", pack_price=180.0, pack_qty=1, pack_unit="kg")
        self.assertAlmostEqual(chicken.cost_per_base_unit(), 0.18)

    def test_yield_raises_cost(self):
        # 1 kg bought, 80% survives trimming -> 0.225 per usable gram
        chicken = Ingredient("chicken", pack_price=180.0, pack_qty=1, pack_unit="kg", yield_pct=80)
        self.assertAlmostEqual(chicken.cost_per_base_unit(), 0.225)

    def test_cost_of_line(self):
        rice = Ingredient("rice", pack_price=42.0, pack_qty=1, pack_unit="kg")
        self.assertAlmostEqual(rice.cost_of(90, "g"), 3.78)

    def test_dimension_mismatch(self):
        rice = Ingredient("rice", pack_price=42.0, pack_qty=1, pack_unit="kg")
        with self.assertRaises(CostingError):
            rice.cost_of(2, "piece")

    def test_invalid_yield(self):
        with self.assertRaises(CostingError):
            Ingredient("x", 10, 1, "kg", yield_pct=0)

    def test_negative_price(self):
        with self.assertRaises(CostingError):
            Ingredient("x", -1, 1, "kg")


class RecipeTests(unittest.TestCase):
    def build_recipe(self, portions=1):
        rice = Ingredient("rice", 42.0, 1, "kg")
        beef = Ingredient("beef", 420.0, 1, "kg", yield_pct=95)
        return Recipe(
            name="plate",
            lines=[RecipeLine(rice, 100, "g"), RecipeLine(beef, 200, "g")],
            portions=portions,
        )

    def test_cost_per_portion(self):
        recipe = self.build_recipe()
        expected = 0.042 * 100 + (0.42 / 0.95) * 200
        self.assertAlmostEqual(recipe.cost_per_portion(), expected)

    def test_portions_divide_batch(self):
        recipe = self.build_recipe(portions=4)
        self.assertAlmostEqual(recipe.cost_per_portion() * 4, recipe.batch_cost())

    def test_ingredient_split_sums_to_cost(self):
        recipe = self.build_recipe()
        self.assertAlmostEqual(sum(recipe.ingredient_costs().values()), recipe.cost_per_portion())

    def test_zero_portions_rejected(self):
        with self.assertRaises(CostingError):
            Recipe(name="bad", portions=0)


class LoadRecipesTests(unittest.TestCase):
    def test_roundtrip(self):
        csv_text = (
            "recipe,portions,ingredient,qty,unit,pack_price,pack_qty,pack_unit,yield_pct\n"
            "shawarma,1,chicken,180,g,210,1,kg,85\n"
            "shawarma,1,bread,1,piece,45,10,piece,100\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "recipes.csv")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(csv_text)
            book = load_recipes(path)
        self.assertEqual(len(book), 1)
        recipe = book.get("shawarma")
        self.assertEqual(len(recipe.lines), 2)
        expected = 0.21 / 0.85 * 180 + 4.5
        self.assertAlmostEqual(recipe.cost_per_portion(), expected)

    def test_missing_column(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "recipes.csv")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("recipe,portions,ingredient\nx,1,y\n")
            with self.assertRaises(CostingError):
                load_recipes(path)

    def test_duplicate_recipe_rejected(self):
        book = RecipeBook()
        book.add(Recipe(name="a"))
        with self.assertRaises(CostingError):
            book.add(Recipe(name="a"))

    def test_unknown_recipe_message(self):
        book = RecipeBook()
        book.add(Recipe(name="a"))
        with self.assertRaises(CostingError):
            book.get("b")


if __name__ == "__main__":
    unittest.main()
