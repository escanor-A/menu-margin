"""Several months side by side, so the gap shows as a line and not a number.

One statement tells a restaurant whether this month was paid right. Three
statements tell it whether the app is drifting: the effective commission rate
creeping up, the money at stake growing, the objection window missed twice in a
row. That is the question an owner asks after the first audit, and it needs
history, not a bigger report.

Reads a manifest of months, runs the same audit on each, and renders one table.
"""

from __future__ import annotations

import csv
import html
import json
import os
from dataclasses import dataclass, field
from datetime import date
from typing import Dict, List, Optional, Sequence

from .audit import Contract, AuditResult, audit
from .audit_demo import write_demo_files
from .audit_report import _lang, money
from .report import CSS
from .statement import StatementMeta, load_orders, load_statement


class TrendError(ValueError):
    """The manifest or one of its months cannot be read."""


@dataclass(frozen=True)
class MonthInput:
    label: str
    statement: str
    orders: str
    meta: Optional[str] = None


def load_manifest(path: str) -> List[MonthInput]:
    with open(path, encoding="utf-8-sig") as fh:
        raw = json.load(fh)
    months = raw.get("months") if isinstance(raw, dict) else raw
    if not isinstance(months, list) or not months:
        raise TrendError("%s needs a non-empty list of months" % path)
    out: List[MonthInput] = []
    for item in months:
        if not isinstance(item, dict):
            raise TrendError("each month in %s must be an object" % path)
        for key in ("label", "statement", "orders"):
            if not item.get(key):
                raise TrendError("a month in %s is missing %s" % (path, key))
        out.append(MonthInput(
            label=str(item["label"]),
            statement=str(item["statement"]),
            orders=str(item["orders"]),
            meta=str(item["meta"]) if item.get("meta") else None,
        ))
    return out


@dataclass
class MonthRow:
    label: str
    statement_date: Optional[date]
    lines: int
    gross: float
    commission_charged: float
    commission_expected: float
    net_stated: float
    at_stake: float
    findings: int
    deadline: Optional[date] = None
    days_left: Optional[int] = None
    payout_state: str = "unknown"
    result: Optional[AuditResult] = None

    @property
    def charged_rate(self) -> float:
        return 100.0 * self.commission_charged / self.gross if self.gross else 0.0

    @property
    def expected_rate(self) -> float:
        return 100.0 * self.commission_expected / self.gross if self.gross else 0.0

    @property
    def at_stake_pct(self) -> float:
        return 100.0 * self.at_stake / self.gross if self.gross else 0.0

    @property
    def deadline_state(self) -> str:
        if self.deadline is None or self.days_left is None:
            return "unknown"
        return "open" if self.days_left >= 0 else "closed"

    def as_dict(self) -> Dict[str, object]:
        return {
            "label": self.label,
            "statement_date": self.statement_date.isoformat() if self.statement_date else None,
            "lines": self.lines,
            "gross": round(self.gross, 2),
            "commission_charged": round(self.commission_charged, 2),
            "commission_expected": round(self.commission_expected, 2),
            "charged_rate": round(self.charged_rate, 2),
            "expected_rate": round(self.expected_rate, 2),
            "net_stated": round(self.net_stated, 2),
            "at_stake": round(self.at_stake, 2),
            "at_stake_pct": round(self.at_stake_pct, 2),
            "findings": self.findings,
            "deadline": self.deadline.isoformat() if self.deadline else None,
            "deadline_state": self.deadline_state,
            "payout_state": self.payout_state,
        }


