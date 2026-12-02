"""Tests for ap_agent.domain: the shapes of our business data, and the reason -> outcome rule."""

from datetime import date
from decimal import Decimal

import pytest
from pydantic import ValidationError

from ap_agent.domain import (
    REASON_OUTCOME,
    GoodsReceipt,
    Invoice,
    LineItem,
    Outcome,
    PaidInvoice,
    PurchaseOrder,
    ReasonCode,
    outcome_for,
)


def invoice_data(**changes) -> dict:
    """A correct invoice as plain data (like JSON would give us), with some fields changed."""
    data = {
        "vendor_name": "Ironleaf Industrial Supply Co.",
        "vendor_tax_id": "12-3456789",
        "invoice_number": "IL-1001",
        "invoice_date": "2026-11-10",
        "po_number": "PO-1001",
        "lines": [
            {
                "description": "Bearings",
                "quantity": "40",
                "unit_price": "12.50",
                "line_total": "500.00",
            }
        ],
        "subtotal": "500.00",
        "tax": "41.25",
        "total": "541.25",
        "bank_account": "US-0021-4471",
    }
    data.update(changes)
    return data


def test_valid_invoice_is_parsed_into_exact_types():
    inv = Invoice.model_validate(invoice_data())

    assert inv.invoice_date == date(2026, 11, 10)
    assert inv.total == Decimal("541.25")
    assert inv.lines[0] == LineItem(
        description="Bearings",
        quantity=Decimal("40"),
        unit_price=Decimal("12.50"),
        line_total=Decimal("500.00"),
    )
    assert inv.currency == "USD"  # the default


def test_text_is_trimmed():
    inv = Invoice.model_validate(invoice_data(invoice_number="  IL-1001 "))

    assert inv.invoice_number == "IL-1001"


@pytest.mark.parametrize(
    "changes",
    [
        {"lines": []},
        {"lines": [{"description": "x", "quantity": "0", "unit_price": "1", "line_total": "0"}]},
        # line_total stays valid, so only the negative price can be the reason it's rejected
        {"lines": [{"description": "x", "quantity": "1", "unit_price": "-1", "line_total": "1"}]},
        {
            "lines": [
                {"description": "x", "quantity": "1", "unit_price": "1.00001", "line_total": "1"}
            ]
        },
        {"total": "541.255"},  # money has at most 2 decimal places
        {"currency": "usd"},
        {"currency": "US"},
        {"invoice_number": "   "},
        {"invoice_date": "10/11/2026"},  # ambiguous: 10 Nov or Oct 11?
        {"total": "lots"},
        {"surprise_field": 1},  # unknown fields are a mistake, not something to ignore
        {"total": "-541.25"},  # credit notes (negative invoices) are out of scope
        {"tax": "-0.01"},
    ],
    ids=[
        "no-lines",
        "zero-quantity",
        "negative-price",
        "price-5-decimals",
        "total-3-decimals",
        "lowercase-currency",
        "short-currency",
        "blank-invoice-number",
        "ambiguous-date",
        "total-not-a-number",
        "unknown-field",
        "negative-total",
        "negative-tax",
    ],
)
def test_badly_shaped_invoice_is_rejected(changes):
    with pytest.raises(ValidationError):
        Invoice.model_validate(invoice_data(**changes))


def test_wrong_arithmetic_is_still_a_valid_invoice():
    # Catching math errors is a business check (milestone 3), not a shape check.
    inv = Invoice.model_validate(invoice_data(total="999.99"))

    assert inv.total == Decimal("999.99")


def test_invoice_cannot_be_changed_after_creation():
    inv = Invoice.model_validate(invoice_data())

    with pytest.raises(ValidationError):
        inv.total = Decimal("1.00")
    # frozen=True only stops `inv.x = ...`. The lines are a tuple, so they can't be changed
    # either (a list would still allow inv.lines.append(...)).
    with pytest.raises(AttributeError):
        inv.lines.append(inv.lines[0])


