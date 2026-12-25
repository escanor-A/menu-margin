"""The one-page sheet: what an owner prints and hands to the accountant.

Four numbers, the five worst findings, and the date the objection window closes.
Everything it needs is already in the audit result, so it is a view, not a
second analysis.
"""

from __future__ import annotations

import html
import os

from .audit import AuditResult
from .audit_report import _lang, kind_label
from .report import money


SUMMARY_LABELS = {
    "en": {
        "title": "Statement check",
        "at_stake": "Money to chase",
        "over": "Commission over contract",
        "missing": "Orders with no line",
        "deadline": "Object to the statement by",
        "closed": "The objection window closed on %s",
        "open": "%s business days left",
        "top": "The first things to fix",
        "none": "The statement matches the contract and your log.",
        "action": "Quote the order ids below when you dispute. Nothing here is a guess: every number comes from the statement and your own log.",
        "foot": "Menu-margin, statement audit. Amounts in EGP.",
        "columns": ("Problem", "Order", "EGP"),
    },
    "ar": {
        "title": "تدقيق الكشف",
        "at_stake": "فلوس محتاجة متابعة",
        "over": "عمولة زيادة عن التعاقد",
        "missing": "أوردرات من غير سطر",
        "deadline": "آخر يوم للاعتراض",
        "closed": "مدة الاعتراض خلصت يوم %s",
        "open": "باقي %s يوم عمل",
        "top": "أول حاجات تتعمل",
        "none": "الكشف مطابق للتعاقد ولسجلك.",
        "action": "اذكر أرقام الأوردرات اللي تحت في الاعتراض. مفيش رقم هنا تخمين: كل حاجة جاية من الكشف ومن سجلك.",
        "foot": "menu-margin - تدقيق الكشف. المبالغ بالجنيه.",
        "columns": ("المشكلة", "الأوردر", "جنيه"),
    },
}


def render_summary(result: AuditResult, restaurant: str, period: str, lang: str = "en",
                   generated_at: str = "") -> str:
    """One A4 page: the four numbers, the worst five findings, and the deadline."""
    lang = _lang(lang)
    L = SUMMARY_LABELS[lang]
    counts = result.count_by_kind()
    t = result.totals
    over = t["commission_charged"] - t["commission_expected"]

    if result.deadline is None:
        deadline_html = ""
    elif result.days_left is not None and result.days_left < 0:
        deadline_html = '<div class="alert">%s</div>' % html.escape(
            L["closed"] % result.deadline.isoformat())
    else:
        deadline_html = '<div class="deadline"><strong>%s</strong> %s - %s</div>' % (
            html.escape(L["deadline"]), result.deadline.isoformat(),
            html.escape(L["open"] % result.days_left))

    rows = []
    for finding in result.sorted_findings()[:5]:
        rows.append("<tr><td>%s</td><td dir=\"ltr\">%s</td><td>%s</td></tr>" % (
            html.escape(kind_label(finding.kind, lang)),
            html.escape(finding.order_id or "-"),
            money(finding.amount)))
    if not rows:
        rows.append('<tr><td colspan="3">%s</td></tr>' % html.escape(L["none"]))

    direction = ' dir="rtl" lang="ar"' if lang == "ar" else ""
    cols = L["columns"]
    return """<!doctype html>
<html%(dir)s><head><meta charset="utf-8"><title>%(title)s</title>
<style>
@page{size:A4;margin:14mm}
body{margin:0;background:#fff;color:#16202b;font:13px/1.5 -apple-system,"Segoe UI",Roboto,"Noto Sans Arabic",Arial,sans-serif}
.wrap{max-width:760px;margin:0 auto;padding:10px}
h1{font-size:22px;margin:0 0 2px}
.sub{color:#5c6b7a;margin:0 0 14px}
.nums{display:grid;grid-template-columns:repeat(3,1fr);gap:8px;margin-bottom:12px}
.n{border:1px solid #e3e8ee;border-radius:10px;padding:10px}
.n .k{font-size:11px;color:#5c6b7a;text-transform:uppercase;letter-spacing:.03em}
.n .v{font-size:20px;font-weight:700;margin-top:4px}
.alert{background:#fdf2f1;border:1px solid #f3b7b2;color:#b42318;border-radius:8px;padding:8px 10px;margin-bottom:10px;font-weight:600}
.deadline{border:1px solid #e3e8ee;border-radius:8px;padding:8px 10px;margin-bottom:12px}
table{width:100%%;border-collapse:collapse;font-size:12.5px}
th,td{padding:6px 8px;border-bottom:1px solid #e3e8ee;text-align:end}
th:first-child,td:first-child{text-align:start}
th{font-size:11px;color:#5c6b7a;text-transform:uppercase;letter-spacing:.03em}
.action{margin-top:12px;padding:10px;background:#f6f8fa;border-radius:8px;font-size:12px}
.foot{margin-top:10px;color:#5c6b7a;font-size:11px}
</style></head><body><div class="wrap">
<h1>%(title)s</h1>
<p class="sub">%(who)s</p>
<div class="nums">
<div class="n"><div class="k">%(at_stake)s</div><div class="v">%(stake)s</div></div>
<div class="n"><div class="k">%(over)s</div><div class="v">%(over_v)s</div></div>
<div class="n"><div class="k">%(missing)s</div><div class="v">%(missing_v)s</div></div>
</div>
%(deadline)s
<h2 style="font-size:14px;margin:0 0 6px">%(top)s</h2>
<table><thead><tr><th>%(c1)s</th><th>%(c2)s</th><th>%(c3)s</th></tr></thead><tbody>%(rows)s</tbody></table>
<div class="action">%(action)s</div>
<div class="foot">%(foot)s</div>
</div></body></html>
""" % {
        "dir": direction,
        "title": html.escape(L["title"]),
        "who": html.escape("%s - %s - %s" % (restaurant or "-", period or "-", generated_at)),
        "at_stake": html.escape(L["at_stake"]),
        "stake": html.escape(money(result.at_stake) + " EGP"),
        "over": html.escape(L["over"]),
        "over_v": html.escape(money(over) + " EGP"),
        "missing": html.escape(L["missing"]),
        "missing_v": "%d / %d" % (counts.get("missing_order", 0), counts.get("unknown_order", 0)),
        "deadline": deadline_html,
        "top": html.escape(L["top"]),
        "c1": html.escape(cols[0]),
        "c2": html.escape(cols[1]),
        "c3": html.escape(cols[2]),
        "rows": "".join(rows),
        "action": html.escape(L["action"]),
        "foot": html.escape(L["foot"]),
    }


def write_summary_sheet(out_dir: str, result: AuditResult, restaurant: str, period: str,
                        lang: str = "en", generated_at: str = "") -> str:
    os.makedirs(out_dir, exist_ok=True)
    name = "audit-summary-ar.html" if _lang(lang) == "ar" else "audit-summary.html"
    path = os.path.join(out_dir, name)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(render_summary(result, restaurant, period, lang, generated_at))
    return path


