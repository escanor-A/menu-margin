"""Reading the delivery app's monthly statement and the restaurant's own order log.

Talabat's restaurant terms for Egypt (clause 5.4) say the app sends a Summary
Report within five business days of month end, and that the restaurant has five
business days from that date to object, after which the report and its invoice
are deemed approved. The report arrives as a CSV or Excel export from the partner
portal, and the columns differ between apps, branches and months, so this reader
takes a column map instead of assuming names.

Two files are read here:

statement.csv - the app's Summary Report: one row per order, with what the
                customer paid and what the app deducted.
orders.csv    - the restaurant's own log of the orders it actually cooked and
                handed over, from the POS or the branch sheet.

Nothing in this module talks to a network. It reads what the restaurant already
has.
"""

from __future__ import annotations

import csv
import json
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Dict, Iterable, List, Mapping, Optional, Sequence

DELIVERED = "delivered"
PARTIAL_REFUND = "partial_refund"
REFUNDED = "refunded"
CANCELLED = "cancelled"
UNKNOWN_STATUS = "unknown"

# Egyptian exports sometimes carry Arabic-Indic or Persian digits.
_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
_CURRENCY_JUNK = ("egp", "le", "ج.م", "جم", "جنيه", "£")
_NULLS = {"", "-", "--", "—", "n/a", "na", "none", "null"}

STATUS_ALIASES = {
    DELIVERED: ("delivered", "completed", "complete", "done", "successful", "success",
                "تم التسليم", "تم التوصيل", "مكتمل", "تم"),
    PARTIAL_REFUND: ("partial refund", "partial_refund", "partially refunded",
                     "partially cancelled", "مرتجع جزئي", "مرتجع جزئيا"),
    REFUNDED: ("refunded", "refund", "returned", "مرتجع", "تم الاسترجاع"),
    CANCELLED: ("cancelled", "canceled", "cancel", "rejected", "declined",
                "ملغي", "ملغى", "مرفوض", "تم الإلغاء"),
}

STATEMENT_ALIASES = {
    "order_id": ("order_id", "order id", "order number", "order_number", "order no",
                 "order ref", "id", "رقم الطلب", "كود الطلب"),
    "date": ("date", "order_date", "order date", "day", "delivery_date", "التاريخ", "تاريخ الطلب"),
    "status": ("status", "order_status", "order status", "state", "الحالة", "حالة الطلب"),
    "gross": ("gross", "total", "order_total", "order total", "total order value",
              "gross_total", "bill", "bill total", "customer_paid", "الإجمالي", "قيمة الطلب"),
    "food": ("food", "food_value", "food value", "items", "item_total", "subtotal",
             "قيمة الأكل", "قيمة الأصناف"),
    "delivery_fee": ("delivery_fee", "delivery fee", "delivery", "delivery_charge",
                     "رسوم التوصيل", "التوصيل"),
    "refund": ("refund", "refunds", "refund_amount", "partial_refund", "refunded_amount",
               "المرتجع", "مبلغ المرتجع"),
    "compensation": ("compensation", "customer_compensation", "comp", "penalty",
                     "التعويض", "تعويض العميل"),
    "commission": ("commission", "commission_amount", "app_commission", "talabat_commission",
                   "vendor_commission", "العمولة", "عمولة"),
    "psp_fee": ("psp_fee", "psp", "payment_fee", "payment fee", "bank_charges",
                "bank charges", "gateway_fee", "رسوم الدفع", "رسوم البنك"),
    "other_fees": ("other_fees", "other fees", "fees", "adjustments", "other",
                   "رسوم أخرى", "خصومات أخرى"),
    "net": ("net", "net_payout", "net payout", "payout", "amount_due", "net_amount",
            "payable", "الصافي", "صافي المستحق"),
}

ORDER_ALIASES = {
    "order_id": ("order_id", "order id", "order number", "order_number", "order no",
                 "id", "bill_no", "رقم الطلب", "كود الطلب"),
    "total": ("total", "order_total", "order total", "amount", "bill", "customer_paid",
              "gross", "الإجمالي", "قيمة الطلب", "المبلغ"),
    "status": ("status", "order_status", "order status", "state", "الحالة"),
    "date": ("date", "order_date", "order date", "day", "التاريخ"),
}


class StatementError(ValueError):
    """A statement or order file cannot be read as it stands."""


