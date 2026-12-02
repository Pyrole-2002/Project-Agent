"""Tests for the 32 test scenarios.

Scenarios are *test data*: if one is labelled wrong, every score built on it is wrong. So these
tests audit the data itself: counts, labels, arithmetic, and that each one loads into the ERP.
"""

import re
from collections import Counter
from decimal import ROUND_HALF_UP, Decimal

import pytest
from pydantic import ValidationError

from ap_agent.domain import Outcome, ReasonCode
from ap_agent.erp.db import connect, get_purchase_order
from ap_agent.erp.seed import seed
from ap_agent.scenarios import SCENARIO_DIR, Expected, load_scenarios
from scripts.build_scenarios import build_all, cents

SCENARIOS = load_scenarios()
CENT = Decimal("0.01")


def test_there_are_32_scenarios_with_unique_ids():
    ids = [s.id for s in SCENARIOS]

    assert len(ids) == 32
    assert len(set(ids)) == 32
    assert ids == sorted(ids)


def test_categories_match_the_design():
    assert Counter(s.category for s in SCENARIOS) == {
        "clean": 8,
        "price": 3,
        "qty": 3,
        "duplicate": 4,
        "unknown-vendor": 2,
        "bank": 2,
        "no-po": 3,
        "math": 2,
        "limit": 3,
        "partial": 2,
    }


def test_every_category_has_cases_held_out_for_testing():
    held_out = [s for s in SCENARIOS if s.split == "test"]

    assert len(held_out) == 11
    assert {s.category for s in held_out} == {s.category for s in SCENARIOS}


def test_both_splits_contain_every_reason_and_outcome():
    # If a reason only appeared in "dev", the test score could never tell whether the agent
    # handles it on cases it hasn't seen; if only in "test", we could never tune for it.
    def seen(split):
        cases = [s for s in SCENARIOS if s.split == split]
        reasons = {r for s in cases for r in s.expected.reasons}
        return reasons, {s.expected.outcome for s in cases}

    used = {r for s in SCENARIOS for r in s.expected.reasons}
    assert seen("dev") == seen("test") == (used, set(Outcome))


def test_every_outcome_and_layout_is_used():
    assert {s.expected.outcome for s in SCENARIOS} == set(Outcome)
    assert {s.layout for s in SCENARIOS} == {"classic", "modern", "compact"}


def test_label_must_follow_from_its_reasons():
    with pytest.raises(ValidationError):
        Expected(outcome=Outcome.APPROVED, reasons=[ReasonCode.PRICE_MISMATCH])
    with pytest.raises(ValidationError):
        Expected(outcome=Outcome.FLAGGED, reasons=[ReasonCode.DUPLICATE, ReasonCode.DUPLICATE])


def test_builder_rounds_half_cents_up_like_invoices_do():
    # Decimal's default would give 2.66 ("banker's rounding": halves go to the even digit).
    assert cents(Decimal("2.665")) == Decimal("2.67")


def math_is_right(invoice) -> bool:
    lines_ok = all(
        (line.quantity * line.unit_price).quantize(CENT, ROUND_HALF_UP) == line.line_total
        for line in invoice.lines
    )
    subtotal_ok = sum(line.line_total for line in invoice.lines) == invoice.subtotal
    return lines_ok and subtotal_ok and invoice.subtotal + invoice.tax == invoice.total


@pytest.mark.parametrize("s", SCENARIOS, ids=lambda s: s.id)
def test_arithmetic_is_wrong_only_where_expected(s):
    expects_math_error = ReasonCode.MATH_ERROR in s.expected.reasons

    assert math_is_right(s.invoice) is not expects_math_error


