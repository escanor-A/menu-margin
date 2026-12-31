"""Command line entry point: python -m menu_margin <command>."""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime
from typing import Dict, List, Optional, Sequence

from .audit import Contract, audit
from .bank import load_credits
from .audit_demo import write_demo_files as write_audit_demo
from .audit_report import console_summary as audit_summary
from .audit_report import write_audit_report, write_findings_csv
from .batch import run_batch, scan_folder
from .dispute import write_letter
from .phonescript import write_call_script
from .summary import write_summary_sheet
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
from .statement import StatementMeta, load_mapping, load_orders, load_statement
from .trend import (build_trend, console_trend, load_manifest, write_demo_trend,
                    write_trend_csv, write_trend_report)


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


def cmd_audit(args: argparse.Namespace) -> int:
    out_dir = args.out or "out/audit"
    extra_notes: List[str] = []
    if args.demo:
        demo_period = ("نوفمبر 2026 (بيانات تجريبية)" if args.lang == "ar"
                       else "November 2026 (synthetic)")
        paths = write_audit_demo(out_dir, period=demo_period)
        statement_path = paths["statement"]
        orders_path = paths["orders"]
        contract = Contract.from_json(paths["contract"])
        meta = StatementMeta.from_json(paths["meta"])
        extra_notes.append(
            "Synthetic demo data was written to %s - every order, bill and deduction is invented."
            % os.path.abspath(out_dir)
        )
    else:
        missing = [name for name in ("statement", "orders", "contract")
                   if not getattr(args, name)]
        if missing:
            print("--%s is required unless you pass --demo" % ", --".join(missing), file=sys.stderr)
            return 2
        statement_path = args.statement
        orders_path = args.orders
        contract = Contract.from_json(args.contract)
        meta = StatementMeta.from_json(args.meta) if args.meta else StatementMeta()

    statement_map = load_mapping(args.map) if args.map else None
    orders_map = load_mapping(args.orders_map) if args.orders_map else None
    statement = load_statement(statement_path, statement_map)
    orders = load_orders(orders_path, orders_map, item_level=(args.orders_level == "items"))
    credits = load_credits(args.bank, load_mapping(args.bank_map) if args.bank_map else None) if args.bank else ()
    today = None
    if args.today:
        try:
            today = datetime.strptime(args.today, "%Y-%m-%d").date()
        except ValueError:
            print("--today must be YYYY-MM-DD", file=sys.stderr)
            return 2

    result = audit(statement, orders, contract, meta=meta, today=today,
                   credits=credits, credit_window_days=args.credit_window)
    result.notes.extend(extra_notes)
    period = args.period or meta.period or "period in the statement"
    restaurant = args.restaurant or "Restaurant"
    generated_at = datetime.now().strftime("%Y-%m-%d %H:%M")
    html_path = write_audit_report(out_dir, result, restaurant, period, args.lang, generated_at)
    if args.print_ready:
        write_audit_report(out_dir, result, restaurant, period, args.lang, generated_at,
                           print_ready=True)
    if args.summary:
        write_summary_sheet(out_dir, result, restaurant, period, args.lang, generated_at)
    if args.call_script:
        write_call_script(out_dir, result, restaurant, period, args.lang)
    if args.letter:
        letter = write_letter(out_dir, result, restaurant, period, args.lang,
                              contract.label, args.app_address)
        print("")
        print(letter["subject"])
        print("letter:  %s" % os.path.abspath(letter["text"]))
    csv_path = write_findings_csv(out_dir, result, args.lang)
    print(audit_summary(result, args.lang, restaurant, period))
    print("")
    print("report:   %s" % os.path.abspath(html_path))
    print("findings: %s" % os.path.abspath(csv_path))
    if args.json:
        print(json.dumps(result.as_dict(), indent=2, ensure_ascii=False))
    return 0


def cmd_trend(args: argparse.Namespace) -> int:
    out_dir = args.out or "out/trend"
    if args.demo:
        manifest_path = write_demo_trend(out_dir, args.lang)
        months = load_manifest(manifest_path)
        contract = Contract.from_json(os.path.join(out_dir, "month-1", "contract.json"))
    else:
        if not args.manifest or not args.contract:
            print("--manifest and --contract are required unless you pass --demo", file=sys.stderr)
            return 2
        months = load_manifest(args.manifest)
        contract = Contract.from_json(args.contract)
    today = None
    if args.today:
        try:
            today = datetime.strptime(args.today, "%Y-%m-%d").date()
        except ValueError:
            print("--today must be YYYY-MM-DD", file=sys.stderr)
            return 2
    result = build_trend(months, contract, today)
    generated_at = datetime.now().strftime("%Y-%m-%d %H:%M")
    html_path = write_trend_report(out_dir, result, args.restaurant, args.lang, generated_at)
    csv_path = write_trend_csv(out_dir, result)
    print(console_trend(result, args.lang, args.restaurant))
    print("")
    print("report: %s" % os.path.abspath(html_path))
    print("csv:    %s" % os.path.abspath(csv_path))
    if args.json:
        print(json.dumps(result.as_dict(), indent=2, ensure_ascii=False))
    return 0