@dataclass
class TrendResult:
    contract: Contract
    rows: List[MonthRow] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)

    @property
    def gross(self) -> float:
        return sum(r.gross for r in self.rows)

    @property
    def at_stake(self) -> float:
        return sum(r.at_stake for r in self.rows)

    @property
    def at_stake_pct(self) -> float:
        return 100.0 * self.at_stake / self.gross if self.gross else 0.0

    @property
    def commission_charged(self) -> float:
        return sum(r.commission_charged for r in self.rows)

    @property
    def commission_expected(self) -> float:
        return sum(r.commission_expected for r in self.rows)

    @property
    def charged_rate(self) -> float:
        return 100.0 * self.commission_charged / self.gross if self.gross else 0.0

    @property
    def expected_rate(self) -> float:
        return 100.0 * self.commission_expected / self.gross if self.gross else 0.0

    def worst(self) -> Optional[MonthRow]:
        return max(self.rows, key=lambda r: r.at_stake) if self.rows else None

    def first_and_last(self):
        if not self.rows:
            return None, None
        ordered = sorted(self.rows, key=lambda r: (r.statement_date or date.min, r.label))
        return ordered[0], ordered[-1]

    def missed_deadlines(self) -> int:
        return sum(1 for r in self.rows if r.deadline_state == "closed")

    def as_dict(self) -> Dict[str, object]:
        return {
            "contract": self.contract.as_dict(),
            "months": [r.as_dict() for r in self.rows],
            "totals": {
                "gross": round(self.gross, 2),
                "commission_charged": round(self.commission_charged, 2),
                "commission_expected": round(self.commission_expected, 2),
                "charged_rate": round(self.charged_rate, 2),
                "expected_rate": round(self.expected_rate, 2),
                "at_stake": round(self.at_stake, 2),
                "at_stake_pct": round(self.at_stake_pct, 2),
            },
            "missed_deadlines": self.missed_deadlines(),
            "notes": list(self.notes),
        }


def _payout_state(result: AuditResult) -> str:
    if result.payout is None:
        return "unknown"
    if result.payout.method == "none":
        return "missing"
    if result.payout.difference < -result.contract.tolerance:
        return "short"
    if result.payout.difference > result.contract.tolerance:
        return "over"
    return "matched"


def audit_month(month: MonthInput, contract: Contract, today: Optional[date] = None,
                credits=()) -> MonthRow:
    statement = load_statement(month.statement)
    orders = load_orders(month.orders)
    meta = StatementMeta.from_json(month.meta) if month.meta else StatementMeta()
    result = audit(statement, orders, contract, meta=meta, today=today, credits=credits)
    return MonthRow(
        label=month.label,
        statement_date=meta.statement_date,
        lines=result.statement_lines,
        gross=result.totals["gross"],
        commission_charged=result.totals["commission_charged"],
        commission_expected=result.totals["commission_expected"],
        net_stated=result.totals["net_stated"],
        at_stake=result.at_stake,
        findings=len(result.findings),
        deadline=result.deadline,
        days_left=result.days_left,
        payout_state=_payout_state(result),
        result=result,
    )


def build_trend(months: Sequence[MonthInput], contract: Contract,
                today: Optional[date] = None) -> TrendResult:
    rows = [audit_month(m, contract, today) for m in months]
    rows.sort(key=lambda r: (r.statement_date or date.min, r.label))
    notes: List[str] = []
    if any(r.statement_date is None for r in rows):
        notes.append("note_no_date")
    if any(r.payout_state == "unknown" for r in rows):
        notes.append("note_no_bank")
    return TrendResult(contract=contract, rows=rows, notes=notes)


