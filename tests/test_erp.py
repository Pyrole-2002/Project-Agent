"""Tests for the mock ERP: what goes in with seed() must come back out exactly."""

import sqlite3
from datetime import date
from decimal import Decimal

import pytest

from ap_agent.domain import (
    ErpState,
    GoodsReceipt,
    PaidInvoice,
    PaidLine,
    POLine,
    PurchaseOrder,
    ReceiptLine,
    Vendor,
)
from ap_agent.erp.db import (
    connect,
    get_goods_receipts,
    get_paid_invoices,
    get_purchase_order,
    get_vendor,
    list_vendors,
)
from ap_agent.erp.seed import seed

IRONLEAF = Vendor(
    vendor_id="V-101",
    name="Ironleaf Industrial Supply Co.",
    tax_id="12-3456789",
    bank_account="US-0021-4471",
    address="88 Foundry Rd, Toledo, OH",
)
TIDEWATER = Vendor(
    vendor_id="V-102",
    name="Tidewater Office Supplies LLC",
    bank_account="US-0300-9912",
    address="5 Harbor St, Norfolk, VA",
)
PO = PurchaseOrder(
    po_number="PO-1001",
    vendor_id="V-101",
    order_date=date(2026, 11, 1),
    lines=[
        POLine(
            line_no=1, description="Bearings", quantity=Decimal("40"), unit_price=Decimal("12.50")
        ),
        POLine(line_no=2, description="Belt", quantity=Decimal("6"), unit_price=Decimal("1310.25")),
    ],
)
LATER_RECEIPT = GoodsReceipt(
    receipt_id="GR-2",
    po_number="PO-1001",
    received_date=date(2026, 11, 9),
    lines=[ReceiptLine(po_line_no=2, quantity=Decimal("6"))],
)
EARLIER_RECEIPT = GoodsReceipt(
    receipt_id="GR-1",
    po_number="PO-1001",
    received_date=date(2026, 11, 5),
    lines=[ReceiptLine(po_line_no=1, quantity=Decimal("40"))],
)
PAID = PaidInvoice(
    vendor_id="V-101",
    invoice_number="IL-0990",
    invoice_date=date(2026, 10, 20),
    total=Decimal("0.10"),
    po_number="PO-1001",
    lines=[PaidLine(po_line_no=1, quantity=Decimal("0.5"))],
)
STATE = ErpState(
    vendors=[IRONLEAF, TIDEWATER],
    purchase_orders=[PO],
    goods_receipts=[LATER_RECEIPT, EARLIER_RECEIPT],  # deliberately out of date order
    paid_invoices=[PAID],
)


@pytest.fixture
def erp():
    """A fresh in-memory ERP, seeded with STATE, for each test that asks for it."""
    conn = connect()
    seed(conn, STATE)
    yield conn  # the test runs here
    conn.close()  # then this cleans up


def test_records_come_back_exactly_as_seeded(erp):
    assert list_vendors(erp) == [IRONLEAF, TIDEWATER]
    assert get_vendor(erp, "V-102") == TIDEWATER
    assert get_purchase_order(erp, "PO-1001") == PO
    assert get_paid_invoices(erp, "V-101") == [PAID]


def test_receipts_come_back_in_date_order(erp):
    assert get_goods_receipts(erp, "PO-1001") == [EARLIER_RECEIPT, LATER_RECEIPT]


def test_missing_things_give_none_or_empty(erp):
    assert get_vendor(erp, "V-999") is None
    assert get_purchase_order(erp, "PO-9999") is None
    assert get_goods_receipts(erp, "PO-9999") == []
    assert get_paid_invoices(erp, "V-102") == []


def test_money_is_stored_exactly(erp):
    po = get_purchase_order(erp, "PO-1001")

    assert po.lines[1].unit_price == Decimal("1310.25")
    # Decimal("0.1") == Decimal("0.10") is True, so compare the text: the cents must survive.
    assert str(get_paid_invoices(erp, "V-101")[0].total) == "0.10"


def test_huge_amounts_keep_every_digit():
    # A float has about 16 significant digits, so a REAL column would round this.
    big = Decimal("12345678901234567.89")
    conn = connect()
    huge = PaidInvoice(
        vendor_id="V-101", invoice_number="IL-9999", invoice_date=date(2026, 10, 1), total=big
    )
    seed(conn, ErpState(vendors=[IRONLEAF], paid_invoices=[huge]))

    assert get_paid_invoices(conn, "V-101")[0].total == big


def test_huge_quantities_and_prices_keep_every_digit():
    many, fine_price = Decimal("12345678901234567.5"), Decimal("1234567890123.4567")
    po = PurchaseOrder(
        po_number="PO-1",
        vendor_id="V-101",
        order_date=date(2026, 11, 1),
        lines=[POLine(line_no=1, description="Grain", quantity=many, unit_price=fine_price)],
    )
    conn = connect()
    seed(conn, ErpState(vendors=[IRONLEAF], purchase_orders=[po]))

    line = get_purchase_order(conn, "PO-1").lines[0]
    assert (line.quantity, line.unit_price) == (many, fine_price)


def test_sql_can_find_money_by_exact_text():
    # The same amount typed three ways is stored one way, so an SQL `=` finds all of them.
    conn = connect()
    paid = [
        PaidInvoice(
            vendor_id="V-101", invoice_number=f"IL-{i}", invoice_date=date(2026, 10, 1), total=t
        )
        for i, t in enumerate([Decimal("100"), Decimal("1E+2"), Decimal("100.00")])
    ]
    seed(conn, ErpState(vendors=[IRONLEAF], paid_invoices=paid))

    found = conn.execute("SELECT count(*) FROM paid_invoices WHERE total = ?", ("100.00",))

    assert found.fetchone()[0] == 3


@pytest.mark.parametrize("sneaky", ["PO-1001' OR '1'='1", "x'; DROP TABLE vendors; --"])
def test_sql_injection_finds_nothing_and_breaks_nothing(erp, sneaky):
    assert get_purchase_order(erp, sneaky) is None
    assert get_vendor(erp, sneaky) is None
    assert len(list_vendors(erp)) == 2  # the table is still there


def test_bad_record_rolls_back_the_whole_seed():
    conn = connect()
    orphan = GoodsReceipt(
        receipt_id="GR-9",
        po_number="PO-NOPE",  # no such PO
        received_date=date(2026, 11, 5),
        lines=[ReceiptLine(po_line_no=1, quantity=Decimal("1"))],
    )
    bad_state = ErpState(vendors=[IRONLEAF], purchase_orders=[PO], goods_receipts=[orphan])

    with pytest.raises(sqlite3.IntegrityError):
        seed(conn, bad_state)

    assert list_vendors(conn) == []  # all or nothing: the good rows were undone too
    assert get_purchase_order(conn, "PO-1001") is None


def test_receipt_for_a_line_the_po_does_not_have_is_rejected():
    conn = connect()
    wrong_line = GoodsReceipt(
        receipt_id="GR-9",
        po_number="PO-1001",
        received_date=date(2026, 11, 5),
        lines=[ReceiptLine(po_line_no=7, quantity=Decimal("1"))],  # PO-1001 has lines 1 and 2
    )

    with pytest.raises(sqlite3.IntegrityError):
        seed(conn, ErpState(vendors=[IRONLEAF], purchase_orders=[PO], goods_receipts=[wrong_line]))


def test_file_database_keeps_data_between_connections(tmp_path):
    path = tmp_path / "erp.db"
    first = connect(path)
    seed(first, STATE)
    first.close()

    second = connect(path)

    assert get_purchase_order(second, "PO-1001") == PO
    second.close()
