"""Load an ErpState (vendors, POs, receipts, paid invoices) into an ERP database."""

import sqlite3

from ap_agent.domain import ErpState


def seed(conn: sqlite3.Connection, erp: ErpState) -> None:
    """Insert everything in one transaction: if any record is bad, nothing is kept."""
    # mode="json" turns Decimals into text ("12.50") and dates into ISO text ("2026-11-05"),
    # which is exactly how db.py stores them.
    data = erp.model_dump(mode="json")

    with conn:  # commits at the end, or rolls back if anything inside raises an error
        conn.executemany(
            "INSERT INTO vendors (vendor_id, name, tax_id, bank_account, address) "
            "VALUES (:vendor_id, :name, :tax_id, :bank_account, :address)",
            data["vendors"],
        )
        for po in data["purchase_orders"]:
            conn.execute(
                "INSERT INTO purchase_orders (po_number, vendor_id, order_date) "
                "VALUES (:po_number, :vendor_id, :order_date)",
                po,
            )
            conn.executemany(
                "INSERT INTO po_lines (po_number, line_no, description, quantity, unit_price) "
                "VALUES (:po_number, :line_no, :description, :quantity, :unit_price)",
                [line | {"po_number": po["po_number"]} for line in po["lines"]],
            )
        for receipt in data["goods_receipts"]:
            conn.execute(
                "INSERT INTO goods_receipts (receipt_id, po_number, received_date) "
                "VALUES (:receipt_id, :po_number, :received_date)",
                receipt,
            )
            conn.executemany(
                "INSERT INTO receipt_lines (receipt_id, po_number, po_line_no, quantity) "
                "VALUES (:receipt_id, :po_number, :po_line_no, :quantity)",
                [
                    line | {"receipt_id": receipt["receipt_id"], "po_number": receipt["po_number"]}
                    for line in receipt["lines"]
                ],
            )
        for invoice in data["paid_invoices"]:
            conn.execute(
                "INSERT INTO paid_invoices "
                "(vendor_id, invoice_number, invoice_date, total, po_number) "
                "VALUES (:vendor_id, :invoice_number, :invoice_date, :total, :po_number)",
                invoice,
            )
            conn.executemany(
                "INSERT INTO paid_invoice_lines "
                "(vendor_id, invoice_number, po_number, po_line_no, quantity) "
                "VALUES (:vendor_id, :invoice_number, :po_number, :po_line_no, :quantity)",
                [
                    line
                    | {
                        "vendor_id": invoice["vendor_id"],
                        "invoice_number": invoice["invoice_number"],
                        "po_number": invoice["po_number"],
                    }
                    for line in invoice["lines"]
                ],
            )