LABELS = {
    "en": {
        "title": "Statement audit over time",
        "subtitle": "%s - %d months",
        "subtitle_plain": "%d months",
        "month": "Month",
        "lines": "Orders",
        "gross": "Bills",
        "charged": "Commission charged",
        "expected": "Contract rate",
        "at_stake": "Money to chase",
        "share": "of bills",
        "deadline": "Objection",
        "payout": "Transfer",
        "total": "All months",
        "open": "open",
        "closed": "closed",
        "unknown": "unknown",
        "matched": "matched",
        "short": "short",
        "missing": "missing",
        "over": "over",
        "what_changed": "What the months say together",
        "rate_drift": "Commission charged went from %s to %s against a contract rate of %s.",
        "stake_drift": "Money to chase went from %s to %s per month.",
        "deadlines": "%d of %d months passed their objection window.",
        "worst": "The worst month was %s: %s EGP, %s of its bills.",
        "clean": "No month shows money the app should not have kept.",
        "hint": "Each month is audited with the same contract, so the columns compare like with like. Open a month's own report for the order ids behind a number.",
        "footer": "Amounts in EGP. Business days skip Friday and Saturday. Rates are the ones in the contract file, because the apps do not publish theirs.",
        "notes": "Notes",
        "note_no_date": "A month without a statement date cannot be placed in the deadline view.",
        "note_no_bank": "Months without a bank file cannot be checked for the transfer.",
    },
    "ar": {
        "title": "تدقيق الكشوف على مدار الشهور",
        "subtitle": "%s - %d شهور",
        "subtitle_plain": "%d شهور",
        "month": "الشهر",
        "lines": "أوردرات",
        "gross": "فواتير",
        "charged": "عمولة اتخصمت",
        "expected": "نسبة التعاقد",
        "at_stake": "فلوس محتاجة متابعة",
        "share": "من الفواتير",
        "deadline": "الاعتراض",
        "payout": "التحويل",
        "total": "كل الشهور",
        "open": "مفتوح",
        "closed": "خلص",
        "unknown": "مش معروف",
        "matched": "مطابق",
        "short": "ناقص",
        "missing": "مش موجود",
        "over": "زيادة",
        "what_changed": "الشهور بتقول إيه مع بعض",
        "rate_drift": "العمولة اللي اتخصمت راحت من %s لـ%s والتعاقد على %s.",
        "stake_drift": "الفلوس اللي محتاجة متابعة راحت من %s لـ%s في الشهر.",
        "deadlines": "%d من %d شهور عدّت مدة الاعتراض بتاعتها.",
        "worst": "أسوأ شهر كان %s: %s جنيه، يعني %s من فواتيره.",
        "clean": "مفيش شهر فيه فلوس التطبيق شكله خدها وهو مش من حقه.",
        "hint": "كل شهر متدقق بنفس التعاقد، فالاعمدة بتتقارن على أساس واحد. افتح تقرير الشهر نفسه لأرقام الأوردرات.",
        "footer": "المبالغ بالجنيه. أيام العمل بتتخطى الجمعة والسبت. النسب هي اللي في ملف التعاقد لأن التطبيقات مش بتنشر نسبها.",
        "notes": "ملاحظات",
        "note_no_date": "الشهر اللي من غير تاريخ كشف مش بنقدر نحطه في مدة الاعتراض.",
        "note_no_bank": "الشهور اللي من غير ملف بنك مش بنقدر نتأكد من التحويل فيها.",
    },
}


def console_trend(result: TrendResult, lang: str = "en", restaurant: str = "") -> str:
    lang = _lang(lang)
    L = LABELS[lang]
    out: List[str] = [L["title"] + ((" - " + restaurant) if restaurant else "")]
    out.append((L["subtitle"] % (restaurant, len(result.rows))) if restaurant
               else (L["subtitle_plain"] % len(result.rows)))
    out.append("")
    header = "%-16s %6s %12s %7s %7s %12s %7s" % (
        L["month"], L["lines"], L["gross"], "rate%", "exp%", L["at_stake"], "share%")
    out.append(header)
    for row in result.rows:
        out.append("%-16s %6d %12s %7.2f %7.2f %12s %7.2f" % (
            row.label, row.lines, money(row.gross), row.charged_rate, row.expected_rate,
            money(row.at_stake), row.at_stake_pct))
    out.append("%-16s %6s %12s %7.2f %7.2f %12s %7.2f" % (
        L["total"], "", money(result.gross), result.charged_rate, result.expected_rate,
        money(result.at_stake), result.at_stake_pct))
    out.append("")
    first, last = result.first_and_last()
    if first and last and first is not last:
        out.append(L["rate_drift"] % (
            "%.2f%%" % first.charged_rate, "%.2f%%" % last.charged_rate,
            "%.2f%%" % result.expected_rate))
        out.append(L["stake_drift"] % (money(first.at_stake), money(last.at_stake)))
    missed = result.missed_deadlines()
    if result.rows:
        out.append(L["deadlines"] % (missed, len(result.rows)))
    worst = result.worst()
    if worst and worst.at_stake > 0:
        out.append(L["worst"] % (worst.label, money(worst.at_stake), "%.1f%%" % worst.at_stake_pct))
    else:
        out.append(L["clean"])
    for note in result.notes:
        out.append(L["notes"] + ": " + L.get(note, note))
    return "\n".join(out)