@dataclass(frozen=True)
class StatementLine:
    """One order as the app reports it."""

    order_id: str
    gross: float
    commission: float
    net_stated: Optional[float] = None
    status: str = UNKNOWN_STATUS
    date: Optional[date] = None
    food: Optional[float] = None
    delivery_fee: float = 0.0
    refund: float = 0.0
    compensation: float = 0.0
    psp_fee: float = 0.0
    other_fees: float = 0.0
    row: int = 0

    @property
    def net(self) -> float:
        """The net the app states, or the net its own line items imply."""
        if self.net_stated is not None:
            return self.net_stated
        return (self.gross - self.commission - self.psp_fee - self.other_fees
                - self.refund - self.compensation - self.delivery_fee)

    @property
    def deductions(self) -> float:
        return (self.commission + self.psp_fee + self.other_fees
                + self.refund + self.compensation)


@dataclass(frozen=True)
class OrderLine:
    """One order as the restaurant's own log reports it."""

    order_id: str
    total: float
    status: str = UNKNOWN_STATUS
    date: Optional[date] = None
    row: int = 0


def _reader(path: str):
    """Open a CSV the way Excel in Egypt usually saves it: sometimes a comma,
    sometimes a semicolon. Sniff the header instead of guessing."""
    with open(path, newline="", encoding="utf-8-sig") as fh:
        sample = fh.read(4096)
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    fh = open(path, newline="", encoding="utf-8-sig")
    return fh, csv.DictReader(fh, dialect=dialect)


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", str(text).replace("\u00a0", " ")).strip().lower()


def parse_amount(raw: object, field: str, where: str) -> Optional[float]:
    """Read a money cell. Handles thousands commas, currency words, brackets for
    negatives and Arabic-Indic digits."""
    if raw is None:
        return None
    text = str(raw).translate(_DIGITS).strip()
    if _clean(text) in _NULLS:
        return None
    negative = text.startswith("(") and text.endswith(")")
    text = text.strip("()")
    lowered = text.lower()
    for junk in _CURRENCY_JUNK:
        lowered = lowered.replace(junk, "")
    lowered = lowered.replace(",", "").replace("%", "").replace(" ", "")
    if lowered in _NULLS:
        return None
    try:
        value = float(lowered)
    except ValueError:
        raise StatementError(
            "%s: %s has %r where a number was expected" % (where, field, str(raw))
        ) from None
    return -value if negative else value


def parse_date(raw: object, where: str) -> Optional[date]:
    """Read a date cell. Day comes before month, as it is written in Egypt."""
    if raw is None:
        return None
    text = str(raw).translate(_DIGITS).strip()
    if _clean(text) in _NULLS:
        return None
    text = text.split(" ")[0].split("T")[0]
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%Y/%m/%d", "%d/%m/%y", "%d.%m.%Y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise StatementError("%s: %r is not a date this reader understands" % (where, str(raw)))


def normalise_status(raw: object) -> str:
    text = _clean(raw or "")
    if not text:
        return UNKNOWN_STATUS
    for status, aliases in STATUS_ALIASES.items():
        for alias in aliases:
            if text == _clean(alias):
                return status
    for status, aliases in STATUS_ALIASES.items():
        for alias in aliases:
            if len(_clean(alias)) > 3 and _clean(alias) in text:
                return status
    return UNKNOWN_STATUS


def load_mapping(path: str) -> Dict[str, str]:
    """Read a column map: {"gross": "Order Total (EGP)", ...}."""
    with open(path, encoding="utf-8-sig") as fh:
        raw = json.load(fh)
    if not isinstance(raw, dict):
        raise StatementError("column map %s must be a JSON object" % path)
    return {str(k): str(v) for k, v in raw.items()}


def _resolve(fields: Sequence[str], canonical: str, aliases: Mapping[str, Sequence[str]],
             mapping: Mapping[str, str], required: bool, where: str) -> Optional[str]:
    if canonical in mapping:
        wanted = _clean(mapping[canonical])
        for name in fields:
            if _clean(name) == wanted:
                return name
        raise StatementError(
            "%s: the column map points %s at %r, but the file has: %s"
            % (where, canonical, mapping[canonical], ", ".join(fields))
        )
    for name in fields:
        if _clean(name) == _clean(canonical):
            return name
    for name in fields:
        if _clean(name) in {_clean(a) for a in aliases.get(canonical, ())}:
            return name
    if required:
        raise StatementError(
            "%s: cannot find a column for %s (looked for %s). Use --map to name your columns."
            % (where, canonical, ", ".join(aliases.get(canonical, (canonical,))))
        )
    return None


def _cell(row: Mapping[str, str], column: Optional[str]) -> object:
    if column is None:
        return None
    return row.get(column)


