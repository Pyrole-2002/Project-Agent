"""The mock ERP's database: its tables, and read-only functions that return domain models.

Rules this file follows:
  - Every query uses `?` placeholders. Values are never pasted into SQL text (that is how
    "SQL injection" attacks work).
  - SQLite has no decimal type, so money is stored as TEXT ("1310.25") and read back
    into a Decimal: exact, unlike a floating-point REAL column.
  - Dates are stored as ISO text ("2026-11-05"), which also sorts correctly.
"""

import sqlite3
from pathlib import Path

from ap_agent.domain import GoodsReceipt, PaidInvoice, PurchaseOrder, Vendor

SCHEMA = """
CREATE TABLE IF NOT EXISTS vendors (
    vendor_id    TEXT PRIMARY KEY,
    name         TEXT NOT NULL,
    tax_id       TEXT,
    bank_account TEXT NOT NULL,
    address      TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS purchase_orders (
    po_number  TEXT PRIMARY KEY,
    vendor_id  TEXT NOT NULL REFERENCES vendors (vendor_id),
    order_date TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS po_lines (
    po_number   TEXT NOT NULL REFERENCES purchase_orders (po_number),
    line_no     INTEGER NOT NULL,
    description TEXT NOT NULL,
    quantity    TEXT NOT NULL,
    unit_price  TEXT NOT NULL,
    PRIMARY KEY (po_number, line_no)
);

CREATE TABLE IF NOT EXISTS goods_receipts (
    receipt_id    TEXT PRIMARY KEY,
    po_number     TEXT NOT NULL REFERENCES purchase_orders (po_number),
    received_date TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS receipt_lines (
    receipt_id TEXT NOT NULL REFERENCES goods_receipts (receipt_id),
    po_number  TEXT NOT NULL,
    po_line_no INTEGER NOT NULL,
    quantity   TEXT NOT NULL,
    PRIMARY KEY (receipt_id, po_line_no),
    FOREIGN KEY (po_number, po_line_no) REFERENCES po_lines (po_number, line_no)
);

CREATE TABLE IF NOT EXISTS paid_invoices (
    vendor_id      TEXT NOT NULL REFERENCES vendors (vendor_id),
    invoice_number TEXT NOT NULL,
    invoice_date   TEXT NOT NULL,
    total          TEXT NOT NULL,
    po_number      TEXT REFERENCES purchase_orders (po_number),
    PRIMARY KEY (vendor_id, invoice_number)
);

CREATE TABLE IF NOT EXISTS paid_invoice_lines (
    vendor_id      TEXT NOT NULL,
    invoice_number TEXT NOT NULL,
    po_number      TEXT NOT NULL,
    po_line_no     INTEGER NOT NULL,
    quantity       TEXT NOT NULL,
    PRIMARY KEY (vendor_id, invoice_number, po_line_no),
    FOREIGN KEY (vendor_id, invoice_number) REFERENCES paid_invoices (vendor_id, invoice_number),
    FOREIGN KEY (po_number, po_line_no) REFERENCES po_lines (po_number, line_no)
);
"""


def connect(path: str | Path = ":memory:") -> sqlite3.Connection:
    """Open (or create) the ERP database. ":memory:" means a temporary one that lives in RAM."""
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row  # rows can be read by column name: row["name"]
    conn.execute("PRAGMA foreign_keys = ON")  # SQLite only checks REFERENCES when asked to
    conn.executescript(SCHEMA)
    return conn


def list_vendors(conn: sqlite3.Connection) -> list[Vendor]:
    rows = conn.execute("SELECT * FROM vendors ORDER BY vendor_id").fetchall()
    return [Vendor.model_validate(dict(row)) for row in rows]


def get_vendor(conn: sqlite3.Connection, vendor_id: str) -> Vendor | None:
    row = conn.execute("SELECT * FROM vendors WHERE vendor_id = ?", (vendor_id,)).fetchone()
    if row is None:
        return None
    return Vendor.model_validate(dict(row))


def get_purchase_order(conn: sqlite3.Connection, po_number: str) -> PurchaseOrder | None:
    header = conn.execute(
        "SELECT * FROM purchase_orders WHERE po_number = ?", (po_number,)
    ).fetchone()
    if header is None:
        return None
    lines = conn.execute(
        "SELECT line_no, description, quantity, unit_price FROM po_lines "
        "WHERE po_number = ? ORDER BY line_no",
        (po_number,),
    ).fetchall()
    return PurchaseOrder.model_validate(dict(header) | {"lines": [dict(r) for r in lines]})


def get_goods_receipts(conn: sqlite3.Connection, po_number: str) -> list[GoodsReceipt]:
    """Every delivery against this PO, oldest first."""
    headers = conn.execute(
        "SELECT * FROM goods_receipts WHERE po_number = ? ORDER BY received_date, receipt_id",
        (po_number,),
    ).fetchall()
    receipts = []
    for header in headers:
        lines = conn.execute(
            "SELECT po_line_no, quantity FROM receipt_lines "
            "WHERE receipt_id = ? ORDER BY po_line_no",
            (header["receipt_id"],),
        ).fetchall()
        receipts.append(
            GoodsReceipt.model_validate(dict(header) | {"lines": [dict(r) for r in lines]})
        )
    return receipts


def get_paid_invoices(conn: sqlite3.Connection, vendor_id: str) -> list[PaidInvoice]:
    """Every invoice already paid to this vendor, oldest first."""
    headers = conn.execute(
        "SELECT * FROM paid_invoices WHERE vendor_id = ? ORDER BY invoice_date, invoice_number",
        (vendor_id,),
    ).fetchall()
    invoices = []
    for header in headers:
        lines = conn.execute(
            "SELECT po_line_no, quantity FROM paid_invoice_lines "
            "WHERE vendor_id = ? AND invoice_number = ? ORDER BY po_line_no",
            (vendor_id, header["invoice_number"]),
        ).fetchall()
        invoices.append(
            PaidInvoice.model_validate(dict(header) | {"lines": [dict(r) for r in lines]})
        )
    return invoices
