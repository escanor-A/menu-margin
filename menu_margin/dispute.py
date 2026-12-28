"""The paragraph an owner actually sends.

An audit that ends in a table leaves the hard part undone: somebody has to write
to the app, in a language it answers, naming the orders and the clause. This
turns the findings into that letter, in English or Arabic, with the order ids and
the amounts already in it.

It cites the restaurant terms for Egypt, which are the app's own document: the
five business day review window (clause 5.4), payment timing (clause 5.5), and
commission staying on the full order value after a partial refund (clause 6.12).
It does not invent a support address: that comes from the partner portal, so the
letter leaves a line for it.
"""

from __future__ import annotations

import html
import os
from typing import Dict, List, Optional, Sequence

from .audit import AuditResult, Finding
from .audit_report import _lang, describe, kind_label
from .report import money

MAX_IDS = 8

TEXT = {
    "en": {
        "to": "To: {app} partner support ({address})",
        "subject": "Subject: dispute of the {period} statement - {restaurant} - EGP {amount}",
        "opening": (
            "We are disputing the {period} statement{dated}. We checked it against our own order "
            "log and against our agreement, and it leaves EGP {amount} that should have been paid "
            "to us."
        ),
        "dated": " dated {date}",
        "section": "{n}. {label}: {count} {unit}, EGP {amount}",
        "unit_one": "order",
        "unit_many": "orders",
        "ids": "   order ids: {ids}",
        "more": "   and {n} more, listed in the attached findings",
        "detail": "   {text}",
        "window": (
            "The statement is dated {date}. Under clause 5.4 of the restaurant terms we have five "
            "business days to object, which ends on {deadline}.{late}"
        ),
        "late": " That date has passed, so we are asking you to reopen the statement rather than treat it as approved.",
        "ask": "We ask that you either re-issue the statement with these corrections, or tell us in writing which of these lines you dispute and why.",
        "attached": "Attached: the statement export, our order log, and the findings list with every order id.",
        "signoff": "Regards,\n{restaurant}",
        "none_subject": "Subject: {period} statement - {restaurant}",
        "none_body": (
            "We checked the {period} statement against our order log and our agreement and found "
            "nothing to dispute. This note is for our records only."
        ),
        "title": "Dispute letter",
    },
    "ar": {
        "to": "إلى: دعم شركاء {app} ({address})",
        "subject": "الموضوع: اعتراض على كشف {period} - {restaurant} - {amount} جنيه",
        "opening": (
            "بنعترض على كشف {period}{dated}. راجعناه على سجل الأوردرات بتاعنا وعلى تعاقدنا، "
            "وفيه {amount} جنيه المفروض تكون اتحولت لنا."
        ),
        "dated": " بتاريخ {date}",
        "section": "{n}. {label}: {count} أوردر، {amount} جنيه",
        "unit_one": "أوردر",
        "unit_many": "أوردر",
        "ids": "   أرقام الأوردرات: {ids}",
        "more": "   و{n} كمان موجودين في قايمة الملاحظات المرفقة",
        "detail": "   {text}",
        "window": (
            "الكشف بتاريخ {date}. حسب بند 5.4 من شروط المطاعم عندنا خمسة أيام عمل للاعتراض، "
            "والمدة تخلص يوم {deadline}.{late}"
        ),
        "late": " التاريخ ده عدّى، فبنطلب إعادة فتح الكشف بدل ما يتعتبر مقبول.",
        "ask": "بنطلب إما إصدار الكشف تاني بالتصحيحات دي، أو إبلاغنا كتابةً بالبنود اللي بتعترضوا عليها والسبب.",
        "attached": "المرفقات: ملف الكشف، سجل الأوردرات بتاعنا، وقايمة الملاحظات بأرقام الأوردرات.",
        "signoff": "شكراً،\n{restaurant}",
        "none_subject": "الموضوع: كشف {period} - {restaurant}",
        "none_body": (
            "راجعنا كشف {period} على سجل الأوردرات بتاعنا وعلى تعاقدنا وملقيناش حاجة نعترض عليها. "
            "الرسالة دي للسجل عندنا بس."
        ),
        "title": "خطاب اعتراض",
    },
}

# The kinds that carry money, in the order a letter should raise them.
LETTER_KINDS = (
    "payout_missing",
    "payout_partial",
    "gap_subset",
    "duplicate_order",
    "missing_order",
    "unexplained_deduction",
    "commission_overcharge",
    "refund_over_total",
    "psp_overcharge",
    "unknown_order",
    "status_mismatch",
)


