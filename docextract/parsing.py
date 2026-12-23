"""Turning printed numbers, dates and IDs into typed values."""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import Optional

NUMBER_RE = re.compile(r"\d+(?:[.,]\d+)*")

MONTHS = "jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec"
DATE_RE = re.compile(
    rf"\b(?:\d{{4}}[-/.]\d{{1,2}}[-/.]\d{{1,2}}"
    rf"|\d{{1,2}}[-/.]\d{{1,2}}[-/.]\d{{2,4}}"
    rf"|\d{{1,2}}(?:st|nd|rd|th)?[-\s]*(?:{MONTHS})[a-z]*\.?,?[-\s]*\d{{2,4}}"
    rf"|(?:{MONTHS})[a-z]*\.?\s*\d{{1,2}}(?:st|nd|rd|th)?,?\s*\d{{4}})\b",
    re.IGNORECASE,
)


def parse_number(text: str) -> Optional[float]:
    """Parse '1,234.56', '1.234,56', '1,23,456.00' or '(45.00)'."""
    s = re.sub(r"[^\d.,()\-]", "", text or "")
    negative = "-" in s or (s.startswith("(") and s.endswith(")"))
    s = s.strip("()-.,").replace("-", "")
    if not re.search(r"\d", s):
        return None
    last_dot, last_comma = s.rfind("."), s.rfind(",")
    if last_dot >= 0 and last_comma >= 0:
        decimal = "." if last_dot > last_comma else ","
        s = s.replace("," if decimal == "." else ".", "").replace(decimal, ".")
    elif last_comma >= 0:
        # A lone comma is a decimal mark only when 1-2 digits follow it.
        s = s.replace(",", "." if len(s) - last_comma <= 3 and s.count(",") == 1 else "")
    elif s.count(".") > 1:
        s = s.replace(".", "")
    try:
        value = float(s)
    except ValueError:
        return None
    return -value if negative else value


def _year(y: int) -> int:
    return y + 2000 if y < 100 else y


def date_readings(raw: str) -> list[date]:
    """Every calendar date `raw` could mean, day-first reading first.

    '03/04/2025' gives two readings, '25/04/2025' one, '31/02/2025' none.
    """
    text = re.sub(r"(?<=\d)(st|nd|rd|th)\b", "", (raw or "").strip(), flags=re.IGNORECASE)
    candidates: list[tuple[int, int, int]] = []
    if m := re.fullmatch(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", text):
        candidates = [(int(m[1]), int(m[2]), int(m[3]))]
    elif m := re.fullmatch(r"(\d{1,2})[-/.](\d{1,2})[-/.](\d{4}|\d{2})", text):
        a, b, y = int(m[1]), int(m[2]), _year(int(m[3]))
        # Dotted dates (03.04.2025) are day-first by convention.
        candidates = [(y, b, a)] if "." in text else [(y, b, a), (y, a, b)]
    else:
        day = year = month = None
        if m := re.match(rf"(\d{{1,2}})[-\s]*({MONTHS})[a-z]*\.?,?[-\s]*(\d{{4}}|\d{{2}})$", text, re.I):
            day, month, year = int(m[1]), m[2], _year(int(m[3]))
        elif m := re.match(rf"({MONTHS})[a-z]*\.?\s*(\d{{1,2}}),?\s*(\d{{4}})$", text, re.I):
            month, day, year = m[1], int(m[2]), int(m[3])
        if month:
            candidates = [(year, datetime.strptime(month[:3].title(), "%b").month, day)]
    out: list[date] = []
    for y, mo, d in candidates:
        try:
            value = date(y, mo, d)
        except ValueError:
            continue
        if value not in out:
            out.append(value)
    return out


_B36 = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
GSTIN_RE = re.compile(r"\b\d{2}[A-Z]{5}\d{4}[A-Z][A-Z\d]Z[A-Z\d]\b")


def gstin_check_digit(first14: str) -> str:
    """Check digit of an Indian GST number (base-36 weighted sum)."""
    total = 0
    for i, ch in enumerate(first14):
        product = _B36.index(ch) * (2 if i % 2 else 1)
        total += product // 36 + product % 36
    return _B36[(36 - total % 36) % 36]


def gstin_is_valid(gstin: str) -> bool:
    return bool(GSTIN_RE.fullmatch(gstin)) and gstin_check_digit(gstin[:14]) == gstin[14]
