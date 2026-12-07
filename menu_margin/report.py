"""Report rendering: one HTML page a restaurant owner can read, plus CSV."""

from __future__ import annotations

import csv
import html
import os
from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, List, Mapping, Sequence

from .channels import Channel
from .i18n import labels
from .menu import ChannelPnl, ChannelResult, EngineeringRow, break_even_price


def money(value: float) -> str:
    return "{:,.0f}".format(value) if abs(value) >= 100 else "{:,.2f}".format(value)


def pct(value: float) -> str:
    return "{:.1f}%".format(value)


@dataclass
class ReportContext:
    restaurant: str
    period_label: str
    channels: Sequence[Channel]
    results: Mapping[str, Sequence[ChannelResult]]
    pnl: Sequence[ChannelPnl]
    engineering: Sequence[EngineeringRow]
    thin_margin_pct: float = 15.0
    target_margin_pct: float = 15.0
    generated_at: str = ""
    notes: List[str] = field(default_factory=list)
    lang: str = "en"

    @property
    def rtl(self) -> bool:
        return self.lang == "ar"


CSS = """
:root{--ink:#16202b;--muted:#5c6b7a;--line:#e3e8ee;--bad:#b42318;--warn:#b54708;--good:#067647;--bg:#f6f8fa}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,"Helvetica Neue",Arial,"Noto Sans Arabic","Segoe UI Historic",sans-serif}
.wrap{max-width:1140px;margin:0 auto;padding:32px 20px 64px}
header h1{font-size:26px;margin:0 0 4px}
header p{margin:0;color:var(--muted)}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:12px;margin:24px 0}
.card{background:#fff;border:1px solid var(--line);border-radius:12px;padding:16px}
.card .k{font-size:12px;letter-spacing:.03em;text-transform:uppercase;color:var(--muted)}
.card .v{font-size:24px;font-weight:650;margin-top:6px}
.card .s{font-size:13px;color:var(--muted);margin-top:2px}
section{background:#fff;border:1px solid var(--line);border-radius:12px;padding:20px;margin:18px 0;overflow-x:auto}
h2{font-size:17px;margin:0 0 4px}
.hint{color:var(--muted);font-size:13px;margin:0 0 14px}
table{width:100%;border-collapse:collapse;font-size:14px}
th,td{padding:8px 10px;text-align:end;border-bottom:1px solid var(--line);white-space:nowrap;unicode-bidi:plaintext}
th:first-child,td:first-child{text-align:start;white-space:normal}
th{font-size:12px;text-transform:uppercase;letter-spacing:.03em;color:var(--muted);font-weight:600;background:#fbfcfd}
tr:last-child td{border-bottom:none}
tfoot td{font-weight:650;background:#fbfcfd}
.tag{display:inline-block;padding:1px 8px;border-radius:999px;font-size:12px;font-weight:600;border:1px solid}
.tag.loss{color:var(--bad);border-color:#f3b7b2;background:#fdf2f1}
.tag.thin{color:var(--warn);border-color:#f5d0a9;background:#fdf6ec}
.tag.ok{color:var(--good);border-color:#a9e0c3;background:#effaf3}
.neg{color:var(--bad);font-weight:600}
.quad{display:grid;grid-template-columns:repeat(auto-fit,minmax(250px,1fr));gap:12px}
.q{border:1px solid var(--line);border-radius:10px;padding:14px}
.q h3{margin:0 0 6px;font-size:14px}
.q p{margin:0;color:var(--muted);font-size:12.5px}
.q ul{margin:8px 0 0;padding-inline-start:18px;font-size:14px}
footer{color:var(--muted);font-size:12.5px;margin-top:24px}
footer ul{padding-inline-start:18px}
"""


def _status_tag(status: str, L) -> str:
    text = {"ok": L["status_ok"], "thin": L["status_thin"], "loss": L["status_loss"]}[status]
    return '<span class="tag %s">%s</span>' % (status, html.escape(text))


