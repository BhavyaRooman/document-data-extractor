# Validation logic

All checks are in `docextract/validate.py` and use no AI. If the values a check needs are missing, the check is left out of the report. It is not counted as passed.

The overall status is `invalid` if any check fails, `needs_review` if there are only warnings, and `valid` otherwise.

| Check | Rule | If not met |
|---|---|---|
| Schema | Output must match the Pydantic model in `schema.py`; unknown fields are rejected | Engine error |
| Required fields | Vendor, issue date, total and line items; also a document number, except on receipts | Fail |
| Line maths | Quantity × unit price = amount | Fail |
| Subtotal | Line amounts sum to the subtotal | Fail |
| Total | Subtotal − discount + tax + shipping + rounding = total. Tax is not added again when prices include it | Fail |
| Real dates | The date exists, and matches the printed text | Fail |
| Ambiguous dates | `03/04/2025` could be April or March | Warning |
| Date order | Due date is not before issue date | Fail |
| Date range | Issue date is after 1999 and not in the future | Warning |
| Currency | A known ISO 4217 code | Warning |
| GSTIN | The check digit of an Indian GST number is correct | Fail |
| Duplicates | The same line appears twice | Warning |
| Grounding | Amounts and IDs appear in the document text, which catches invented values | Warning |

**Tolerances.** Totals may differ by 0.02 and subtotals by 0.01 per line. Line maths allows for unit prices rounded before printing, limited to 0.5% of the line, so a large quantity cannot hide a real error.

## Known failure cases

- **Prose, offline engine.** `07_email_order.txt` has no table or labels, so the rules find almost nothing. The result is marked `invalid`, not presented as good.
- **OCR spelling.** `Olive Oil 500ml` is read as `0live0il500ml`. The checks cover numbers, dates and IDs, not the spelling of descriptions or names.
- **Close columns, offline engine.** In `06_purchase_order.pdf` two addresses sit side by side and are merged into one. Again, no check covers addresses.
- **Errors that cancel out.** If a line is missed on a document with no subtotal, and the total is misread to match, the sums still agree.
- **Values swapped between fields.** Grounding proves that a number is in the document, not that it is in the right field. The sums catch most amount swaps, but not a swapped vendor and customer.
- **Ambiguous dates, offline engine.** These are always read day-first, with a warning.
- **Credit notes.** Negative totals are flagged for review; there is no separate document type.
- **Not supported.** Several documents in one file, PDFs over 10 pages, password-protected PDFs. Handwriting is untested.
