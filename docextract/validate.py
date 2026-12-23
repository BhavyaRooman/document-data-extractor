"""Deterministic sanity checks.

No AI is used here. The model proposes values; this module decides whether
they are believable. A check that lacks its inputs is left out of the report
rather than reported as passed.
"""

from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Optional

from .parsing import GSTIN_RE, NUMBER_RE, date_readings, gstin_is_valid, parse_number
from .schema import Check, ExtractedDocument, ValidationReport

CURRENCIES = set(
    "AED ARS AUD BDT BGN BHD BRL CAD CHF CLP CNY COP CZK DKK EGP EUR GBP HKD HUF IDR ILS "
    "INR ISK JPY KES KRW KWD LKR MAD MXN MYR NGN NOK NPR NZD OMR PEN PHP PKR PLN QAR RON "
    "RSD SAR SEK SGD THB TRY TWD UAH USD UYU VND ZAR".split()
)
MONEY_FIELDS = ("subtotal", "discount", "tax", "shipping", "total")


def _money(x: float) -> str:
    return f"{x:,.2f}"


def _line_tolerance(quantity: float, unit_price: float) -> float:
    """Allow for a unit price that was rounded to 2 decimals before printing.

    Capped at 0.5% of the line, so large quantities cannot hide real errors.
    """
    return max(0.011, min(abs(quantity) * 0.005, abs(quantity * unit_price) * 0.005))


class _Checks(list):
    def add(self, id: str, label: str, status: str, message: str, *fields: str) -> None:
        self.append(Check(id=id, label=label, status=status, message=message, fields=list(fields)))


def _required(doc: ExtractedDocument, out: _Checks) -> None:
    missing = []
    if not doc.vendor.name:
        missing.append("vendor.name")
    if not doc.issue_date:
        missing.append("issue_date")
    if doc.total is None:
        missing.append("total")
    if not doc.line_items:
        missing.append("line_items")
    # Small receipts often have no number, so it is not required for them.
    if doc.document_type != "receipt" and not doc.document_number:
        missing.append("document_number")
    if missing:
        out.add("required_fields", "Required fields present", "fail",
                "Missing: " + ", ".join(missing), *missing)
    else:
        out.add("required_fields", "Required fields present", "pass", "All required fields found")
    if doc.document_type == "unknown":
        out.add("document_type", "Document type recognised", "warn",
                "Could not tell if this is an invoice, receipt or purchase order", "document_type")


def _line_math(doc: ExtractedDocument, out: _Checks) -> None:
    bad, fields, tested = [], [], 0
    for i, item in enumerate(doc.line_items):
        if None in (item.quantity, item.unit_price, item.amount):
            continue
        tested += 1
        expected = item.quantity * item.unit_price
        if abs(expected - item.amount) > _line_tolerance(item.quantity, item.unit_price):
            bad.append(f"line {i + 1}: {item.quantity:g} × {_money(item.unit_price)} = "
                       f"{_money(expected)}, printed {_money(item.amount)}")
            fields.append(f"line_items.{i}.amount")
    if bad:
        out.add("line_math", "Quantity × price = line amount", "fail", "; ".join(bad), *fields)
    elif tested:
        out.add("line_math", "Quantity × price = line amount", "pass",
                f"{tested} of {len(doc.line_items)} lines checked and correct")
    no_amount = [i for i, item in enumerate(doc.line_items) if item.amount is None]
    if no_amount:
        out.add("line_amounts", "Every line has an amount", "warn",
                "No amount on line " + ", ".join(str(i + 1) for i in no_amount),
                *[f"line_items.{i}.amount" for i in no_amount])


def _sums(doc: ExtractedDocument, out: _Checks) -> None:
    amounts = [i.amount for i in doc.line_items]
    lines_sum = sum(amounts) if amounts and None not in amounts else None

    if lines_sum is not None and doc.subtotal is not None:
        tolerance = 0.01 * len(amounts) + 0.001
        ok = abs(lines_sum - doc.subtotal) <= tolerance
        # Some receipts print a pre-tax subtotal under tax-inclusive prices.
        if not ok and doc.tax_included and doc.tax is not None:
            ok = abs(lines_sum - doc.tax - doc.subtotal) <= tolerance
        out.add("subtotal", "Line items sum to subtotal", "pass" if ok else "fail",
                f"Lines sum to {_money(lines_sum)}, subtotal is {_money(doc.subtotal)}"
                + ("" if ok else f" (off by {_money(doc.subtotal - lines_sum)})"),
                *([] if ok else ["subtotal", "line_items"]))

    # With tax-inclusive prices the line sum is the safer base.
    base = lines_sum if doc.tax_included and lines_sum is not None else doc.subtotal
    if base is None:
        base = lines_sum
    if base is not None and doc.total is not None:
        tax = 0 if doc.tax_included else (doc.tax or 0)
        expected = base - (doc.discount or 0) + tax + (doc.shipping or 0) + (doc.rounding or 0)
        ok = abs(expected - doc.total) <= 0.021
        parts = [_money(base)]
        for sign, value, name in (("−", doc.discount, "discount"), ("+", tax, "tax"),
                                  ("+", doc.shipping, "shipping"), ("+", doc.rounding, "rounding")):
            if value:
                parts.append(f"{sign} {_money(value)} {name}")
        out.add("total", "Amounts add up to the total", "pass" if ok else "fail",
                f"{' '.join(parts)} = {_money(expected)}, total is {_money(doc.total)}"
                + ("" if ok else f" (off by {_money(doc.total - expected)})"),
                *([] if ok else ["total"]))

    negative = [f for f in MONEY_FIELDS if (getattr(doc, f) or 0) < 0]
    if negative:
        out.add("negative", "No negative totals", "warn",
                "Negative: " + ", ".join(negative) + ". Expected only on credit notes", *negative)
    if doc.tax and doc.total and doc.tax > doc.total * 0.5:
        out.add("tax_ratio", "Tax is a believable share", "warn",
                f"Tax {_money(doc.tax)} is more than half of the total", "tax")