def _ids_for(findings: Sequence[Finding], limit: int = MAX_IDS):
    ids = [f.order_id for f in findings if f.order_id]
    seen: List[str] = []
    for order_id in ids:
        if order_id not in seen:
            seen.append(order_id)
    return seen[:limit], max(0, len(seen) - limit)


def build_letter(result: AuditResult, restaurant: str, period: str, lang: str = "en",
                 app_label: str = "the delivery app", address: str = "") -> Dict[str, str]:
    """Return {"subject", "body"} for the letter in the requested language."""
    lang = _lang(lang)
    L = TEXT[lang]
    disputed = [f for f in result.sorted_findings()
                if f.kind in LETTER_KINDS and f.amount > 0]
    date_label = result.meta.statement_date.isoformat() if result.meta.statement_date else ""

    if not disputed:
        return {
            "subject": L["none_subject"].format(period=period, restaurant=restaurant),
            "body": L["none_body"].format(period=period),
        }

    by_kind: Dict[str, List[Finding]] = {}
    for finding in disputed:
        by_kind.setdefault(finding.kind, []).append(finding)

    lines: List[str] = []
    lines.append(L["to"].format(app=app_label, address=address or "-"))
    lines.append("")
    lines.append(L["opening"].format(
        period=period, restaurant=restaurant, amount=money(result.at_stake),
        dated=(L["dated"].format(date=date_label) if date_label else "")))
    lines.append("")

    number = 0
    for kind in LETTER_KINDS:
        group = by_kind.get(kind)
        if not group:
            continue
        number += 1
        amount = sum(f.amount for f in group)
        lines.append(L["section"].format(
            n=number, label=kind_label(kind, lang), count=len(group),
            unit=(L["unit_one"] if len(group) == 1 else L["unit_many"]),
            amount=money(amount)))
        ids, extra = _ids_for(group)
        if ids:
            lines.append(L["ids"].format(ids=", ".join(ids)))
        if extra:
            lines.append(L["more"].format(n=extra))
        lines.append(L["detail"].format(text=describe(group[0], lang)))
        lines.append("")

    if result.deadline is not None and date_label:
        late = bool(result.days_left is not None and result.days_left < 0)
        lines.append(L["window"].format(date=date_label, deadline=result.deadline.isoformat(),
                                        late=(L["late"] if late else "")))
        lines.append("")
    lines.append(L["ask"])
    lines.append("")
    lines.append(L["attached"])
    lines.append("")
    lines.append(L["signoff"].format(restaurant=restaurant))
    return {
        "subject": L["subject"].format(period=period, restaurant=restaurant,
                                       amount=money(result.at_stake)),
        "body": "\n".join(lines),
    }


def render_letter_html(letter: Dict[str, str], lang: str = "en", title: str = "") -> str:
    lang = _lang(lang)
    direction = ' dir="rtl" lang="ar"' if lang == "ar" else ""
    body = html.escape(letter["body"]).replace("\n", "<br>\n")
    return """<!doctype html>
<html%(dir)s><head><meta charset="utf-8"><title>%(title)s</title>
<style>
@page{size:A4;margin:18mm}
body{margin:0;background:#fff;color:#16202b;font:13.5px/1.7 -apple-system,"Segoe UI",Roboto,"Noto Sans Arabic",Arial,sans-serif}
.wrap{max-width:720px;margin:0 auto;padding:16px}
h1{font-size:18px;margin:0 0 12px}
.letter{border:1px solid #e3e8ee;border-radius:10px;padding:18px;white-space:normal}
@media print{.letter{border:none;padding:0}}
</style></head><body><div class="wrap">
<h1>%(title)s</h1>
<div class="letter">%(body)s</div>
</div></body></html>
""" % {
        "dir": direction,
        "title": html.escape(title or TEXT[lang]["title"]),
        "body": body,
    }


def write_letter(out_dir: str, result: AuditResult, restaurant: str, period: str,
                 lang: str = "en", app_label: str = "the delivery app",
                 address: str = "") -> Dict[str, str]:
    os.makedirs(out_dir, exist_ok=True)
    letter = build_letter(result, restaurant, period, lang, app_label, address)
    suffix = "-ar" if _lang(lang) == "ar" else ""
    txt_path = os.path.join(out_dir, "dispute-letter%s.txt" % suffix)
    html_path = os.path.join(out_dir, "dispute-letter%s.html" % suffix)
    with open(txt_path, "w", encoding="utf-8") as fh:
        fh.write(letter["subject"] + "\n\n" + letter["body"] + "\n")
    with open(html_path, "w", encoding="utf-8") as fh:
        fh.write(render_letter_html(letter, lang, "%s - %s" % (TEXT[_lang(lang)]["title"], period)))
    return {"text": txt_path, "html": html_path, "subject": letter["subject"],
            "body": letter["body"]}
