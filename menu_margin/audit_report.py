"""Rendering the statement audit: a console summary, a CSV of findings, and one
HTML page an owner can read on a phone.

The person who pays for this reads Arabic faster than English, so every label
exists in both languages and the Arabic page is laid out right to left.
"""

from __future__ import annotations

import csv
import html
import os
from datetime import date
from typing import Dict, List, Mapping, Optional, Sequence

from .audit import AuditResult, Finding
from .report import CSS, money, pct

MAX_ROWS = 300

STATUS_LABELS = {
    "en": {
        "delivered": "delivered",
        "cancelled": "cancelled",
        "refunded": "refunded",
        "partial_refund": "partially refunded",
        "unknown": "no status",
    },
    "ar": {
        "delivered": "تم التسليم",
        "cancelled": "ملغي",
        "refunded": "مرتجع",
        "partial_refund": "مرتجع جزئي",
        "unknown": "بدون حالة",
    },
}

LABELS = {
    "en": {
        "title": "Delivery statement audit",
        "subtitle": "%s - %s",
        "generated": "generated",
        "at_stake": "Money to chase",
        "at_stake_sub": "EGP the app looks like it kept",
        "commission_delta": "Commission over the contract",
        "commission_delta_sub": "charged %s, contract gives %s",
        "orders_missing": "Orders with no line",
        "orders_missing_sub": "%d in your log, %d in the statement only",
        "deadline_card": "Objection deadline",
        "deadline_sub": "%s - %s business days left",
        "deadline_gone": "%s - closed %s business days ago",
        "no_deadline": "add the statement date to check this",
        "kind_title": "Where the money went missing",
        "kind_hint": "Each line is a group of orders the statement treated differently from your contract or your own log. Amounts are what the app appears to have kept, in EGP.",
        "kind_kind": "Problem",
        "kind_orders": "Orders",
        "kind_amount": "EGP",
        "find_title": "Every finding, worst first",
        "find_hint": "Order ids are as they appear in the statement, so you can search the app's portal for them. Rows past the first %d are in findings.csv." % MAX_ROWS,
        "find_severity": "Severity",
        "find_kind": "Problem",
        "find_order": "Order",
        "find_amount": "EGP",
        "find_detail": "What happened",
        "num_title": "The month in numbers",
        "num_hint": "Recomputed from the statement's own line items and your contract rate. The difference at the bottom is the part the statement does not explain.",
        "num_gross": "Bills charged to customers",
        "num_commission_charged": "Commission charged",
        "num_commission_expected": "Commission the contract allows",
        "num_psp": "Payment and bank fees",
        "num_refunds": "Refunds",
        "num_compensation": "Customer compensation",
        "num_other": "Other deductions",
        "num_net_stated": "Net the statement pays",
        "num_net_expected": "Net the contract implies",
        "num_difference": "Unexplained difference",
        "cal_title": "Dates that cost money if missed",
        "cal_statement": "Statement date",
        "cal_review": "Last day to object",
        "cal_payment": "Payment due",
        "cal_remitted": "Money received",
        "days_left": "%d business days left",
        "day_left": "1 business day left",
        "today": "today",
        "overdue": "%d business days late",
        "notes_title": "What this run could not check",
        "footer_title": "What this audit assumes",
        "footer": [
            "Commission is charged on the amount your contract names. Talabat's Egypt restaurant terms charge it on the Total Order Value, delivery fee included, and do not reduce it for a partial refund (clause 6.12).",
            "The statement arrives within five business days of month end and the report is deemed approved if you do not object within five business days of it (clause 5.4). The app then remits within ten business days of the tenth of the following month (clause 5.5).",
            "Egypt's weekend is Friday and Saturday, so business days here skip those two. Public holidays are not in the calendar unless you list them in the contract file.",
            "Commission rates are not published in Egypt; each restaurant's rate is in its own agreement. The rate used here is the one in your contract file.",
            "VAT is 14% on restaurant services (VAT law 67 of 2016). It only enters the arithmetic when your contract charges commission on the food value instead of the full bill.",
            "Every number in this report comes from the two files you supplied. Nothing was fetched from the app.",
        ],
        "sum_lines": "statement lines: %d   your log: %d orders   matched: %d",
        "sum_bills": "bills: %s   commission charged: %s   contract gives: %s",
        "sum_net": "net the statement pays: %s   net the contract implies: %s   unexplained: %s",
        "sum_due": "payment due: %s",
        "sum_bank": "bank credits matched: %s   statement says: %s   difference: %s   (%s match)",
        "sum_gap_subset": "the missing %s matches these orders exactly: %s",
        "sum_gap_pro": "the missing %s is spread over the month; biggest shares: %s",
        "sum_note": "note: %s",
        "gap_title": "Where the missing money belongs",
        "gap_subset": "The gap matches these orders exactly. Quote their ids in the dispute: the app's own numbers named them.",
        "gap_pro_rata": "No set of up to three orders adds up to the gap, so it is spread over the month in proportion to each order's net. This is an allocation, not evidence: use it to see which orders carry the weight, not as proof.",
        "gap_order": "Order",
        "gap_net": "Net",
        "gap_share": "Share of the gap",
        "severity": {"high": "HIGH", "medium": "MEDIUM", "low": "LOW"},
    },
    "ar": {
        "title": "تدقيق كشف حساب تطبيق الدليفري",
        "subtitle": "%s - %s",
        "generated": "اتعمل في",
        "at_stake": "فلوس محتاجة متابعة",
        "at_stake_sub": "جنيه التطبيق شكله خدهم",
        "commission_delta": "عمولة زيادة عن التعاقد",
        "commission_delta_sub": "اتخصم %s والمفروض %s",
        "orders_missing": "أوردرات من غير سطر",
        "orders_missing_sub": "%d في سجلك، و%d في الكشف بس",
        "deadline_card": "آخر يوم للاعتراض",
        "deadline_sub": "%s - باقي %s يوم عمل",
        "deadline_gone": "%s - عدّت من %s يوم عمل",
        "no_deadline": "ضيف تاريخ الكشف عشان نتحقق من ده",
        "kind_title": "الفلوس راحت فين",
        "kind_hint": "كل سطر مجموعة أوردرات الكشف عاملها بشكل مختلف عن تعاقدك أو عن سجلك. المبالغ بالجنيه وهي اللي التطبيق شكله خدها.",
        "kind_kind": "المشكلة",
        "kind_orders": "عدد الأوردرات",
        "kind_amount": "جنيه",
        "find_title": "كل الملاحظات، الأهم الأول",
        "find_hint": "أرقام الأوردرات زي ما هي في الكشف عشان تدور عليها في بوابة التطبيق. أي سطر بعد أول %d موجود في findings.csv." % MAX_ROWS,
        "find_severity": "الأهمية",
        "find_kind": "المشكلة",
        "find_order": "الأوردر",
        "find_amount": "جنيه",
        "find_detail": "إيه اللي حصل",
        "num_title": "الشهر بالأرقام",
        "num_hint": "محسوب من بنود الكشف نفسها ومن نسبة تعاقدك. الفرق في الآخر هو الجزء اللي الكشف مش مفسره.",
        "num_gross": "فواتير اتحصّلت من العملاء",
        "num_commission_charged": "عمولة اتخصمت",
        "num_commission_expected": "عمولة التعاقد بيسمح بيها",
        "num_psp": "رسوم دفع وبنك",
        "num_refunds": "مرتجعات",
        "num_compensation": "تعويضات عملاء",
        "num_other": "خصومات أخرى",
        "num_net_stated": "الصافي اللي الكشف بيدفعه",
        "num_net_expected": "الصافي اللي التعاقد بيقوله",
        "num_difference": "فرق مش مفسر",
        "cal_title": "تواريخ لو عدّت تخسر فلوس",
        "cal_statement": "تاريخ الكشف",
        "cal_review": "آخر يوم للاعتراض",
        "cal_payment": "تاريخ استحقاق التحويل",
        "cal_remitted": "الفلوس اللي وصلت",
        "days_left": "باقي %d يوم عمل",
        "day_left": "باقي يوم عمل واحد",
        "today": "النهارده",
        "overdue": "متأخر %d يوم عمل",
        "notes_title": "اللي التشغيل ده ما قدرش يتحقق منه",
        "footer_title": "التدقيق ده مبني على إيه",
        "footer": [
            "العمولة بتتحسب على المبلغ اللي في تعاقدك. شروط طلبات لمطاعم مصر بتحسبها على إجمالي قيمة الأوردر شامل رسوم التوصيل، وما بتنقصش بسبب مرتجع جزئي (بند 6.12).",
            "الكشف بييجي خلال خمسة أيام عمل من آخر الشهر، والكشف بيتعتبر مقبول لو ما اعترضتش خلال خمسة أيام عمل من تاريخه (بند 5.4). بعدها التطبيق بيحوّل خلال عشرة أيام عمل من يوم 10 الشهر اللي بعده (بند 5.5).",
            "الأجازة الأسبوعية في مصر الجمعة والسبت، فأيام العمل هنا بتتخطاهم. الأعياد الرسمية مش محسوبة إلا لو كتبتها في ملف التعاقد.",
            "نسب العمولة مش منشورة في مصر؛ كل مطعم نسبته في تعاقده. النسبة المستخدمة هنا هي اللي في ملف تعاقدك.",
            "ضريبة القيمة المضافة 14% على خدمات المطاعم (قانون 67 لسنة 2016). بتدخل الحساب بس لو تعاقدك بيحسب العمولة على قيمة الأكل مش على الفاتورة كلها.",
            "كل رقم في التقرير ده جاي من الملفين اللي أنت وفرتهم. مفيش حاجة اتجابت من التطبيق.",
        ],
        "sum_lines": "أسطر الكشف: %d   سجلك: %d أوردر   متطابق: %d",
        "sum_bills": "فواتير: %s   عمولة اتخصمت: %s   والتعاقد بيقول: %s",
        "sum_net": "الصافي اللي الكشف بيدفعه: %s   والصافي حسب التعاقد: %s   الفرق: %s",
        "sum_due": "التحويل مستحق: %s",
        "sum_bank": "التحويلات المطابقة: %s   والكشف بيقول: %s   الفرق: %s   (%s)",
        "sum_gap_subset": "الناقص %s مطابق للأوردرات دي بالظبط: %s",
        "sum_gap_pro": "الناقص %s متوزع على الشهر؛ أكبر الأنصبة: %s",
        "sum_note": "ملاحظة: %s",
        "gap_title": "الفلوس الناقصة تابعة لمين",
        "gap_subset": "النقص مطابق للأوردرات دي بالظبط. اذكر أرقامها في الاعتراض: حساب التطبيق نفسه هو اللي طلعها.",
        "gap_pro_rata": "مفيش لحد تلات أوردرات مجموعهم يساوي النقص، فاتوزع على الشهر بنسبة صافي كل أوردر. ده توزيع مش دليل: استخدمه تشوف مين شايل التقيل، مش كإثبات.",
        "gap_order": "الأوردر",
        "gap_net": "الصافي",
        "gap_share": "نصيبه من النقص",
        "severity": {"high": "خطير", "medium": "متوسط", "low": "بسيط"},
    },
}