@pytest.mark.parametrize("s", SCENARIOS, ids=lambda s: s.id)
def test_simple_labels_agree_with_the_data(s):
    """A label audit: for the reasons that are easy to see, the data must match the label."""
    reasons = set(s.expected.reasons)
    inv = s.invoice
    vendor = next((v for v in s.erp.vendors if v.name == inv.vendor_name), None)
    po_numbers = {po.po_number for po in s.erp.purchase_orders}

    assert (vendor is None) == (ReasonCode.UNKNOWN_VENDOR in reasons)
    assert (inv.po_number is None) == (ReasonCode.NO_PO in reasons)
    po_missing = inv.po_number is not None and inv.po_number not in po_numbers
    assert po_missing == (ReasonCode.PO_NOT_FOUND in reasons)
    bank_changed = vendor is not None and vendor.bank_account != inv.bank_account
    assert bank_changed == (ReasonCode.BANK_DETAILS_CHANGED in reasons)
    assert (inv.total > Decimal("10000.00")) == (ReasonCode.OVER_APPROVAL_LIMIT in reasons)


def same_number(a: str, b: str) -> bool:
    """'IL 0471', 'il-0471' and 'IL0471' are the same invoice number."""
    return re.sub(r"[^A-Z0-9]", "", a.upper()) == re.sub(r"[^A-Z0-9]", "", b.upper())


@pytest.mark.parametrize("s", SCENARIOS, ids=lambda s: s.id)
def test_duplicate_labels_agree_with_the_data(s):
    """Recheck the duplicate rules from the plan by brute force on every scenario."""
    inv = s.invoice
    vendor = next((v for v in s.erp.vendors if v.name == inv.vendor_name), None)
    paid = [p for p in s.erp.paid_invoices if vendor and p.vendor_id == vendor.vendor_id]

    duplicate = any(same_number(p.invoice_number, inv.invoice_number) for p in paid)
    possible = any(
        not same_number(p.invoice_number, inv.invoice_number)
        and p.total == inv.total
        and abs((p.invoice_date - inv.invoice_date).days) <= 7
        for p in paid
    )

    assert duplicate == (ReasonCode.DUPLICATE in s.expected.reasons)
    assert possible == (ReasonCode.POSSIBLE_DUPLICATE in s.expected.reasons)


@pytest.mark.parametrize("s", SCENARIOS, ids=lambda s: s.id)
def test_price_and_quantity_labels_agree_with_the_data(s):
    """Recheck the 1% price tolerance and "billed <= received - already paid" per PO line."""
    pos = {po.po_number: po for po in s.erp.purchase_orders}
    po = pos.get(s.invoice.po_number)
    price_off = qty_over = False
    if po is not None:
        for line in s.invoice.lines:
            po_line = next(pl for pl in po.lines if pl.description == line.description)
            n = po_line.line_no
            received = sum(
                rl.quantity
                for r in s.erp.goods_receipts
                if r.po_number == po.po_number
                for rl in r.lines
                if rl.po_line_no == n
            )
            already_paid = sum(
                pl.quantity
                for p in s.erp.paid_invoices
                if p.po_number == po.po_number
                for pl in p.lines
                if pl.po_line_no == n
            )
            price_off |= abs(line.unit_price - po_line.unit_price) > po_line.unit_price / 100
            qty_over |= line.quantity > received - already_paid

    assert price_off == (ReasonCode.PRICE_MISMATCH in s.expected.reasons)
    assert qty_over == (ReasonCode.QTY_EXCEEDS_RECEIVED in s.expected.reasons)


@pytest.mark.parametrize("s", SCENARIOS, ids=lambda s: s.id)
def test_each_scenario_loads_into_a_fresh_erp(s):
    conn = connect()

    seed(conn, s.erp)

    if s.invoice.po_number in {po.po_number for po in s.erp.purchase_orders}:
        assert get_purchase_order(conn, s.invoice.po_number) is not None
    conn.close()


def test_committed_files_match_the_builder():
    # The JSON files are generated by scripts/build_scenarios.py. If someone edits the builder
    # and forgets to rerun it, the files are stale; this test notices.
    built = {s.id: s for s in build_all()}

    assert {s.id: s for s in SCENARIOS} == built
    assert sorted(p.stem for p in SCENARIO_DIR.glob("*.json")) == sorted(built)
