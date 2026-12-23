from datetime import date

import pytest

from docextract.parsing import date_readings, gstin_check_digit, gstin_is_valid, parse_number
from docextract.schema import ExtractedDocument
from docextract.validate import validate

TODAY = date(2026, 1, 31)


def make(**changes):
    data = dict(
        document_type="invoice", document_number="INV-1", issue_date="2025-11-20",
        issue_date_raw="20 Nov 2025", due_date="2025-12-20", vendor={"name": "Acme"},
        currency="USD", subtotal=30.0, tax=3.0, total=33.0,
        line_items=[
            {"description": "A", "quantity": 2, "unit_price": 5, "amount": 10},
            {"description": "B", "quantity": 1, "unit_price": 20, "amount": 20},
        ],
    )
    return ExtractedDocument.model_validate(data | changes)


def status(doc, check_id, text=""):
    checks = {c.id: c.status for c in validate(doc, text, TODAY).checks}
    return checks.get(check_id)


def test_clean_document_is_valid():
    report = validate(make(), "INV-1 10.00 20.00 30.00 33.00", TODAY)
    assert report.status == "valid", report.checks


@pytest.mark.parametrize("changes,check_id,expected", [
    ({"total": 35.0}, "total", "fail"),
    ({"subtotal": 31.0}, "subtotal", "fail"),
    ({"discount": 3.0, "total": 30.0}, "total", "pass"),
    ({"tax_included": True, "total": 30.0}, "total", "pass"),
    ({"due_date": "2025-11-01"}, "date_order", "fail"),
    ({"issue_date": "2025-02-30", "issue_date_raw": None}, "issue_date", "fail"),
    ({"issue_date": None, "issue_date_raw": "31/02/2025"}, "issue_date", "fail"),
    ({"issue_date": "2025-04-03", "issue_date_raw": "03/04/2025"}, "issue_date", "warn"),
    ({"issue_date": "2025-11-21"}, "issue_date", "fail"),
    ({"issue_date": "2030-01-01", "issue_date_raw": None}, "issue_date_range", "warn"),
    ({"vendor": {}}, "required_fields", "fail"),
    ({"currency": "RUPEES"}, "currency", "warn"),
])
def test_checks(changes, check_id, expected):
    assert status(make(**changes), check_id) == expected


def test_wrong_line_amount_fails():
    doc = make()
    doc.line_items[0].amount = 12
    assert status(doc, "line_math") == "fail"


def test_large_quantity_does_not_hide_an_error():
    doc = make(line_items=[{"description": "Bolt", "quantity": 10000, "unit_price": 0.10, "amount": 1040}])
    assert status(doc, "line_math") == "fail"


def test_invented_total_is_not_grounded():
    assert status(make(), "grounding", "INV-1 10.00 20.00 30.00 99.00") == "warn"


@pytest.mark.parametrize("text,value", [
    ("1,234.56", 1234.56), ("1.234,56", 1234.56), ("₹1,23,456.00", 123456.0),
    ("12,50", 12.5), ("1,000", 1000.0), ("(45.00)", -45.0), ("-3.10", -3.1), ("abc", None),
])
def test_parse_number(text, value):
    assert parse_number(text) == value


def test_date_readings():
    assert date_readings("03/04/2025") == [date(2025, 4, 3), date(2025, 3, 4)]
    assert date_readings("03.04.2025") == [date(2025, 4, 3)]
    assert date_readings("31/02/2025") == []
    assert date_readings("March 5th, 2025") == [date(2025, 3, 5)]
    assert date_readings("05-Mar-25") == [date(2025, 3, 5)]


def test_gstin():
    # Widely published example GSTIN.
    assert gstin_is_valid("27AAPFU0939F1ZV")
    assert not gstin_is_valid("27AAPFU0939F1ZW")
    assert gstin_check_digit("27AAPFU0939F1Z") == "V"
