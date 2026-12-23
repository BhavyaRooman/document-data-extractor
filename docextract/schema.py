"""The JSON contract. Both engines must return an `ExtractedDocument`."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

DocumentType = Literal["invoice", "receipt", "purchase_order", "unknown"]


class Party(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Optional[str] = None
    address: Optional[str] = None
    tax_id: Optional[str] = Field(None, description="GSTIN, VAT ID, EIN or similar")


class LineItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    description: str
    sku: Optional[str] = Field(None, description="SKU, item code or HSN/SAC code")
    quantity: Optional[float] = None
    unit_price: Optional[float] = None
    amount: Optional[float] = Field(None, description="Line total as printed")


class ExtractedDocument(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_type: DocumentType = "unknown"
    document_number: Optional[str] = Field(
        None, description="This document's own ID: invoice, receipt or PO number"
    )
    reference_number: Optional[str] = Field(
        None, description="ID of a related document, e.g. the PO number on an invoice"
    )
    issue_date: Optional[str] = Field(None, description="ISO 8601, YYYY-MM-DD")
    issue_date_raw: Optional[str] = Field(None, description="Issue date exactly as printed")
    due_date: Optional[str] = Field(
        None, description="Payment due date, or delivery date on a PO. YYYY-MM-DD"
    )
    due_date_raw: Optional[str] = Field(None, description="Due date exactly as printed")
    vendor: Party = Field(default_factory=Party, description="Who sells the goods")
    customer: Party = Field(default_factory=Party, description="Who buys the goods")
    currency: Optional[str] = Field(None, description="ISO 4217 code, e.g. INR, USD, EUR")
    line_items: list[LineItem] = Field(default_factory=list)
    subtotal: Optional[float] = Field(None, description="Sum of lines before adjustments")
    discount: Optional[float] = Field(None, description="Positive number to subtract")
    tax: Optional[float] = Field(None, description="All taxes added together")
    tax_included: bool = Field(
        False, description="True if line prices already contain the tax"
    )
    shipping: Optional[float] = Field(None, description="Shipping, freight or handling")
    rounding: Optional[float] = Field(None, description="Rounding adjustment; may be negative")
    total: Optional[float] = Field(None, description="Final amount payable")
    payment_method: Optional[str] = None


class Check(BaseModel):
    """One sanity check and its outcome."""

    id: str
    label: str
    status: Literal["pass", "warn", "fail"]
    message: str
    fields: list[str] = Field(default_factory=list)


class ValidationReport(BaseModel):
    status: Literal["valid", "needs_review", "invalid"]
    passed: int
    warnings: int
    failures: int
    checks: list[Check]