def render_html(ctx: ReportContext) -> str:
    L = labels(ctx.lang)
    direction = "rtl" if ctx.rtl else "ltr"
    channels = list(ctx.channels)
    label_by_key = {c.key: c.label for c in channels}
    total_revenue = sum(p.revenue for p in ctx.pnl)
    total_food_ex = sum(p.food_ex_vat for p in ctx.pnl)
    total_contribution = sum(p.contribution for p in ctx.pnl)
    total_commission = sum(p.commission for p in ctx.pnl)
    total_packaging = sum(p.packaging for p in ctx.pnl)
    total_payment = sum(p.payment_fee for p in ctx.pnl)
    total_food_cost = sum(p.food_cost for p in ctx.pnl)
    total_units = sum(p.units for p in ctx.pnl)
    total_margin = 100.0 * total_contribution / total_food_ex if total_food_ex else 0.0
    loss_rows = [r for rows in ctx.results.values() for r in rows if r.status == "loss"]
    thin_rows = [r for rows in ctx.results.values() for r in rows if r.status == "thin"]

    parts: List[str] = []
    add = parts.append
    add('<!doctype html><html lang="%s" dir="%s"><head><meta charset="utf-8">' % (ctx.lang, direction))
    add('<meta name="viewport" content="width=device-width,initial-scale=1">')
    add("<title>%s - %s</title>" % (html.escape(L["title"]), html.escape(ctx.restaurant)))
    add("<style>%s</style></head><body><div class=\"wrap\">" % CSS)

    meta = [html.escape(ctx.restaurant), html.escape(ctx.period_label)]
    if ctx.generated_at:
        meta.append("%s %s" % (html.escape(L["generated"]), html.escape(ctx.generated_at)))
    add("<header><h1>%s</h1><p>%s</p></header>" % (html.escape(L["title"]), " &middot; ".join(meta)))

    add('<div class="cards">')
    add('<div class="card"><div class="k">%s</div><div class="v">%s</div><div class="s">%s</div></div>' % (
        html.escape(L["food_revenue"]), money(total_food_ex), html.escape(L["food_revenue_sub"])))
    add('<div class="card"><div class="k">%s</div><div class="v">%s</div><div class="s">%s</div></div>' % (
        html.escape(L["contribution"]), money(total_contribution), html.escape(L["contribution_sub"] % pct(total_margin))))
    add('<div class="card"><div class="k">%s</div><div class="v">%s</div><div class="s">%s</div></div>' % (
        html.escape(L["paid"]), money(total_commission + total_packaging + total_payment),
        html.escape(L["paid_sub"] % (money(total_commission), money(total_packaging), money(total_payment)))))
    add('<div class="card"><div class="k">%s</div><div class="v">%d</div><div class="s">%s</div></div>' % (
        html.escape(L["losing"]), len(loss_rows), html.escape(L["losing_sub"] % (len(thin_rows), pct(ctx.thin_margin_pct)))))
    add("</div>")

    # channel P&L
    add("<section><h2>%s</h2>" % html.escape(L["ch_title"]))
    add('<p class="hint">%s</p>' % html.escape(L["ch_hint"]))
    head = [L["ch_channel"], L["ch_orders"], L["ch_bill"], L["ch_food"], L["ch_commission"], L["ch_packaging"],
            L["ch_card"], L["ch_foodcost"], L["ch_contribution"], L["ch_margin"]]
    add("<table><thead><tr>%s</tr></thead><tbody>" % "".join("<th>%s</th>" % html.escape(h) for h in head))
    for row in ctx.pnl:
        cells = [
            html.escape(label_by_key.get(row.channel, row.channel)),
            money(row.units), money(row.revenue), money(row.food_ex_vat), money(row.commission),
            money(row.packaging), money(row.payment_fee), money(row.food_cost),
        ]
        add("<tr>%s<td class=\"%s\">%s</td><td>%s</td></tr>" % (
            "".join("<td>%s</td>" % c for c in cells),
            "neg" if row.contribution < 0 else "", money(row.contribution), pct(row.margin_pct)))
    add("</tbody><tfoot><tr>%s</tr></tfoot></table>" % "".join("<td>%s</td>" % c for c in [
        html.escape(L["ch_all"]), money(total_units), money(total_revenue), money(total_food_ex),
        money(total_commission), money(total_packaging), money(total_payment), money(total_food_cost),
        money(total_contribution), pct(total_margin)]))
    add('<p class="hint" style="margin:12px 0 0">%s</p></section>' % html.escape(L["amounts"]))

    # per dish
    add("<section><h2>%s</h2>" % html.escape(L["dish_title"]))
    add('<p class="hint">%s</p>' % html.escape(L["dish_hint"] % pct(ctx.target_margin_pct)))
    head = [L["dish_item"], L["dish_channel"], L["dish_price"], L["dish_foodcost"], L["dish_foodcost_pct"],
            L["dish_take"], L["dish_contribution"], L["dish_margin"], L["dish_status"],
            L["dish_target"] % pct(ctx.target_margin_pct)]
    add("<table><thead><tr>%s</tr></thead><tbody>" % "".join("<th>%s</th>" % html.escape(h) for h in head))
    for item in sorted(ctx.results):
        for row in ctx.results[item]:
            channel = next(c for c in channels if c.key == row.channel)
            try:
                target_price = break_even_price(row.food_cost, channel, ctx.target_margin_pct)
                target_cell = money(target_price)
            except ValueError:
                target_cell = html.escape(L["impossible"])
            add("<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td class=\"%s\">%s</td><td>%s</td><td>%s</td><td>%s</td></tr>" % (
                html.escape(item), html.escape(label_by_key.get(row.channel, row.channel)), money(row.price),
                money(row.food_cost), pct(row.food_cost_pct), pct(row.take_rate_pct),
                "neg" if row.contribution < 0 else "", money(row.contribution), pct(row.margin_pct),
                _status_tag(row.status, L), target_cell))
    add("</tbody></table></section>")

    # menu engineering
    if ctx.engineering:
        add("<section><h2>%s</h2>" % html.escape(L["eng_title"]))
        add('<p class="hint">%s</p>' % html.escape(L["eng_hint"]))
        add('<div class="quad">')
        for key in ("star", "plowhorse", "puzzle", "dog"):
            rows = [r for r in ctx.engineering if r.quadrant == key]
            add('<div class="q"><h3>%s (%d)</h3><p>%s</p>' % (
                html.escape(L[key]), len(rows), html.escape(L[key + "_blurb"])))
            if rows:
                add("<ul>")
                for r in rows:
                    add("<li>%s &mdash; %s %s, %s EGP</li>" % (
                        html.escape(r.item), money(r.units), html.escape(L["orders"]), money(r.contribution)))
                add("</ul>")
            add("</div>")
        add("</div></section>")

    add("<footer><strong>%s</strong><ul>" % html.escape(L["footer_title"]))
    for note in ctx.notes:
        add("<li>%s</li>" % html.escape(note))
    add("</ul></footer></div></body></html>")
    return "".join(parts)


