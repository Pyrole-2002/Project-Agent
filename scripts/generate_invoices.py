"""Render each scenario's invoice as a PDF, in one of three layouts.

Usage:
    uv run python scripts/generate_invoices.py        # writes data/invoices/<id>.pdf

Real invoices come in every design imaginable. Three layouts with different labels, date
formats and column orders stop the extraction step (milestone 4) from only learning one.
The PDFs are generated, so they are git-ignored; rerun this script to recreate them.
"""

from decimal import Decimal
from io import BytesIO
from pathlib import Path

from reportlab.lib.pagesizes import LETTER
from reportlab.pdfgen.canvas import Canvas

from ap_agent.scenarios import PROJECT_DIR, Scenario, load_scenarios

PDF_DIR = PROJECT_DIR / "data" / "invoices"
WIDTH, HEIGHT = LETTER  # a US letter page, in points (1/72 inch): 612 x 792
LEFT, RIGHT = 54, WIDTH - 54  # page margins
BILL_TO = ["Brightline Manufacturing Inc.", "640 Riverside Pkwy", "Akron, OH 44308"]


def money(amount: Decimal) -> str:
    return f"{amount:,.2f}"  # 8361.5 -> "8,361.50"


def price(amount: Decimal) -> str:
    """Unit prices show at least 2 decimals, more if they have them (3.125 stays 3.125)."""
    return money(amount) if amount == round(amount, 2) else f"{amount:,}"


def qty(amount: Decimal) -> str:
    """Plain digits: normalize() drops trailing zeros, and "f" stops "1E+2" being printed."""
    return f"{amount.normalize():,f}"  # 2.50 -> "2.5", 1E+2 -> "100", 2000 -> "2,000"


# --- The three layouts. Each draws onto a canvas; y counts up from the bottom of the page. --


def classic(c: Canvas, s: Scenario) -> None:
    """A traditional invoice: vendor top left, a ruled table, totals bottom right."""
    inv = s.invoice
    c.setFont("Helvetica-Bold", 22)
    # Well above the vendor name: pypdf reads text less than ~20pt apart (for this big font)
    # as one line, and "INVOICE" + "Ironleaf" came out as the word "INVOICEIronleaf".
    c.drawRightString(RIGHT, 764, "INVOICE")
    c.setFont("Helvetica-Bold", 12)
    c.drawString(LEFT, 740, inv.vendor_name)
    c.setFont("Helvetica", 9)
    y = 726
    for part in s.vendor_address.split(", ", 1):
        c.drawString(LEFT, y, part)
        y -= 12
    if inv.vendor_tax_id:
        c.drawString(LEFT, y, f"Tax ID: {inv.vendor_tax_id}")

    details = [
        ("Invoice No.", inv.invoice_number),
        ("Date", inv.invoice_date.strftime("%B %d, %Y")),
    ]
    if inv.po_number:
        details.append(("PO Number", inv.po_number))
    y = 714
    for label, value in details:
        c.drawRightString(RIGHT - 110, y, label)
        c.drawString(RIGHT - 100, y, value)
        y -= 12

    c.setFont("Helvetica-Bold", 9)
    c.drawString(LEFT, 650, "Bill To")
    c.setFont("Helvetica", 9)
    for i, line in enumerate(BILL_TO):
        c.drawString(LEFT, 638 - 12 * i, line)

    y = 580
    c.setFont("Helvetica-Bold", 9)
    c.drawString(LEFT, y, "Description")
    c.drawRightString(360, y, "Qty")
    c.drawRightString(450, y, "Unit Price")
    c.drawRightString(RIGHT, y, "Amount")
    c.line(LEFT, y - 4, RIGHT, y - 4)
    c.setFont("Helvetica", 9)
    for line in inv.lines:
        y -= 16
        c.drawString(LEFT, y, line.description)
        c.drawRightString(360, y, qty(line.quantity))
        c.drawRightString(450, y, price(line.unit_price))
        c.drawRightString(RIGHT, y, money(line.line_total))
    c.line(LEFT, y - 6, RIGHT, y - 6)

    y -= 26
    for label, value in [("Subtotal", inv.subtotal), ("Tax", inv.tax), ("Total Due", inv.total)]:
        c.drawRightString(450, y, label)
        c.drawRightString(RIGHT, y, f"${money(value)}")
        y -= 14

    c.drawString(LEFT, 120, "Terms: Net 30. Thank you for your business.")
    if inv.bank_account:
        # No full stop after the account: an extractor might copy it as part of the number.
        c.drawString(LEFT, 106, f"Please remit payment to account: {inv.bank_account}")