KIND_LABELS = {
    "duplicate_order": ("Duplicate order", "أوردر متكرر"),
    "missing_order": ("Order missing from the statement", "أوردر مش في الكشف"),
    "unexplained_deduction": ("Deduction the statement does not explain", "خصم مش مفسر"),
    "commission_overcharge": ("Commission above the contract", "عمولة زيادة"),
    "payout_short": ("Remittance below the statement", "التحويل أقل من الكشف"),
    "refund_over_total": ("Refund larger than the bill", "مرتجع أكبر من الفاتورة"),
    "psp_overcharge": ("Payment fee above the contract", "رسوم دفع زيادة"),
    "unknown_order": ("Order not in your log", "أوردر مش عندك"),
    "status_mismatch": ("Status disagrees with your log", "الحالة مختلفة عن سجلك"),
    "payout_missing": (
        "no bank credit matches the {expected} the statement says it pays (looked from {start} to {end})",
        "مفيش تحويل بنكي مطابق لـ{expected} اللي الكشف بيقوله (بين {start} و{end})",
    ),
    "payout_partial": (
        "the credits add up to {charged}, the statement says {expected}",
        "التحويلات مجموعها {charged} والكشف بيقول {expected}",
    ),
    "payout_overpaid": (
        "the credits add up to {charged}, more than the statement's {expected}",
        "التحويلات مجموعها {charged} أكتر من {expected} اللي في الكشف",
    ),
    "credit_unmatched": (
        "a {amount} credit on {date} matches nothing in the statement",
        "تحويل {amount} يوم {date} مش مطابق لحاجة في الكشف",
    ),
    "gap_subset": (
        "the missing {gap} is exactly {orders}",
        "الناقص {gap} هو بالظبط الأوردر {orders}",
    ),
    "gap_pro_rata": (
        "no set of up to three orders adds up to the missing {gap}, so it is spread over {count} orders in proportion to their net; this is an allocation, not evidence",
        "مفيش لحد تلات أوردرات مجموعهم يساوي الناقص {gap}، فاتوزع على {count} أوردر بنسبة صافي كل واحد؛ ده توزيع مش دليل",
    ),
    "review_deadline_passed": ("Objection window closed", "مدة الاعتراض خلصت"),
    "payout_late": ("Remittance late", "التحويل اتأخر"),
    "negative_net": ("Negative net on an order", "صافي سالب على أوردر"),
    "commission_undercharge": ("Commission below the contract", "عمولة أقل من التعاقد"),
    "unexplained_credit": ("Credit the statement does not explain", "زيادة مش مفسرة"),
    "payout_missing": ("No matching bank credit", "مفيش تحويل بنكي مطابق"),
    "payout_partial": ("Bank credit short of the statement", "التحويل ناقص عن الكشف"),
    "payout_overpaid": ("Bank credit above the statement", "التحويل أكتر من الكشف"),
    "credit_unmatched": ("Bank credit with no statement line", "تحويل مش تابع لحاجة"),
    "gap_subset": ("Orders that explain the shortfall", "أوردرات بتفسر النقص"),
    "gap_pro_rata": ("Shortfall spread over the month", "النقص موزع على الشهر"),
}

