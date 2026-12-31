"""What to say on the phone.

Most owners call before they write anything, and on the phone the numbers have to
come out in the right order: the total, the three biggest items, the one question
that matters, and the date the objection has to be filed. This builds that
script from the same findings the report uses, so the call and the letter agree.
"""

from __future__ import annotations

import os
from typing import Dict, List

from .audit import AuditResult
from .audit_report import _lang, describe, kind_label
from .report import money

LINES = {
    "en": {
        "title": "Call script - %s statement - %s",
        "open": 'Open: "I am calling about our %s statement. We checked it against our orders and our agreement, and it leaves %s EGP that should have been paid to us."',
        "items": "Then, in this order:",
        "item": '  - "%s, %s EGP." %s',
        "ask": 'Ask: "Can you confirm in writing which of these you accept, and when the rest will be paid?"',
        "note": "Write down: who you spoke to, the time, any reference number, and what they promised.",
        "deadline": 'Close: "Under clause 5.4 our objection has to be filed by %s, so I need this in writing before then."',
        "deadline_passed": 'Close: "The objection window closed on %s. I am asking you to reopen the statement and correct it."',
        "no_deadline": "Add the statement date to the meta file to get the objection date in this line.",
        "clean": "Nothing to dispute this month. If you call anyway, ask them to confirm the statement is correct in writing.",
        "footer": "Keep the letter (dispute-letter.txt) next to this script: it is the written version of the same call.",
    },
    "ar": {
        "title": "سكريبت المكالمة - كشف %s - %s",
        "open": 'البداية: "أنا بتكلم بخصوص كشف %s. راجعناه على أوردراتنا وعلى تعاقدنا، وفيه %s جنيه المفروض تكون اتحولت لنا."',
        "items": "بعد كده بالترتيب:",
        "item": '  - "%s، %s جنيه." %s',
        "ask": 'اسأل: "تقدر تأكد لنا كتابةً أي بنود بتقبلوها، وإمتى هيتحول الباقي؟"',
        "note": "اكتب: كلمت مين، الساعة، رقم المتابعة لو فيه، ووعدوا بإيه.",
        "deadline": 'القفل: "حسب بند 5.4 الاعتراض لازم يتقدم قبل %s، فمحتاج ده كتابةً قبل التاريخ ده."',
        "deadline_passed": 'القفل: "مدة الاعتراض خلصت يوم %s. بطلب إعادة فتح الكشف وتصحيحه."',
        "no_deadline": "ضيف تاريخ الكشف في ملف الميتا عشان يظهر تاريخ الاعتراض في السطر ده.",
        "clean": "مفيش حاجة نعترض عليها الشهر ده. لو كلمتهم، اطلب تأكيد كتابي إن الكشف سليم.",
        "footer": "خلي الخطاب (dispute-letter.txt) جنب السكريبت: ده النسخة المكتوبة من نفس المكالمة.",
    },
}

SCRIPT_KINDS = (
    "payout_missing",
    "payout_partial",
    "gap_subset",
    "duplicate_order",
    "missing_order",
    "unexplained_deduction",
    "commission_overcharge",
    "refund_over_total",
    "psp_overcharge",
)


def build_call_script(result: AuditResult, restaurant: str, period: str,
                      lang: str = "en") -> str:
    lang = _lang(lang)
    L = LINES[lang]
    lines: List[str] = [L["title"] % (period, restaurant or "-"), ""]

    items = [f for f in result.sorted_findings()
             if f.kind in SCRIPT_KINDS and f.amount > 0]
    if not items:
        lines.append(L["clean"])
        lines.append("")
        lines.append(L["footer"])
        return "\n".join(lines)

    lines.append(L["open"] % (period, money(result.at_stake)))
    lines.append("")
    lines.append(L["items"])
    for finding in items[:3]:
        detail = describe(finding, lang)
        lines.append(L["item"] % (kind_label(finding.kind, lang), money(finding.amount), detail))
    lines.append("")
    lines.append(L["ask"])
    lines.append(L["note"])
    if result.deadline is not None:
        if result.days_left is not None and result.days_left < 0:
            lines.append(L["deadline_passed"] % result.deadline.isoformat())
        else:
            lines.append(L["deadline"] % result.deadline.isoformat())
    else:
        lines.append(L["no_deadline"])
    lines.append("")
    lines.append(L["footer"])
    return "\n".join(lines)


def write_call_script(out_dir: str, result: AuditResult, restaurant: str, period: str,
                      lang: str = "en") -> Dict[str, str]:
    os.makedirs(out_dir, exist_ok=True)
    name = "call-script-ar.txt" if _lang(lang) == "ar" else "call-script.txt"
    path = os.path.join(out_dir, name)
    script = build_call_script(result, restaurant, period, lang)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(script + "\n")
    return {"path": path, "text": script}
