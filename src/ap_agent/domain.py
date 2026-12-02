"""The shapes of our business data: invoices, and the records a company keeps in its ERP.

These classes check *shape* (types, required fields, sensible ranges). They do not check
business rules such as "does the invoice add up?" or "does the price match the PO?".
A wrong invoice is still a valid Invoice; finding what's wrong with it is the checks' job.

Money and quantities are Decimal, never float, so that 0.10 + 0.20 is exactly 0.30.
"""

from collections.abc import Iterable
from datetime import date
from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Any

from pydantic import AfterValidator, BaseModel, BeforeValidator, ConfigDict, Field, model_validator

# --- Reusable field types ------------------------------------------------------------------

CENT = Decimal("0.01")


def _to_cents(amount: Decimal) -> Decimal:
    """One spelling per amount: "541.2", "5.412E+2" and "-0.00" become "541.20" and "0.00"."""
    return amount.quantize(CENT) + 0  # "+ 0" turns -0.00 into 0.00


def _blank_is_missing(value: Any) -> Any:
    """ "" or "   " for an optional field means "not given", the same as None."""
    return None if isinstance(value, str) and not value.strip() else value


Text = Annotated[str, Field(min_length=1)]  # required text: blank isn't allowed
OptionalText = Annotated[Text | None, BeforeValidator(_blank_is_missing)]
# An amount in dollars and cents. Never negative: credit notes are out of scope for now.
Money = Annotated[Decimal, Field(ge=0, decimal_places=2), AfterValidator(_to_cents)]
Price = Annotated[Decimal, Field(ge=0, decimal_places=4)]  # a unit price; may be finer than cents
Quantity = Annotated[Decimal, Field(gt=0)]  # how many; never zero or negative
LineNo = Annotated[int, Field(ge=1)]  # PO line numbers start at 1


class Record(BaseModel):
    """The common settings for every model in this file."""

    model_config = ConfigDict(
        # Can't be changed after creation: these are records of facts. frozen only blocks
        # `record.field = ...`, so lists of things are tuples, which can't be changed either.
        frozen=True,
        extra="forbid",  # an unknown field is a mistake (often a typo), not something to ignore
        str_strip_whitespace=True,  # "  IL-1001 " becomes "IL-1001"
    )


def _check_no_repeats(line_numbers: Iterable[int]) -> None:
    seen = set()
    for n in line_numbers:
        if n in seen:
            raise ValueError(f"line {n} appears twice")
        seen.add(n)


# --- Outcomes and reasons ------------------------------------------------------------------


class Outcome(StrEnum):
    """What finally happens to an invoice."""

    APPROVED = "APPROVED"  # every check passed; it would be paid
    FLAGGED = "FLAGGED"  # a specific problem was found
    NEEDS_REVIEW = "NEEDS_REVIEW"  # no problem proven, but a human must decide


class ReasonCode(StrEnum):
    """Why an invoice wasn't simply approved."""

    PRICE_MISMATCH = "PRICE_MISMATCH"
    QTY_EXCEEDS_RECEIVED = "QTY_EXCEEDS_RECEIVED"
    DUPLICATE = "DUPLICATE"
    POSSIBLE_DUPLICATE = "POSSIBLE_DUPLICATE"
    UNKNOWN_VENDOR = "UNKNOWN_VENDOR"
    BANK_DETAILS_CHANGED = "BANK_DETAILS_CHANGED"
    NO_PO = "NO_PO"
    PO_NOT_FOUND = "PO_NOT_FOUND"
    MATH_ERROR = "MATH_ERROR"
    OVER_APPROVAL_LIMIT = "OVER_APPROVAL_LIMIT"
    EXTRACTION_FAILED = "EXTRACTION_FAILED"
    UNREADABLE = "UNREADABLE"