def write_report(out_dir: str, ctx: ReportContext, filename: str = "report.html") -> str:
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, filename)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(render_html(ctx))
    return path


def write_csv(out_dir: str, ctx: ReportContext, filename: str = "dish_margins.csv") -> str:
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, filename)
    fields = ["item", "channel", "menu_price", "food_cost", "food_cost_pct", "channel_take_pct",
              "contribution", "margin_pct", "status"]
    with open(path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(fields)
        for item in sorted(ctx.results):
            for row in ctx.results[item]:
                writer.writerow([
                    item, row.channel, round(row.price, 2), round(row.food_cost, 2),
                    round(row.food_cost_pct, 2), round(row.take_rate_pct, 2),
                    round(row.contribution, 2), round(row.margin_pct, 2), row.status,
                ])
    return path


def console_summary(ctx: ReportContext) -> str:
    L = labels(ctx.lang)
    lines: List[str] = []
    label_by_key = {c.key: c.label for c in ctx.channels}
    lines.append("%s - %s" % (ctx.restaurant, ctx.period_label))
    lines.append("")
    lines.append("%-14s %8s %12s %12s %8s" % (L["ch_channel"][:14], L["ch_orders"][:8], L["ch_food"][:12], L["ch_contribution"][:12], L["ch_margin"][:8]))
    for row in ctx.pnl:
        lines.append("%-14s %8s %12s %12s %8s" % (
            label_by_key.get(row.channel, row.channel)[:14], money(row.units), money(row.food_ex_vat),
            money(row.contribution), pct(row.margin_pct)))
    problems = [(item, row) for item in sorted(ctx.results) for row in ctx.results[item] if row.status != "ok"]
    if problems:
        lines.append("")
        lines.append("needs attention:")
        for item, row in problems:
            lines.append("  %-26s %-13s contribution %8s EGP  margin %6s  (%s)" % (
                item[:26], label_by_key.get(row.channel, row.channel)[:13], money(row.contribution),
                pct(row.margin_pct), row.status))
    return "\n".join(lines)
