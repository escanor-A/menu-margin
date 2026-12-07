"""Command line entry point: python -m menu_margin <command>."""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime
from typing import Dict, List, Optional, Sequence

from .channels import Channel, load_channels
from .costing import load_recipes
from .data import load_menu, load_sales
from .demo import DEMO_CHANNELS, demo_book, demo_menu, write_demo_files
from .menu import (
    THIN_MARGIN_PCT,
    analyse_menu,
    break_even_price,
    menu_engineering,
    monthly_pnl,
)
from .report import ReportContext, console_summary, money, pct, write_csv, write_report


def default_channels() -> List[Channel]:
    return list(DEMO_CHANNELS)


def build_context(
    restaurant: str,
    period_label: str,
    channels: Sequence[Channel],
    items,
    units: Dict[str, Dict[str, float]],
    thin_margin_pct: float,
    target_margin_pct: float,
    notes: Sequence[str],
    lang: str = "en",
) -> ReportContext:
    results = analyse_menu(items, channels, thin_margin_pct)
    pnl = monthly_pnl(units, results, channels)
    engineering = menu_engineering(units, results)
    missing = sorted(set(units) - set(results))
    if missing:
        notes = list(notes) + ["Sales rows for unknown dishes were ignored: " + ", ".join(missing)]
    return ReportContext(
        restaurant=restaurant,
        period_label=period_label,
        channels=list(channels),
        results=results,
        pnl=pnl,
        engineering=engineering,
        thin_margin_pct=thin_margin_pct,
        target_margin_pct=target_margin_pct,
        generated_at=datetime.now().strftime("%Y-%m-%d %H:%M"),
        notes=list(notes),
        lang=lang,
    )


def base_notes() -> List[str]:
    return [
        "VAT is assumed at 14% and included in the price on the menu (Egyptian VAT law 67 of 2016).",
        "Commission is charged on the food value before VAT by default. If your contract charges it on the full bill including VAT, set commission_base to total_incl_vat for that channel.",
        "Delivery-app commission is not published in Egypt; each restaurant's rate is in its own contract. The demo uses 20%, inside the 15-25% range reported by restaurant software vendors.",
        "Food cost comes from your purchase prices and the yield % you enter for trim and cooking loss. It excludes labour, rent, utilities and gas.",
    ]


def cmd_demo(args: argparse.Namespace) -> int:
    out_dir = args.out or "out/demo"
    paths = write_demo_files(out_dir, days=args.days)
    book = demo_book()
    items = demo_menu(book)
    units = load_sales(paths["sales"])
    notes = base_notes() + [
        "This run used synthetic demo data written to %s - every ingredient price, menu price and sales number is invented for demonstration." % os.path.abspath(out_dir),
    ]
    period = ("%d يوم مبيعات تجريبية" % args.days) if args.lang == "ar" else ("%d days of synthetic sales" % args.days)
    ctx = build_context(args.restaurant, period, DEMO_CHANNELS,
                        items, units, args.thin_margin, args.target_margin, notes, args.lang)
    html_path = write_report(out_dir, ctx)
    csv_path = write_csv(out_dir, ctx)
    print(console_summary(ctx))
    print("")
    print("report: %s" % os.path.abspath(html_path))
    print("csv:    %s" % os.path.abspath(csv_path))
    return 0


def cmd_report(args: argparse.Namespace) -> int:
    book = load_recipes(args.recipes)
    channels = load_channels(args.channels) if args.channels else default_channels()
    items = load_menu(args.menu, book, [c.key for c in channels])
    units = load_sales(args.sales)
    notes = base_notes()
    if not args.channels:
        notes.append("No channels file given, so the built-in defaults were used: dine-in 0% commission + 2.5% card fee, takeaway 0% + 6 EGP packaging, delivery 20% commission + 9 EGP packaging.")
    ctx = build_context(args.restaurant, args.period, channels, items, units,
                        args.thin_margin, args.target_margin, notes, args.lang)
    out_dir = args.out or "out"
    html_path = write_report(out_dir, ctx)
    csv_path = write_csv(out_dir, ctx)
    print(console_summary(ctx))
    print("")
    print("report: %s" % os.path.abspath(html_path))
    print("csv:    %s" % os.path.abspath(csv_path))
    if args.json:
        payload = {
            "restaurant": ctx.restaurant,
            "period": ctx.period_label,
            "channels": [p.as_dict() for p in ctx.pnl],
            "dishes": [r.as_dict() for item in sorted(ctx.results) for r in ctx.results[item]],
            "engineering": [e.as_dict() for e in ctx.engineering],
        }
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    return 0


def cmd_cost(args: argparse.Namespace) -> int:
    book = load_recipes(args.recipes)
    channels = load_channels(args.channels) if args.channels else default_channels()
    recipe = book.get(args.item)
    print("%s - food cost %.2f EGP per portion (batch %.2f for %.0f portions)" % (
        recipe.name, recipe.cost_per_portion(), recipe.batch_cost(), recipe.portions))
    print("")
    print("%-28s %10s %8s" % ("ingredient", "cost", "share"))
    total = recipe.cost_per_portion() or 1.0
    for name, cost in recipe.ingredient_costs().items():
        print("%-28s %10s %8s" % (name, money(cost), pct(100.0 * cost / total)))
    print("")
    print("%-12s %10s %12s" % ("channel", "price", "break-even"))
    for channel in channels:
        price = args.price if args.price else None
        target = break_even_price(recipe.cost_per_portion(), channel, args.target_margin)
        print("%-12s %10s %12s" % (channel.key[:12], money(price) if price else "-", money(target)))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="menu_margin", description="True profit per dish for Egyptian restaurants.")
    sub = parser.add_subparsers(dest="command", required=True)

    demo = sub.add_parser("demo", help="run on synthetic data and write a sample report")
    demo.add_argument("--out", help="output directory (default out/demo)")
    demo.add_argument("--restaurant", default="Demo Restaurant", help="name shown on the report")
    demo.add_argument("--days", type=int, default=30, help="days of synthetic sales")
    demo.add_argument("--thin-margin", type=float, default=THIN_MARGIN_PCT)
    demo.add_argument("--target-margin", type=float, default=15.0)
    demo.add_argument("--lang", choices=("en", "ar"), default="en", help="report language")
    demo.set_defaults(func=cmd_demo)

    report = sub.add_parser("report", help="analyse your own recipes, menu and sales files")
    report.add_argument("--recipes", required=True)
    report.add_argument("--menu", required=True)
    report.add_argument("--sales", required=True)
    report.add_argument("--channels", help="channels.json (optional)")
    report.add_argument("--out", help="output directory (default out)")
    report.add_argument("--restaurant", default="Restaurant")
    report.add_argument("--period", default="period in sales file")
    report.add_argument("--thin-margin", type=float, default=THIN_MARGIN_PCT)
    report.add_argument("--target-margin", type=float, default=15.0)
    report.add_argument("--lang", choices=("en", "ar"), default="en", help="report language")
    report.add_argument("--json", action="store_true", help="also print the results as JSON")
    report.set_defaults(func=cmd_report)

    cost = sub.add_parser("cost", help="cost one recipe and its break-even price per channel")
    cost.add_argument("--recipes", required=True)
    cost.add_argument("--item", required=True)
    cost.add_argument("--channels", help="channels.json (optional)")
    cost.add_argument("--price", type=float, help="show the margin at this menu price")
    cost.add_argument("--target-margin", type=float, default=15.0)
    cost.set_defaults(func=cmd_cost)
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