DETAIL_TEMPLATES = {
    "commission_overcharge": (
        "commission {charged} on a {gross} order; the contract gives {expected}",
        "عمولة {charged} على أوردر بـ{gross}، والتعاقد بيقول {expected}",
    ),
    "commission_undercharge": (
        "commission {charged}, contract gives {expected} - the app may claw this back later",
        "عمولة {charged} والتعاقد بيقول {expected} - التطبيق ممكن يخصمها بعدين",
    ),
    "duplicate_order": (
        "the same order appears {times} times in the statement",
        "نفس الأوردر متكرر {times} مرات في الكشف",
    ),
    "missing_order": (
        "delivered and in your log, with no line in the statement (bill {gross})",
        "متسلم وفي سجلك، ومفيش له سطر في الكشف (فاتورة {gross})",
    ),
    "unexplained_deduction": (
        "the line items leave {expected}, the statement pays {charged}",
        "بنود الكشف بتطلع {expected}، والكشف بيدفع {charged}",
    ),
    "unexplained_credit": (
        "the line items leave {expected}, the statement pays {charged}",
        "بنود الكشف بتطلع {expected}، والكشف بيدفع {charged}",
    ),
    "psp_overcharge": (
        "payment fee {charged}, contract gives {expected}",
        "رسوم دفع {charged} والتعاقد بيقول {expected}",
    ),
    "refund_over_total": (
        "refund {refund} on a bill of {gross}",
        "مرتجع {refund} على فاتورة {gross}",
    ),
    "unknown_order": (
        "in the statement, not in your log (bill {gross})",
        "موجود في الكشف ومش في سجلك (فاتورة {gross})",
    ),
    "status_mismatch": (
        "statement says {statement}, your log says {log}",
        "الكشف بيقول {statement} وسجلك بيقول {log}",
    ),
    "negative_net": (
        "net {net} - this one comes out of your next payout",
        "الصافي {net} - ده بيتخصم من التحويل اللي بعده",
    ),
    "payout_short": (
        "the bank shows {charged}, the statement says {expected}",
        "البنك بيقول {charged} والكشف بيقول {expected}",
    ),
    "payout_late": (
        "remitted {remitted_on}, due {due}",
        "التحويل يوم {remitted_on} والمستحق {due}",
    ),
    "payout_missing": (
        "no bank credit matches the {expected} the statement says it pays (looked from {start} to {end})",
        "مفيش تحويل بنكي مطابق لـ{expected} اللي الكشف بيقوله (بين {start} و{end})",
    ),
    "payout_partial": (
        "the credits add up to {charged}, the statement says {expected}",
        "التحويلات مجموعها {charged} والكشف بيقول {expected}",
    ),
    "payout_overpaid": (
        "the credits add up to {charged}, more than the statement's {expected}",
        "التحويلات مجموعها {charged} أكتر من {expected} اللي في الكشف",
    ),
    "credit_unmatched": (
        "a {amount} credit on {date} matches nothing in the statement",
        "تحويل {amount} يوم {date} مش مطابق لحاجة في الكشف",
    ),
    "gap_subset": (
        "the missing {gap} is exactly {orders}",
        "الناقص {gap} هو بالظبط الأوردر {orders}",
    ),
    "gap_pro_rata": (
        "no set of up to three orders adds up to the missing {gap}, so it is spread over {count} orders in proportion to their net; this is an allocation, not evidence",
        "مفيش لحد تلات أوردرات مجموعهم يساوي الناقص {gap}، فاتوزع على {count} أوردر بنسبة صافي كل واحد؛ ده توزيع مش دليل",
    ),
    "review_deadline_passed": (
        "the deadline was {deadline}; under the terms the report is deemed approved",
        "المدة خلصت يوم {deadline}؛ حسب الشروط الكشف بيتعتبر مقبول",
    ),
}


