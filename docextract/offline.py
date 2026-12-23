"""Offline engine: layout rules, no AI model.

Used when no API key is set or the API is unreachable. It reads labelled
fields and tables with a recognisable header. It cannot read prose; that is
what the Gemini engine is for.
"""

from __future__ import annotations

import re
from typing import Optional

from .parsing import DATE_RE, GSTIN_RE, date_readings, parse_number
from .schema import ExtractedDocument, LineItem, Party

ID = r"([A-Z0-9][A-Z0-9/_\-]*\d[A-Z0-9/_\-]*)"
NO = r"\s*(?:no\.?|number|num|#|id)\s*[:.#]?\s*"
AMOUNT_RE = re.compile(r"\(?-?\s?(?:rs\.?|inr|usd|eur|gbp|[₹$€£])?\s?-?\d[\d.,]*\)?", re.I)
END_AMOUNT_RE = re.compile(r"(-?\s?[₹$€£]?\s?-?\d[\d.,]*[.,]\d{2})\s*$")
SYMBOLS = {"₹": "INR", "€": "EUR", "£": "GBP", "$": "USD"}

HEADER_WORDS = {
    "sku": r"sku|item code|code|hsn(?:/sac)?|sac|part no\.?",
    "quantity": r"qty\.?|quantity|hours|hrs|units",
    "unit_price": r"unit price|unit cost|rate|price|each",
    "amount": r"amount|line total|total|value",
    "description": r"description|particulars|item|product|service",
    "index": r"s\.?\s?no\.?|sr\.?|#|sl\.?",
}
TOTAL_LABELS = [  # order matters: the first match wins
    ("subtotal", r"sub\s*-?total|net amount|taxable value"),
    ("discount", r"discount"),
    ("rounding", r"round(?:ing|ed)?\s*-?(?:off)?"),
    ("shipping", r"shipping|freight|delivery(?: charge)?s?|handling|postage"),
    ("tax", r"(?:sales\s*)?tax\b|vat|[csi]?gst"),
    ("total", r"(?:grand|order|invoice|net)?\s*total|amount (?:due|payable)|balance due"),
]
PAYMENT_RE = re.compile(r"\b(UPI|cash|credit card|debit card|card|visa|mastercard|NEFT|bank transfer|SEPA)\b", re.I)


def _cells(line: str) -> list[tuple[int, str]]:
    """Split a line into (column position, text) at gaps of 2+ spaces."""
    return [(m.start(), re.sub(r"\s+", " ", m.group())) for m in re.finditer(r"\S+(?: \S+)*", line)]


def _document_type(lines: list[str]) -> str:
    head = re.sub(r"\s+", " ", " ".join(lines[:12])).lower()
    text = re.sub(r"\s+", " ", " ".join(lines)).lower()
    if re.search(r"purchase order(?! ?(no|number|#))", head):
        return "purchase_order"
    if "receipt" in head:
        return "receipt"
    if "invoice" in head:
        return "invoice"
    if re.search(r"prices include|thank you|till ?\d|paid by|change due", text):
        return "receipt"
    return "unknown"


def _labelled(lines: list[str], label: str, value: str) -> Optional[str]:
    """Value to the right of a label, or in the same column one line below."""
    same = re.compile(rf"(?<![a-z])(?:{label})\s*[:.]?\s*{value}", re.I)
    alone = re.compile(rf"(?:{label})\s*:?", re.I)
    for i, line in enumerate(lines):
        if m := same.search(re.sub(r"(\S) {2,}", r"\1 ", line)):
            return m.group(m.lastindex)
        for x, cell in _cells(line):
            if alone.fullmatch(cell) and i + 1 < len(lines):
                for x2, below in _cells(lines[i + 1]):
                    if abs(x2 - x) <= 4 and (m := re.fullmatch(value, below, re.I)):
                        return m.group(1)
    return None


def _date(lines: list[str], label: str) -> tuple[Optional[str], Optional[str]]:
    raw = _labelled(lines, label, f"({DATE_RE.pattern})")
    if not raw:
        return None, None
    readings = date_readings(raw)
    return (readings[0].isoformat() if readings else None), raw


def _block(lines: list[str], label: str) -> list[str]:
    """Lines under a heading such as 'Bill To:', limited to its own column."""
    for i, line in enumerate(lines):
        for x, cell in _cells(line):
            if not (m := re.match(rf"(?:{label})\s*:?\s*", cell, re.I)):
                continue
            block = [cell[m.end():]] if cell[m.end():] else []
            for below in lines[i + 1:i + 5]:
                found = [t for x2, t in _cells(below) if abs(x2 - x) <= 3]
                if not found or _header(below):
                    break
                block.append(found[0])
            return block
    return []


def _party(block: list[str]) -> Party:
    if not block:
        return Party()
    text = " ".join(block)
    gstin = GSTIN_RE.search(text)
    vat = re.search(r"(?:VAT|TAX|EIN)\s*(?:ID|NO\.?|REG)\s*:?\s*([A-Z]{0,2}[\dA-Z\-]{8,})", text, re.I)
    address = [b for b in block[1:3] if re.search(r"\d", b) and "," in b and not re.search(r"gstin|vat id|tax id", b, re.I)]
    return Party(name=block[0], address=", ".join(address) or None,
                 tax_id=gstin.group() if gstin else vat.group(1) if vat else None)