def load_statement(path: str, mapping: Optional[Mapping[str, str]] = None) -> List[StatementLine]:
    mapping = mapping or {}
    lines: List[StatementLine] = []
    fh, reader = _reader(path)
    with fh:
        fields = list(reader.fieldnames or [])
        if not fields:
            raise StatementError("%s looks empty" % path)
        cols = {
            key: _resolve(fields, key, STATEMENT_ALIASES, mapping,
                          required=key in ("order_id", "gross", "commission"), where=path)
            for key in STATEMENT_ALIASES
        }
        for number, row in enumerate(reader, start=2):
            order_id = str(_cell(row, cols["order_id"]) or "").strip()
            if not order_id:
                continue
            where = "%s row %d" % (path, number)
            gross = parse_amount(_cell(row, cols["gross"]), "gross", where)
            commission = parse_amount(_cell(row, cols["commission"]), "commission", where)
            if gross is None or commission is None:
                raise StatementError("%s: gross and commission are required on every row" % where)
            if gross < 0:
                raise StatementError("%s: gross cannot be negative" % where)
            lines.append(
                StatementLine(
                    order_id=order_id,
                    gross=gross,
                    commission=commission,
                    net_stated=parse_amount(_cell(row, cols["net"]), "net", where),
                    status=normalise_status(_cell(row, cols["status"])),
                    date=parse_date(_cell(row, cols["date"]), where),
                    food=parse_amount(_cell(row, cols["food"]), "food", where),
                    delivery_fee=parse_amount(_cell(row, cols["delivery_fee"]), "delivery_fee", where) or 0.0,
                    refund=parse_amount(_cell(row, cols["refund"]), "refund", where) or 0.0,
                    compensation=parse_amount(_cell(row, cols["compensation"]), "compensation", where) or 0.0,
                    psp_fee=parse_amount(_cell(row, cols["psp_fee"]), "psp_fee", where) or 0.0,
                    other_fees=parse_amount(_cell(row, cols["other_fees"]), "other_fees", where) or 0.0,
                    row=number,
                )
            )
    if not lines:
        raise StatementError("%s has no order rows" % path)
    return lines


def load_orders(path: str, mapping: Optional[Mapping[str, str]] = None,
                item_level: bool = False) -> Dict[str, OrderLine]:
    """Read the restaurant's own order log, keyed by order id.

    A log exported one row per order is read as it is. A log exported one row per
    item repeats the order id, so `item_level=True` adds those rows up into the
    order total instead of keeping the first one."""
    mapping = mapping or {}
    orders: Dict[str, OrderLine] = {}
    fh, reader = _reader(path)
    with fh:
        fields = list(reader.fieldnames or [])
        if not fields:
            raise StatementError("%s looks empty" % path)
        cols = {
            key: _resolve(fields, key, ORDER_ALIASES, mapping,
                          required=key in ("order_id", "total"), where=path)
            for key in ORDER_ALIASES
        }
        for number, row in enumerate(reader, start=2):
            order_id = str(_cell(row, cols["order_id"]) or "").strip()
            if not order_id:
                continue
            where = "%s row %d" % (path, number)
            total = parse_amount(_cell(row, cols["total"]), "total", where)
            if total is None:
                raise StatementError("%s: total is required on every row" % where)
            if order_id in orders:
                if not item_level:
                    continue
                previous = orders[order_id]
                orders[order_id] = OrderLine(
                    order_id=order_id,
                    total=previous.total + total,
                    status=previous.status,
                    date=previous.date,
                    row=previous.row,
                )
                continue
            orders[order_id] = OrderLine(
                order_id=order_id,
                total=total,
                status=normalise_status(_cell(row, cols["status"])),
                date=parse_date(_cell(row, cols["date"]), where),
                row=number,
            )
    if not orders:
        raise StatementError("%s has no orders" % path)
    return orders


@dataclass(frozen=True)
class StatementMeta:
    """What the statement itself says: when it arrived, and what was remitted."""

    statement_date: Optional[date] = None
    period: str = ""
    remitted_total: Optional[float] = None
    remitted_on: Optional[date] = None
    note: str = ""

    @classmethod
    def from_json(cls, path: str) -> "StatementMeta":
        with open(path, encoding="utf-8-sig") as fh:
            raw = json.load(fh)
        if not isinstance(raw, dict):
            raise StatementError("statement meta %s must be a JSON object" % path)
        return cls(
            statement_date=parse_date(raw.get("statement_date"), path),
            period=str(raw.get("period") or ""),
            remitted_total=parse_amount(raw.get("remitted_total"), "remitted_total", path),
            remitted_on=parse_date(raw.get("remitted_on"), path),
            note=str(raw.get("note") or ""),
        )