def _lang(lang: str) -> str:
    return "ar" if lang == "ar" else "en"


def kind_label(kind: str, lang: str) -> str:
    pair = KIND_LABELS.get(kind)
    if not pair:
        return kind
    return pair[1] if _lang(lang) == "ar" else pair[0]


CANCELLED_TEMPLATE = (
    "commission {charged} on a {gross} order the statement marks {status}; "
    "nothing was delivered, so the contract gives 0.00",
    "عمولة {charged} على أوردر بـ{gross} والكشف بيقول إنه {status}؛ "
    "مفيش حاجة اتسلمت فالمفروض 0.00",
)


def describe(finding: Finding, lang: str) -> str:
    """One plain sentence about what happened on this order."""
    index = 1 if _lang(lang) == "ar" else 0
    template = DETAIL_TEMPLATES.get(finding.kind, ("{kind}", "{kind}"))[index]
    if (finding.kind == "commission_overcharge"
            and finding.params.get("status") in ("cancelled", "refunded", "partial_refund")):
        template = CANCELLED_TEMPLATE[index]
    values = dict(finding.params)
    values.setdefault("kind", kind_label(finding.kind, lang))
    for key in ("charged", "expected", "gross", "refund", "net", "commission", "gap"):
        if key in values and isinstance(values[key], (int, float)):
            values[key] = money(float(values[key]))
    for key in ("statement", "log", "status"):
        if key in values:
            values[key] = STATUS_LABELS[_lang(lang)].get(str(values[key]), str(values[key]))
    return template.format(**values)