def _one_date(doc: ExtractedDocument, field: str, label: str, out: _Checks) -> Optional[date]:
    value, raw = getattr(doc, field), getattr(doc, field + "_raw")
    if not value:
        if raw:
            out.add(field, f"{label} is a real date", "fail",
                    f"'{raw}' is not a valid calendar date", field)
        return None
    try:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
            raise ValueError
        parsed = date.fromisoformat(value)
    except ValueError:
        out.add(field, f"{label} is a real date", "fail",
                f"'{value}' is not a valid YYYY-MM-DD date", field)
        return None
    readings = date_readings(raw) if raw else []
    if readings and parsed not in readings:
        out.add(field, f"{label} is a real date", "fail",
                f"Printed '{raw}' does not mean {value}", field)
    elif len(readings) > 1:
        out.add(field, f"{label} is a real date", "warn",
                f"'{raw}' is ambiguous: {' or '.join(d.isoformat() for d in readings)}. "
                f"Read as {value}", field)
    else:
        out.add(field, f"{label} is a real date", "pass", value)
    return parsed


def _dates(doc: ExtractedDocument, out: _Checks, today: date) -> None:
    issued = _one_date(doc, "issue_date", "Issue date", out)
    due = _one_date(doc, "due_date", "Due date", out)
    if issued and not date(2000, 1, 1) <= issued <= today + timedelta(days=1):
        out.add("issue_date_range", "Issue date is plausible", "warn",
                f"{issued} is " + ("in the future" if issued > today else "before 2000"),
                "issue_date")
    if issued and due:
        ok = due >= issued
        out.add("date_order", "Due date is not before issue date", "pass" if ok else "fail",
                f"Issued {issued}, due {due}", *([] if ok else ["due_date"]))


def _codes(doc: ExtractedDocument, out: _Checks) -> None:
    if not doc.currency:
        out.add("currency", "Currency is an ISO code", "warn", "No currency found", "currency")
    else:
        ok = doc.currency in CURRENCIES
        out.add("currency", "Currency is an ISO code", "pass" if ok else "warn",
                doc.currency if ok else f"'{doc.currency}' is not a known ISO 4217 code",
                *([] if ok else ["currency"]))
    for who in ("vendor", "customer"):
        tax_id = (getattr(doc, who).tax_id or "").replace(" ", "").upper()
        # Only GSTINs carry a check digit that we can verify offline.
        if GSTIN_RE.fullmatch(tax_id):
            ok = gstin_is_valid(tax_id)
            out.add(f"{who}_gstin", f"{who.title()} GSTIN check digit", "pass" if ok else "fail",
                    tax_id if ok else f"{tax_id} has a wrong check digit, likely misread",
                    *([] if ok else [f"{who}.tax_id"]))


def _duplicates(doc: ExtractedDocument, out: _Checks) -> None:
    seen, repeated = {}, []
    for i, item in enumerate(doc.line_items):
        key = (item.description.strip().lower(), item.sku, item.quantity, item.amount)
        if key in seen:
            repeated.append((seen[key], i))
        else:
            seen[key] = i
    if repeated:
        out.add("duplicates", "No repeated line items", "warn",
                "; ".join(f"line {b + 1} repeats line {a + 1}" for a, b in repeated),
                *[f"line_items.{b}.description" for _, b in repeated])


def _grounding(doc: ExtractedDocument, source_text: str, out: _Checks) -> None:
    """Do the extracted values really appear in the document?

    This catches invented values. It only warns, because the source text of an
    image comes from OCR, which makes its own mistakes.
    """
    if not source_text.strip():
        return
    numbers = {round(abs(n), 2) for m in NUMBER_RE.finditer(source_text)
               if (n := parse_number(m.group())) is not None}
    squashed = re.sub(r"[\W_]", "", source_text).lower()
    not_found, tested = [], 0
    values = [("total", doc.total), ("subtotal", doc.subtotal)] + [
        (f"line_items.{i}.amount", item.amount) for i, item in enumerate(doc.line_items)]
    for field, value in values:
        if value is not None:
            tested += 1
            if round(abs(value), 2) not in numbers:
                not_found.append(field)
    for field in ("document_number", "reference_number"):
        if value := getattr(doc, field):
            tested += 1
            if re.sub(r"[\W_]", "", value).lower() not in squashed:
                not_found.append(field)
    if not tested:
        return
    if not_found:
        out.add("grounding", "Values appear in the document", "warn",
                "Not found in the document text: " + ", ".join(not_found), *not_found)
    else:
        out.add("grounding", "Values appear in the document", "pass",
                f"{tested} amounts and IDs traced back to the source text")


def validate(doc: ExtractedDocument, source_text: str = "",
             today: Optional[date] = None) -> ValidationReport:
    out = _Checks()
    _required(doc, out)
    _line_math(doc, out)
    _sums(doc, out)
    _dates(doc, out, today or date.today())
    _codes(doc, out)
    _duplicates(doc, out)
    _grounding(doc, source_text, out)
    failures = sum(c.status == "fail" for c in out)
    warnings = sum(c.status == "warn" for c in out)
    return ValidationReport(
        status="invalid" if failures else "needs_review" if warnings else "valid",
        passed=len(out) - failures - warnings, warnings=warnings, failures=failures,
        checks=list(out),
    )