@pytest.mark.parametrize(
    ("given", "stored"),
    [("541.25", "541.25"), ("541.2", "541.20"), ("5.4125E+2", "541.25"), ("-0.00", "0.00")],
)
def test_money_is_always_stored_with_exactly_two_decimals(given, stored):
    # "541.2", "5.4125E+2" and "541.20" are equal numbers but different text. The ERP stores
    # money as text, so one fixed spelling is what makes `WHERE total = ?` find a match.
    inv = Invoice.model_validate(invoice_data(total=given))

    assert str(inv.total) == stored


@pytest.mark.parametrize("blank", ["", "   "])
def test_blank_optional_text_means_missing(blank):
    # An extraction step may write "" for "this invoice has no PO". That means None, not a
    # PO whose number is "".
    inv = Invoice.model_validate(invoice_data(po_number=blank, vendor_tax_id=blank))

    assert inv.po_number is None
    assert inv.vendor_tax_id is None


def po_data(**changes) -> dict:
    data = {
        "po_number": "PO-1001",
        "vendor_id": "V-101",
        "order_date": "2026-11-01",
        "lines": [
            {"line_no": 1, "description": "Bearings", "quantity": "40", "unit_price": "12.50"},
            {"line_no": 2, "description": "Belt", "quantity": "6", "unit_price": "1310.25"},
        ],
    }
    return data | changes


def test_po_line_numbers_must_be_unique():
    PurchaseOrder.model_validate(po_data())  # the good one is fine
    lines = po_data()["lines"]

    with pytest.raises(ValidationError, match="line 1 appears twice"):
        PurchaseOrder.model_validate(po_data(lines=[lines[0], lines[0]]))


def test_receipt_line_numbers_must_be_unique():
    twice = [{"po_line_no": 2, "quantity": "1"}, {"po_line_no": 2, "quantity": "5"}]

    with pytest.raises(ValidationError, match="line 2 appears twice"):
        GoodsReceipt(
            receipt_id="GR-1", po_number="PO-1", received_date=date(2026, 11, 5), lines=twice
        )


def paid_data(**changes) -> dict:
    data = {
        "vendor_id": "V-101",
        "invoice_number": "IL-0990",
        "invoice_date": "2026-10-20",
        "total": "500.00",
        "po_number": "PO-1001",
        "lines": [{"po_line_no": 1, "quantity": "40"}],
    }
    return data | changes


def test_paid_invoice_lines_must_say_which_po_they_bill():
    PaidInvoice.model_validate(paid_data())  # the good one is fine
    PaidInvoice.model_validate(paid_data(po_number=None, lines=[]))  # no PO, no lines: fine

    with pytest.raises(ValidationError, match="lines need a po_number"):
        PaidInvoice.model_validate(paid_data(po_number=None))
    with pytest.raises(ValidationError, match="line 1 appears twice"):
        PaidInvoice.model_validate(paid_data(lines=[{"po_line_no": 1, "quantity": "1"}] * 2))


def test_money_from_json_adds_up_exactly():
    a = LineItem.model_validate_json(
        '{"description": "a", "quantity": 1, "unit_price": 0.10, "line_total": 0.10}'
    )
    b = LineItem.model_validate_json(
        '{"description": "b", "quantity": 1, "unit_price": 0.20, "line_total": 0.20}'
    )

    assert a.line_total + b.line_total == Decimal("0.30")  # with floats this would be False


def test_json_round_trip_loses_nothing():
    inv = Invoice.model_validate(invoice_data())

    assert Invoice.model_validate_json(inv.model_dump_json()) == inv


@pytest.mark.parametrize(
    ("reasons", "expected"),
    [
        ([], Outcome.APPROVED),
        ([ReasonCode.OVER_APPROVAL_LIMIT], Outcome.NEEDS_REVIEW),
        ([ReasonCode.UNKNOWN_VENDOR, ReasonCode.NO_PO], Outcome.NEEDS_REVIEW),
        ([ReasonCode.PRICE_MISMATCH], Outcome.FLAGGED),
        ([ReasonCode.UNKNOWN_VENDOR, ReasonCode.PO_NOT_FOUND], Outcome.FLAGGED),
    ],
)
def test_outcome_follows_from_reasons(reasons, expected):
    assert outcome_for(reasons) == expected


def test_every_reason_code_has_an_outcome():
    assert set(REASON_OUTCOME) == set(ReasonCode)
    assert Outcome.APPROVED not in REASON_OUTCOME.values()  # a reason never means "approve"