def console_summary(result: AuditResult, lang: str = "en", restaurant: str = "",
                    period: str = "") -> str:
    L = LABELS[_lang(lang)]
    lines: List[str] = []
    head = L["title"]
    if restaurant:
        head += " - " + restaurant
    lines.append(head)
    if period:
        lines.append(period)
    lines.append("")
    t = result.totals
    lines.append(L["sum_lines"] % (result.statement_lines, result.orders_in_log, result.matched))
    lines.append(L["sum_bills"] % (
        money(t["gross"]), money(t["commission_charged"]), money(t["commission_expected"])))
    lines.append(L["sum_net"] % (
        money(t["net_stated"]), money(t["net_expected"]), money(t["difference"])))
    lines.append("")
    lines.append("%s: %s EGP" % (L["at_stake"], money(result.at_stake)))
    counts = result.count_by_kind()
    for kind, amount in sorted(result.by_kind().items(), key=lambda kv: -kv[1]):
        lines.append("  %s  %d  %s" % (kind_label(kind, lang), counts.get(kind, 0), money(amount)))
    if not result.by_kind():
        lines.append("  (nothing above tolerance)")
    if result.deadline:
        if result.days_left is not None and result.days_left < 0:
            lines.append("")
            lines.append(L["deadline_gone"] % (result.deadline.isoformat(), -result.days_left))
        else:
            lines.append("")
            lines.append(L["deadline_sub"] % (result.deadline.isoformat(), result.days_left))
        if result.payment_due:
            lines.append(L["sum_due"] % result.payment_due.isoformat())
    if result.payout is not None:
        lines.append(L["sum_bank"] % (
            money(result.payout.total), money(result.payout.expected),
            money(result.payout.difference), result.payout.method))
    if result.allocation is not None:
        if result.allocation.evidence:
            lines.append(L["sum_gap_subset"] % (
                money(result.allocation.gap), ", ".join(result.allocation.orders)))
        else:
            top = ", ".join("%s %s" % (o, money(s)) for o, _, s in result.allocation.top(3))
            lines.append(L["sum_gap_pro"] % (money(result.allocation.gap), top))
    for note in result.notes:
        lines.append(L["sum_note"] % note)
    return "\n".join(lines)