def write_trend_csv(out_dir: str, result: TrendResult) -> str:
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, "trend.csv")
    with open(path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(["month", "statement_date", "orders", "bills_egp", "commission_charged_egp",
                         "charged_rate_pct", "expected_rate_pct", "at_stake_egp", "at_stake_pct",
                         "findings", "deadline", "deadline_state", "payout_state"])
        for row in result.rows:
            writer.writerow([
                row.label,
                row.statement_date.isoformat() if row.statement_date else "",
                row.lines,
                "%.2f" % row.gross,
                "%.2f" % row.commission_charged,
                "%.2f" % row.charged_rate,
                "%.2f" % row.expected_rate,
                "%.2f" % row.at_stake,
                "%.2f" % row.at_stake_pct,
                row.findings,
                row.deadline.isoformat() if row.deadline else "",
                row.deadline_state,
                row.payout_state,
            ])
    return path


def render_trend_html(result: TrendResult, restaurant: str, lang: str = "en",
                      generated_at: str = "") -> str:
    lang = _lang(lang)
    L = LABELS[lang]
    rtl = lang == "ar"

    def bar(share: float) -> str:
        """The share of the month's bills that is in dispute, on a 0-25% scale."""
        width = max(0.0, min(100.0, share * 4))
        return ('<div style="display:flex;align-items:center;gap:6px;justify-content:flex-end">'
                '<span style="font-size:12px;color:#5c6b7a">%.1f%%</span>'
                '<div style="background:#eef2f6;border-radius:4px;height:8px;width:64px">'
                '<div style="background:#b42318;height:8px;border-radius:4px;width:%.0f%%"></div>'
                '</div></div>' % (share, width))

    rows_html = []
    for row in result.rows:
        rows_html.append(
            "<tr><td>%s</td><td>%d</td><td>%s</td><td>%.2f</td><td>%.2f</td><td class=\"neg\">%s</td>"
            "<td>%s</td><td>%s</td><td>%s</td></tr>" % (
                html.escape(row.label), row.lines, money(row.gross), row.charged_rate,
                row.expected_rate, money(row.at_stake),
                bar(row.at_stake_pct),
                html.escape(L.get(row.deadline_state, row.deadline_state)),
                html.escape(L.get(row.payout_state, row.payout_state)),
            ))
    rows_html.append(
        "<tr><td><strong>%s</strong></td><td></td><td>%s</td><td>%.2f</td><td>%.2f</td>"
        "<td class=\"neg\"><strong>%s</strong></td><td>%.2f%%</td><td></td><td></td></tr>" % (
            html.escape(L["total"]), money(result.gross), result.charged_rate,
            result.expected_rate, money(result.at_stake), result.at_stake_pct))

    first, last = result.first_and_last()
    lines: List[str] = []
    if first and last and first is not last:
        lines.append(L["rate_drift"] % ("%.2f%%" % first.charged_rate,
                                        "%.2f%%" % last.charged_rate,
                                        "%.2f%%" % result.expected_rate))
        lines.append(L["stake_drift"] % (money(first.at_stake), money(last.at_stake)))
    if result.rows:
        lines.append(L["deadlines"] % (result.missed_deadlines(), len(result.rows)))
    worst = result.worst()
    if worst and worst.at_stake > 0:
        lines.append(L["worst"] % (worst.label, money(worst.at_stake), "%.1f%%" % worst.at_stake_pct))
    else:
        lines.append(L["clean"])
    summary_html = "".join("<li>%s</li>" % html.escape(x) for x in lines)

    notes_html = ""
    if result.notes:
        notes_html = "<section><h2>%s</h2><ul style=\"margin:0;padding-inline-start:18px\">%s</ul></section>" % (
            html.escape(L["notes"]),
            "".join("<li>%s</li>" % html.escape(L.get(n, n)) for n in result.notes))

    direction = ' dir="rtl" lang="ar"' if rtl else ""
    return """<!doctype html>
<html%(dir)s>
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>%(title)s</title>
<style>%(css)s
.neg{color:#b42318;font-weight:600}
</style></head>
<body><div class="wrap">
<header><h1>%(title)s</h1><p>%(subtitle)s</p><p>%(when)s</p></header>
<section>
<h2>%(what_changed)s</h2>
<ul style="margin:0 0 4px;padding-inline-start:18px">%(summary)s</ul>
</section>
<section>
<h2>%(month)s</h2>
<p class="hint">%(hint)s</p>
<table><thead><tr><th>%(month)s</th><th>%(lines)s</th><th>%(gross)s</th>
<th>%(charged)s %%</th><th>%(expected)s %%</th><th>%(at_stake)s</th><th>%(share)s</th>
<th>%(deadline)s</th><th>%(payout)s</th></tr></thead>
<tbody>%(rows)s</tbody></table>
</section>
%(notes)s
<footer><p>%(footer)s</p></footer>
</div></body></html>
""" % {
        "dir": direction,
        "title": html.escape(L["title"]),
        "subtitle": html.escape((L["subtitle"] % (restaurant, len(result.rows))) if restaurant
                                else (L["subtitle_plain"] % len(result.rows))),
        "when": html.escape(generated_at),
        "what_changed": html.escape(L["what_changed"]),
        "summary": summary_html,
        "month": html.escape(L["month"]),
        "hint": html.escape(L["hint"]),
        "lines": html.escape(L["lines"]),
        "gross": html.escape(L["gross"]),
        "charged": html.escape(L["charged"]),
        "expected": html.escape(L["expected"]),
        "at_stake": html.escape(L["at_stake"]),
        "share": html.escape(L["share"]),
        "deadline": html.escape(L["deadline"]),
        "payout": html.escape(L["payout"]),
        "rows": "".join(rows_html),
        "notes": notes_html,
        "footer": html.escape(L["footer"]),
        "css": CSS,
    }


def write_trend_report(out_dir: str, result: TrendResult, restaurant: str, lang: str = "en",
                       generated_at: str = "") -> str:
    os.makedirs(out_dir, exist_ok=True)
    name = "trend-ar.html" if _lang(lang) == "ar" else "trend.html"
    path = os.path.join(out_dir, name)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(render_trend_html(result, restaurant, lang, generated_at))
    return path


DEMO_MONTHS = (
    (("September 2026", "سبتمبر 2026"), date(2026, 9, 1), 41),
    (("October 2026", "أكتوبر 2026"), date(2026, 10, 1), 44),
    (("November 2026", "نوفمبر 2026"), date(2026, 11, 1), 60),
)


def write_demo_trend(out_dir: str, lang: str = "en") -> str:
    """Three synthetic months and a manifest pointing at them."""
    os.makedirs(out_dir, exist_ok=True)
    months = []
    pick = 1 if _lang(lang) == "ar" else 0
    for index, (labels, start, count) in enumerate(DEMO_MONTHS):
        label = labels[pick]
        sub = os.path.join(out_dir, "month-%d" % (index + 1))
        paths = write_demo_files(sub, seed=7 + index, count=count, start=start, period=label)
        months.append({
            "label": label,
            "statement": paths["statement"],
            "orders": paths["orders"],
            "meta": paths["meta"],
        })
    manifest = os.path.join(out_dir, "months.json")
    with open(manifest, "w", encoding="utf-8") as fh:
        json.dump({"months": months}, fh, indent=2, ensure_ascii=False)
        fh.write("\n")
    return manifest
