import csv
import os
import tempfile
import unittest

from menu_margin.channels import Channel
from menu_margin.cli import build_context
from menu_margin.costing import CostingError, RecipeBook
from menu_margin.data import load_menu, load_sales
from menu_margin.demo import DEMO_CHANNELS, demo_book, demo_menu, write_demo_files
from menu_margin.report import console_summary, render_html, write_csv, write_report


def context_for_demo(tmpdir):
    paths = write_demo_files(tmpdir, days=7)
    book = demo_book()
    items = demo_menu(book)
    units = load_sales(paths["sales"])
    return build_context("Demo Restaurant", "7 days", DEMO_CHANNELS, items, units, 15.0, 15.0, ["synthetic data"])


class ReportTests(unittest.TestCase):
    def test_html_contains_dishes_and_sections(self):
        with tempfile.TemporaryDirectory() as tmp:
            ctx = context_for_demo(tmp)
            page = render_html(ctx)
        self.assertIn("Chicken shawarma plate", page)
        self.assertIn("Where the money went", page)
        self.assertIn("Menu engineering", page)
        self.assertIn("<!doctype html>", page)

    def test_html_escapes_names(self):
        with tempfile.TemporaryDirectory() as tmp:
            ctx = context_for_demo(tmp)
            ctx.restaurant = "Ali & <Sons>"
            page = render_html(ctx)
        self.assertIn("Ali &amp; &lt;Sons&gt;", page)
        self.assertNotIn("<Sons>", page)

    def test_files_are_written(self):
        with tempfile.TemporaryDirectory() as tmp:
            ctx = context_for_demo(tmp)
            html_path = write_report(tmp, ctx)
            csv_path = write_csv(tmp, ctx)
            self.assertTrue(os.path.getsize(html_path) > 1000)
            with open(csv_path, newline="", encoding="utf-8") as fh:
                rows = list(csv.DictReader(fh))
        self.assertTrue(rows)
        self.assertEqual(rows[0]["item"], "Beef kofta plate")
        self.assertIn("contribution", rows[0])

    def test_console_summary_flags_losses(self):
        with tempfile.TemporaryDirectory() as tmp:
            ctx = context_for_demo(tmp)
            text = console_summary(ctx)
        self.assertIn("needs attention", text)
        self.assertIn("loss", text)


class DataTests(unittest.TestCase):
    def test_menu_and_sales_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = write_demo_files(tmp, days=3)
            book = demo_book()
            items = load_menu(paths["menu"], book, ["dine_in", "takeaway", "delivery"])
            units = load_sales(paths["sales"])
        self.assertEqual(len(items), 9)
        self.assertIn("delivery", items[0].prices)
        self.assertAlmostEqual(units["Soft drink"]["dine_in"], sum(
            max(0, round(30 * (1.0 + 0.18 * ((day % 7) - 3) / 3.0))) for day in range(1, 4)))

    def test_unknown_recipe_in_menu(self):
        with tempfile.TemporaryDirectory() as tmp:
            menu = os.path.join(tmp, "menu.csv")
            with open(menu, "w", encoding="utf-8") as fh:
                fh.write("item,recipe,dine_in\nghost,missing,100\n")
            with self.assertRaises(CostingError):
                load_menu(menu, RecipeBook(), ["dine_in"])

    def test_sales_missing_column(self):
        with tempfile.TemporaryDirectory() as tmp:
            sales = os.path.join(tmp, "sales.csv")
            with open(sales, "w", encoding="utf-8") as fh:
                fh.write("date,item,units\n2026-11-01,x,3\n")
            with self.assertRaises(CostingError):
                load_sales(sales)


if __name__ == "__main__":
    unittest.main()