def modern(c: Canvas, s: Scenario) -> None:
    """A modern design: big vendor name, two columns, quantity first, a payment box."""
    inv = s.invoice
    c.setFont("Helvetica-Bold", 18)
    c.drawString(LEFT, 736, inv.vendor_name)
    c.setFont("Helvetica", 9)
    c.drawString(LEFT, 720, s.vendor_address)

    c.setFont("Helvetica-Bold", 9)
    c.drawString(LEFT, 680, "BILLED TO")
    c.drawString(330, 680, "INVOICE DETAILS")
    c.setFont("Helvetica", 9)
    for i, line in enumerate(BILL_TO):
        c.drawString(LEFT, 666 - 12 * i, line)
    details = [f"Invoice # {inv.invoice_number}", f"Issued {inv.invoice_date.strftime('%d %b %Y')}"]
    if inv.po_number:
        details.append(f"Customer PO: {inv.po_number}")
    if inv.vendor_tax_id:
        details.append(f"EIN {inv.vendor_tax_id}")
    for i, text in enumerate(details):
        c.drawString(330, 666 - 12 * i, text)

    y = 590
    c.setFont("Helvetica-Bold", 9)
    c.drawString(LEFT, y, "QTY")
    c.drawString(100, y, "ITEM")
    c.drawRightString(460, y, "RATE")
    c.drawRightString(RIGHT, y, "LINE TOTAL")
    c.setFont("Helvetica", 9)
    for line in inv.lines:
        y -= 18
        c.drawString(LEFT, y, qty(line.quantity))
        c.drawString(100, y, line.description)
        c.drawRightString(460, y, price(line.unit_price))
        c.drawRightString(RIGHT, y, money(line.line_total))

    y -= 34
    totals = [
        ("Net", inv.subtotal),
        ("Sales tax", inv.tax),
        (f"Amount due ({inv.currency})", inv.total),
    ]
    for label, value in totals:
        c.drawString(360, y, label)
        c.drawRightString(RIGHT, y, money(value))
        y -= 14

    c.rect(LEFT, 90, RIGHT - LEFT, 44)
    c.setFont("Helvetica-Bold", 9)
    c.drawString(LEFT + 10, 120, "PAYMENT DETAILS")
    c.setFont("Helvetica", 9)
    if inv.bank_account:
        c.drawString(LEFT + 10, 104, f"Account no. {inv.bank_account}   |   Due within 30 days")


def compact(c: Canvas, s: Scenario) -> None:
    """A dense, plain-text style like a system printout: no table, one line per item."""
    inv = s.invoice
    c.setFont("Courier-Bold", 10)
    header = f"INV {inv.invoice_number}  |  {inv.invoice_date.isoformat()}"
    if inv.po_number:
        header += f"  |  REF {inv.po_number}"
    c.drawString(LEFT, 744, header)
    c.setFont("Courier", 9)
    lines = [f"FROM: {inv.vendor_name}, {s.vendor_address}"]
    if inv.vendor_tax_id:
        lines.append(f"TIN: {inv.vendor_tax_id}")
    lines.append(f"TO: {', '.join(BILL_TO)}")
    lines.append("")
    for item in inv.lines:
        lines.append(
            f"{qty(item.quantity)} x {item.description} @ {price(item.unit_price)}"
            f" = {money(item.line_total)}"
        )
    lines.append("")
    lines.append(f"SUBTOTAL {money(inv.subtotal)}   TAX {money(inv.tax)}")
    lines.append(f"TOTAL {inv.currency} {money(inv.total)}")
    if inv.bank_account:
        lines.append(f"PAY TO ACCT {inv.bank_account}  NET30")
    y = 724
    for text in lines:
        c.drawString(LEFT, y, text)
        y -= 13


LAYOUTS = {"classic": classic, "modern": modern, "compact": compact}


def render_invoice(scenario: Scenario) -> bytes:
    """The scenario's invoice as PDF bytes."""
    buffer = BytesIO()  # a file that lives in memory
    # invariant=1: leave out the creation time, so the same invoice always gives the same bytes.
    c = Canvas(buffer, pagesize=LETTER, invariant=1)
    c.setTitle(f"Invoice {scenario.invoice.invoice_number}")
    LAYOUTS[scenario.layout](c, scenario)
    c.showPage()
    c.save()
    return buffer.getvalue()


def write_pdfs(scenarios: list[Scenario], directory: Path = PDF_DIR) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    for old in directory.glob("*.pdf"):
        old.unlink()  # remove PDFs of scenarios that no longer exist
    for s in scenarios:
        (directory / f"{s.id}.pdf").write_bytes(render_invoice(s))


if __name__ == "__main__":
    scenarios = load_scenarios()
    write_pdfs(scenarios)
    print(f"Wrote {len(scenarios)} PDFs to {PDF_DIR}")