def cmd_batch(args: argparse.Namespace) -> int:
    out_dir = args.out or "out/batch"
    contract = Contract.from_json(args.contract)
    today = None
    if args.today:
        try:
            today = datetime.strptime(args.today, "%Y-%m-%d").date()
        except ValueError:
            print("--today must be YYYY-MM-DD", file=sys.stderr)
            return 2
    found = scan_folder(args.dir)
    if not found.months:
        print("no month in %s has both a %s and a %s file" % (args.dir, "*.statement.csv",
                                                              "*.orders.csv"), file=sys.stderr)
        for label in found.unpaired:
            print("  unpaired: %s" % label, file=sys.stderr)
        return 2
    generated_at = datetime.now().strftime("%Y-%m-%d %H:%M")
    done = run_batch(found, contract, out_dir, args.lang, today, args.restaurant, generated_at)
    print("months audited: %d" % len(done.months))
    for month in done.months:
        print("  %s" % month.label)
    for label in done.unpaired:
        print("  unpaired, not checked: %s" % label)
    print("")
    print("files: %d written under %s" % (len(done.written), os.path.abspath(out_dir)))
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

    aud = sub.add_parser(
        "audit",
        help="check the delivery app's monthly statement against your contract and your own log",
    )
    aud.add_argument("--statement", help="the app's statement export (CSV)")
    aud.add_argument("--orders", help="your own order log (CSV)")
    aud.add_argument("--contract", help="contract.json with your commission rate and terms")
    aud.add_argument("--meta", help="statement-meta.json: statement date, remitted total, remitted on")
    aud.add_argument("--map", help="JSON mapping of statement columns when the names are unusual")
    aud.add_argument("--orders-map", help="JSON mapping of order log columns")
    aud.add_argument("--orders-level", choices=("orders", "items"), default="orders",
                     help="'orders' if the log has one row per order, 'items' to add item rows up")
    aud.add_argument("--bank", help="bank export with the credits that should contain the payout")
    aud.add_argument("--bank-map", help="JSON mapping of bank columns")
    aud.add_argument("--credit-window", type=int, default=60,
                     help="days after the statement date to look for the bank credit (default 60)")
    aud.add_argument("--call-script", action="store_true",
                     help="also write the phone script: total, three items, what to ask, the deadline")
    aud.add_argument("--letter", action="store_true",
                     help="also write the dispute letter (text and HTML) with the order ids filled in")
    aud.add_argument("--app-address", default="",
                     help="the support address from the partner portal, for the letter's first line")
    aud.add_argument("--summary", action="store_true",
                     help="also write a one-page A4 summary for the owner or the accountant")
    aud.add_argument("--print-ready", action="store_true",
                     help="also write an A4 layout for printing to PDF")
    aud.add_argument("--demo", action="store_true",
                     help="write synthetic statement, log and contract, then audit those")
    aud.add_argument("--out", help="output directory (default out/audit)")
    aud.add_argument("--restaurant", default="", help="name shown on the report")
    aud.add_argument("--period", default="", help="period label, e.g. November 2026")
    aud.add_argument("--today", help="YYYY-MM-DD; the day the deadline is measured from")
    aud.add_argument("--lang", choices=("en", "ar"), default="en", help="report language")
    aud.add_argument("--json", action="store_true", help="also print the findings as JSON")
    aud.set_defaults(func=cmd_audit)

    tr = sub.add_parser("trend", help="audit several months with the same contract and compare them")
    tr.add_argument("--manifest", help="months.json listing each month's statement, orders and meta")
    tr.add_argument("--contract", help="contract.json shared by every month")
    tr.add_argument("--demo", action="store_true", help="write three synthetic months and compare those")
    tr.add_argument("--out", help="output directory (default out/trend)")
    tr.add_argument("--restaurant", default="", help="name shown on the report")
    tr.add_argument("--today", help="YYYY-MM-DD; the day deadlines are measured from")
    tr.add_argument("--lang", choices=("en", "ar"), default="en", help="report language")
    tr.add_argument("--json", action="store_true", help="also print the months as JSON")
    tr.set_defaults(func=cmd_trend)

    ba = sub.add_parser("batch", help="audit every month in a folder and write the overview")
    ba.add_argument("--dir", required=True,
                    help="folder with <label>.statement.csv / .orders.csv / .meta.json / .bank.csv")
    ba.add_argument("--contract", required=True, help="contract.json shared by every month")
    ba.add_argument("--out", help="output directory (default out/batch)")
    ba.add_argument("--restaurant", default="", help="name shown on the reports")
    ba.add_argument("--today", help="YYYY-MM-DD; the day deadlines are measured from")
    ba.add_argument("--lang", choices=("en", "ar"), default="en", help="report language")
    ba.set_defaults(func=cmd_batch)
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