# Which outcome each reason leads to on its own.
REASON_OUTCOME: dict[ReasonCode, Outcome] = {
    ReasonCode.PRICE_MISMATCH: Outcome.FLAGGED,
    ReasonCode.QTY_EXCEEDS_RECEIVED: Outcome.FLAGGED,
    ReasonCode.DUPLICATE: Outcome.FLAGGED,
    ReasonCode.POSSIBLE_DUPLICATE: Outcome.FLAGGED,
    ReasonCode.PO_NOT_FOUND: Outcome.FLAGGED,
    ReasonCode.MATH_ERROR: Outcome.FLAGGED,
    ReasonCode.UNKNOWN_VENDOR: Outcome.NEEDS_REVIEW,
    ReasonCode.BANK_DETAILS_CHANGED: Outcome.NEEDS_REVIEW,
    ReasonCode.NO_PO: Outcome.NEEDS_REVIEW,
    ReasonCode.OVER_APPROVAL_LIMIT: Outcome.NEEDS_REVIEW,
    ReasonCode.EXTRACTION_FAILED: Outcome.NEEDS_REVIEW,
    ReasonCode.UNREADABLE: Outcome.NEEDS_REVIEW,
}


def outcome_for(reasons: Iterable[ReasonCode]) -> Outcome:
    """The outcome for a set of reasons. A proven problem (FLAGGED) beats "a human must decide"."""
    outcomes = {REASON_OUTCOME[reason] for reason in reasons}
    if Outcome.FLAGGED in outcomes:
        return Outcome.FLAGGED
    if Outcome.NEEDS_REVIEW in outcomes:
        return Outcome.NEEDS_REVIEW
    return Outcome.APPROVED


# --- The invoice (what a vendor sends us) --------------------------------------------------


class LineItem(Record):
    description: Text
    quantity: Quantity
    unit_price: Price
    line_total: Money


class Invoice(Record):
    vendor_name: Text
    vendor_tax_id: OptionalText = None
    invoice_number: Text
    invoice_date: date
    po_number: OptionalText = None  # some invoices have no purchase order
    currency: str = Field(default="USD", pattern=r"^[A-Z]{3}$")  # e.g. USD, EUR
    lines: tuple[LineItem, ...] = Field(min_length=1)
    subtotal: Money
    tax: Money
    total: Money
    bank_account: OptionalText = None  # where the vendor asks to be paid


# --- What the company already knows (the ERP) ----------------------------------------------


class Vendor(Record):
    vendor_id: Text
    name: Text
    tax_id: OptionalText = None
    bank_account: Text  # the account on file; payments go only here
    address: Text


class POLine(Record):
    line_no: LineNo
    description: Text
    quantity: Quantity
    unit_price: Price


class PurchaseOrder(Record):
    """What we agreed to buy, at what price."""

    po_number: Text
    vendor_id: Text
    order_date: date
    lines: tuple[POLine, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def check_lines(self) -> "PurchaseOrder":
        _check_no_repeats(line.line_no for line in self.lines)
        return self


class ReceiptLine(Record):
    po_line_no: LineNo
    quantity: Quantity


class GoodsReceipt(Record):
    """What actually arrived at the warehouse. One PO can have several (partial deliveries)."""

    receipt_id: Text
    po_number: Text
    received_date: date
    lines: tuple[ReceiptLine, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def check_lines(self) -> "GoodsReceipt":
        _check_no_repeats(line.po_line_no for line in self.lines)
        return self


class PaidLine(Record):
    po_line_no: LineNo
    quantity: Quantity


class PaidInvoice(Record):
    """An invoice we already paid. Used to spot duplicates and over-billing on a PO."""

    vendor_id: Text
    invoice_number: Text
    invoice_date: date
    total: Money
    po_number: OptionalText = None
    lines: tuple[PaidLine, ...] = ()  # how much of each PO line it billed

    @model_validator(mode="after")
    def check_lines(self) -> "PaidInvoice":
        if self.lines and self.po_number is None:
            raise ValueError("lines need a po_number: they say how much of a PO line was billed")
        _check_no_repeats(line.po_line_no for line in self.lines)
        return self


class ErpState(Record):
    """Everything in the mock ERP at one moment: what a scenario loads before a test."""

    vendors: tuple[Vendor, ...] = ()
    purchase_orders: tuple[PurchaseOrder, ...] = ()
    goods_receipts: tuple[GoodsReceipt, ...] = ()
    paid_invoices: tuple[PaidInvoice, ...] = ()