def write_findings_csv(out_dir: str, result: AuditResult, lang: str = "en") -> str:
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, "findings.csv")
    with open(path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(["severity", "kind", "order_id", "amount_egp", "detail", "statement_row"])
        for finding in result.sorted_findings():
            writer.writerow([
                finding.severity,
                finding.kind,
                finding.order_id,
                "%.2f" % finding.amount,
                describe(finding, lang),
                finding.row or "",
            ])
    return path


def _card(label: str, value: str, sub: str) -> str:
    return ('<div class="card"><div class="k">%s</div><div class="v">%s</div>'
            '<div class="s">%s</div></div>' % (html.escape(label), html.escape(value), html.escape(sub)))


def render_html(result: AuditResult, restaurant: str, period: str, lang: str = "en",
                generated_at: str = "", print_mode: bool = False) -> str:
    lang = _lang(lang)
    L = LABELS[lang]
    rtl = lang == "ar"
    t = result.totals
    counts = result.count_by_kind()

    commission_delta = t["commission_charged"] - t["commission_expected"]
    cards = [
        _card(L["at_stake"], money(result.at_stake) + " EGP", L["at_stake_sub"]),
        _card(L["commission_delta"], money(commission_delta) + " EGP",
              L["commission_delta_sub"] % (money(t["commission_charged"]), money(t["commission_expected"]))),
        _card(L["orders_missing"], "%d / %d" % (counts.get("missing_order", 0), counts.get("unknown_order", 0)),
              L["orders_missing_sub"] % (counts.get("missing_order", 0), counts.get("unknown_order", 0))),
    ]
    if result.deadline is not None:
        if result.days_left is not None and result.days_left < 0:
            sub = L["deadline_gone"] % (result.deadline.isoformat(), -result.days_left)
            cards.append(_card(L["deadline_card"], result.deadline.isoformat(), sub))
        else:
            sub = L["deadline_sub"] % (result.deadline.isoformat(), result.days_left)
            cards.append(_card(L["deadline_card"], result.deadline.isoformat(), sub))
    else:
        cards.append(_card(L["deadline_card"], "-", L["no_deadline"]))

    kind_rows = []
    for kind, amount in sorted(result.by_kind().items(), key=lambda kv: -kv[1]):
        kind_rows.append("<tr><td>%s</td><td>%d</td><td>%s</td></tr>" % (
            html.escape(kind_label(kind, lang)), counts.get(kind, 0), money(amount)))
    if not kind_rows:
        kind_rows.append('<tr><td colspan="3">%s</td></tr>' % html.escape(
            "Nothing above the tolerance." if lang == "en" else "مفيش حاجة فوق الحد المسموح."))

    finding_rows = []
    for finding in result.sorted_findings()[:MAX_ROWS]:
        finding_rows.append(
            '<tr><td><span class="tag %s">%s</span></td><td>%s</td><td dir="ltr">%s</td>'
            '<td class="%s">%s</td><td>%s</td></tr>' % (
                "loss" if finding.severity == "high" else ("thin" if finding.severity == "medium" else "ok"),
                html.escape(L["severity"].get(finding.severity, finding.severity)),
                html.escape(kind_label(finding.kind, lang)),
                html.escape(finding.order_id or "-"),
                "neg" if finding.amount > 0 else "",
                money(finding.amount),
                html.escape(describe(finding, lang)),
            ))
    if not finding_rows:
        finding_rows.append('<tr><td colspan="5">%s</td></tr>' % html.escape(
            "The statement matches the contract and your log." if lang == "en"
            else "الكشف مطابق للتعاقد ولسجلك."))

    number_rows = [
        (L["num_gross"], t["gross"]),
        (L["num_commission_charged"], t["commission_charged"]),
        (L["num_commission_expected"], t["commission_expected"]),
        (L["num_psp"], t["psp_charged"]),
        (L["num_refunds"], t["refunds"]),
        (L["num_compensation"], t["compensation"]),
        (L["num_other"], t["other_fees"]),
        (L["num_net_stated"], t["net_stated"]),
        (L["num_net_expected"], t["net_expected"]),
    ]
    num_html = "".join("<tr><td>%s</td><td>%s</td></tr>" % (html.escape(k), money(v)) for k, v in number_rows)
    num_html += ('<tr><td><strong>%s</strong></td><td class="%s"><strong>%s</strong></td></tr>'
                 % (html.escape(L["num_difference"]), "neg" if abs(t["difference"]) >= 1 else "",
                    money(t["difference"])))

    cal_rows = []
    if result.meta.statement_date:
        cal_rows.append((L["cal_statement"], result.meta.statement_date.isoformat(), ""))
    if result.deadline:
        if result.days_left is not None and result.days_left < 0:
            note = L["overdue"] % (-result.days_left)
        elif result.days_left == 1:
            note = L["day_left"]
        elif result.days_left == 0:
            note = L["today"]
        else:
            note = L["days_left"] % result.days_left
        cal_rows.append((L["cal_review"], result.deadline.isoformat(), note))
    if result.payment_due:
        cal_rows.append((L["cal_payment"], result.payment_due.isoformat(), ""))
    if result.meta.remitted_total is not None:
        cal_rows.append((L["cal_remitted"], money(result.meta.remitted_total) + " EGP",
                         result.meta.remitted_on.isoformat() if result.meta.remitted_on else ""))
    cal_html = "".join("<tr><td>%s</td><td>%s</td><td>%s</td></tr>" % (
        html.escape(a), html.escape(b), html.escape(c)) for a, b, c in cal_rows)
    cal_section = ""
    if cal_html:
        cal_section = ('<section><h2>%s</h2><table><thead><tr><th></th><th></th><th></th></tr></thead>'
                       '<tbody>%s</tbody></table></section>' % (html.escape(L["cal_title"]), cal_html))

    gap_section = ""
    if result.allocation is not None and result.allocation.shares:
        allocation = result.allocation
        if allocation.evidence:
            intro = L["gap_subset"]
            rows = allocation.shares
        else:
            intro = L["gap_pro_rata"]
            rows = allocation.top(15)
        gap_rows = "".join(
            '<tr><td dir="ltr">%s</td><td>%s</td><td>%s</td></tr>' % (
                html.escape(order_id), money(net), money(share))
            for order_id, net, share in rows)
        gap_section = (
            '<section><h2>%s</h2><p class="hint">%s</p>'
            '<table><thead><tr><th>%s</th><th>%s</th><th>%s</th></tr></thead>'
            '<tbody>%s</tbody></table></section>' % (
                html.escape(L["gap_title"]), html.escape(intro),
                html.escape(L["gap_order"]), html.escape(L["gap_net"]),
                html.escape(L["gap_share"]), gap_rows))

    notes_section = ""
    if result.notes:
        items = "".join("<li>%s</li>" % html.escape(n) for n in result.notes)
        notes_section = ('<section><h2>%s</h2><ul style="margin:0;padding-inline-start:18px">%s</ul></section>'
                         % (html.escape(L["notes_title"]), items))

    footer_items = "".join("<li>%s</li>" % html.escape(n) for n in L["footer"])
    direction = ' dir="rtl" lang="ar"' if rtl else ""

    print_css = ""
    if print_mode:
        print_css = """
@page{size:A4;margin:12mm}
body{background:#fff}
.wrap{padding:0;max-width:none}
section,.card,table{break-inside:avoid;page-break-inside:avoid}
section{box-shadow:none}
.cards{grid-template-columns:repeat(2,1fr)}
"""
    return """<!doctype html>
<html%(dir)s>
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>%(title)s</title>
<style>%(css)s
.tag.high,.tag.loss{color:#b42318;border-color:#f3b7b2;background:#fdf2f1}
table td:last-child,table th:last-child{white-space:normal;text-align:start;min-width:220px}
%(print_css)s
</style>
</head>
<body>
<div class="wrap">
<header>
<h1>%(title)s</h1>
<p>%(subtitle)s</p>
<p>%(generated)s %(when)s</p>
</header>
<div class="cards">%(cards)s</div>
<section>
<h2>%(kind_title)s</h2>
<p class="hint">%(kind_hint)s</p>
<table><thead><tr><th>%(kind_kind)s</th><th>%(kind_orders)s</th><th>%(kind_amount)s</th></tr></thead>
<tbody>%(kind_rows)s</tbody></table>
</section>
<section>
<h2>%(find_title)s</h2>
<p class="hint">%(find_hint)s</p>
<table><thead><tr><th>%(find_severity)s</th><th>%(find_kind)s</th><th>%(find_order)s</th><th>%(find_amount)s</th><th>%(find_detail)s</th></tr></thead>
<tbody>%(finding_rows)s</tbody></table>
</section>
<section>
<h2>%(num_title)s</h2>
<p class="hint">%(num_hint)s</p>
<table><tbody>%(num_html)s</tbody></table>
</section>
%(gap_section)s
%(cal_section)s
%(notes_section)s
<footer>
<h3 style="font-size:13px;margin:0 0 6px">%(footer_title)s</h3>
<ul>%(footer_items)s</ul>
</footer>
</div>
</body>
</html>
""" % {
        "dir": direction,
        "title": html.escape(L["title"]),
        "css": CSS,
        "print_css": print_css,
        "subtitle": html.escape(L["subtitle"] % (restaurant or "-", period or "-")),
        "generated": html.escape(L["generated"]),
        "when": html.escape(generated_at),
        "cards": "".join(cards),
        "kind_title": html.escape(L["kind_title"]),
        "kind_hint": html.escape(L["kind_hint"]),
        "kind_kind": html.escape(L["kind_kind"]),
        "kind_orders": html.escape(L["kind_orders"]),
        "kind_amount": html.escape(L["kind_amount"]),
        "kind_rows": "".join(kind_rows),
        "find_title": html.escape(L["find_title"]),
        "find_hint": html.escape(L["find_hint"]),
        "find_severity": html.escape(L["find_severity"]),
        "find_kind": html.escape(L["find_kind"]),
        "find_order": html.escape(L["find_order"]),
        "find_amount": html.escape(L["find_amount"]),
        "find_detail": html.escape(L["find_detail"]),
        "finding_rows": "".join(finding_rows),
        "num_title": html.escape(L["num_title"]),
        "num_hint": html.escape(L["num_hint"]),
        "num_html": num_html,
        "cal_section": cal_section,
        "gap_section": gap_section,
        "notes_section": notes_section,
        "footer_title": html.escape(L["footer_title"]),
        "footer_items": footer_items,
    }


def write_audit_report(out_dir: str, result: AuditResult, restaurant: str, period: str,
                       lang: str = "en", generated_at: str = "",
                       print_ready: bool = False) -> str:
    """Write the report. `print_ready` lays the same page out for A4, so the
    browser's Print to PDF gives a clean document without a PDF library."""
    os.makedirs(out_dir, exist_ok=True)
    base = "audit-report-ar" if _lang(lang) == "ar" else "audit-report"
    name = base + ("-print.html" if print_ready else ".html")
    path = os.path.join(out_dir, name)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(render_html(result, restaurant, period, lang, generated_at, print_ready))
    return path