def _header(line: str) -> dict[str, tuple[int, int]]:
    """Column spans if this line looks like a table header."""
    spans = {}
    for x, cell in _cells(line):
        for name, pattern in HEADER_WORDS.items():
            if name not in spans and re.fullmatch(pattern, cell, re.I):
                spans[name] = (x, x + len(cell))
                break
        else:
            # Narrow columns can be separated by one space: "S.No Description".
            m = re.fullmatch(rf"({HEADER_WORDS['index']}) ({HEADER_WORDS['description']})", cell, re.I)
            if m:
                spans["index"] = (x, x + len(m[1]))
                spans["description"] = (x + len(m[1]) + 1, x + len(cell))
    return spans if "description" in spans and "amount" in spans and len(spans) >= 3 else {}


def _table_row(line: str, header: dict) -> Optional[LineItem]:
    """Read numbers from the right, because amounts are right-aligned."""
    tokens = re.sub(r"(?<=[-₹$€£]) +(?=\d)", "", line).split()
    order = [n for n, _ in sorted(header.items(), key=lambda kv: kv[1])]
    values: dict[str, float] = {}
    for name in reversed(order):
        if name not in ("quantity", "unit_price", "amount") or not tokens:
            break
        if not AMOUNT_RE.fullmatch(tokens[-1]):
            break
        values[name] = parse_number(tokens.pop())
    if "amount" not in values:
        return None
    sku = None
    at = order.index("description")
    if "sku" in order and len(tokens) > 1:
        sku = tokens.pop(0) if order.index("sku") < at else tokens.pop()
    if "index" in order and tokens and re.fullmatch(r"\d+\.?", tokens[0]):
        tokens.pop(0)
    description = " ".join(tokens)
    return LineItem(description=description, sku=sku, **values) if description else None


def _receipt_row(line: str) -> Optional[LineItem]:
    m = END_AMOUNT_RE.search(line)
    if not m or not (name := line[:m.start()].strip()):
        return None
    amount = parse_number(m[1])
    if q := re.fullmatch(r"(\d+)\s*[x×]\s*(.+?)\s*@\s*([\d.,]+)", name, re.I):
        return LineItem(description=q[2], quantity=float(q[1]), unit_price=parse_number(q[3]), amount=amount)
    return LineItem(description=name, amount=amount)


def _total_label(line: str) -> Optional[str]:
    start = line.strip()
    for name, pattern in TOTAL_LABELS:
        if re.match(rf"(?:{pattern})", start, re.I):
            return name
    return None


def _currency(text: str) -> Optional[str]:
    if m := re.search(r"\b(INR|USD|EUR|GBP|AUD|CAD|SGD|AED|JPY|CHF)\b", text):
        return m[1]
    for symbol, code in SYMBOLS.items():
        if symbol in text:
            return code
    return "INR" if re.search(r"\brs\b|total\s*rs|gstin|\b[cs]gst", text, re.I) else None


def extract_offline(text: str) -> ExtractedDocument:
    lines = [line.rstrip() for line in text.splitlines() if line.strip()]
    doc = ExtractedDocument(document_type=_document_type(lines), currency=_currency(text))

    po_number = _labelled(lines, rf"(?:P\.?O\.?|purchase order|order){NO}", ID)
    own = {"invoice": "(?:tax )?invoice", "receipt": "receipt|bill"}.get(doc.document_type)
    if doc.document_type == "purchase_order":
        doc.document_number = po_number
    elif own:
        doc.document_number = _labelled(lines, rf"(?:{own}){NO}", ID)
        doc.reference_number = po_number

    doc.issue_date, doc.issue_date_raw = _date(
        lines, r"(?:invoice|order|receipt|bill|issue)\s*date|date of issue|(?<!due )(?<!delivery )date|dated")
    doc.due_date, doc.due_date_raw = _date(
        lines, r"(?:payment )?due(?: date)?|payment due|delivery date|deliver by")
    if not doc.issue_date_raw and doc.document_type == "receipt" and (m := DATE_RE.search(text)):
        readings = date_readings(m.group())
        doc.issue_date_raw = m.group()
        doc.issue_date = readings[0].isoformat() if readings else None

    # Letterhead: the left column at the top, without the document title.
    titles = r"(?:tax )?invoice|purchase\s+order|receipt"
    # Large print can leave a 2-space gap inside a name, so split only at 4+.
    letterhead = [c[0][1] for line in lines[:6] if (c := _cells(re.sub(r"(\S) {2,3}(?=\S)", r"\1 ", line)))
                  and not re.fullmatch(titles, c[0][1], re.I)
                  and not re.match(r"bill|billed|invoice|vendor", c[0][1], re.I)][:3]
    if doc.document_type == "purchase_order":
        doc.customer = _party(letterhead)
        doc.vendor = _party(_block(lines, r"(?:vendor|supplier|to)(?=:|$)"))
    else:
        doc.vendor = _party(letterhead)
        doc.customer = _party(_block(lines, r"bill(?:ed)? to|customer|sold to|buyer"))

    start = next((i for i, line in enumerate(lines) if _header(line)), None)
    header = _header(lines[start]) if start is not None else {}
    in_items = True
    for line in lines[(start + 1) if start is not None else 0:]:
        label = _total_label(line)
        amount = END_AMOUNT_RE.search(line)
        if label and amount:
            in_items = False
            value = parse_number(amount[1])
            if label == "tax":
                doc.tax = round((doc.tax or 0) + value, 2)
                if re.search(r"incl", line, re.I):
                    doc.tax_included = True
            elif label == "discount":
                doc.discount = abs(value)
            elif getattr(doc, label) is None:
                setattr(doc, label, value)
        elif in_items and re.search(r"\w", line):
            item = _table_row(line, header) if header else _receipt_row(line)
            if item:
                doc.line_items.append(item)
    if re.search(r"prices include", text, re.I):
        doc.tax_included = True
    if m := PAYMENT_RE.search(text):
        doc.payment_method = m[1]
    return doc
