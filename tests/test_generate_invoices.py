"""Tests for the invoice PDF generator. We read each PDF back with pypdf, the same library the
agent will use in milestone 4, so "it rendered" also means "its text can be read"."""

from decimal import Decimal
from io import BytesIO

import pytest
from pypdf import PdfReader

from ap_agent.scenarios import load_scenarios
from scripts.generate_invoices import qty, render_invoice, write_pdfs

SCENARIOS = {s.id: s for s in load_scenarios()}
# clean-01/02/03 use the classic, modern and compact layouts, all with totals over $1,000.
ONE_PER_LAYOUT = [SCENARIOS["clean-01"], SCENARIOS["clean-02"], SCENARIOS["clean-03"]]
NO_PO = SCENARIOS["no-po-01"]


def pdf_text(pdf: bytes) -> str:
    return "\n".join(page.extract_text() for page in PdfReader(BytesIO(pdf)).pages)


def test_the_examples_cover_all_three_layouts():
    assert {s.layout for s in ONE_PER_LAYOUT} == {"classic", "modern", "compact"}


@pytest.mark.parametrize("s", [*ONE_PER_LAYOUT, NO_PO], ids=lambda s: f"{s.layout}-{s.id}")
def test_every_important_field_can_be_read_back(s):
    text = pdf_text(render_invoice(s))
    inv = s.invoice

    assert inv.vendor_name in text
    assert inv.invoice_number in text
    assert inv.bank_account in text
    for line in inv.lines:
        assert line.description in text
        assert f"{line.line_total:,.2f}" in text
    assert f"{inv.subtotal:,.2f}" in text
    assert f"{inv.tax:,.2f}" in text
    if inv.po_number:
        assert inv.po_number in text


def test_words_are_not_glued_together():
    # pypdf joins text drawn on the same line. Two things side by side at one height can come
    # out as one word ("INVOICEIronleaf"), which would confuse the extraction step.
    text = pdf_text(render_invoice(SCENARIOS["clean-01"]))

    assert "INVOICE" + SCENARIOS["clean-01"].invoice.vendor_name not in text
    assert SCENARIOS["clean-01"].invoice.vendor_name in text.splitlines()


@pytest.mark.parametrize("s", [*ONE_PER_LAYOUT, NO_PO], ids=lambda s: f"{s.layout}-{s.id}")
def test_total_is_printed_on_its_own_labelled_line(s):
    lines = pdf_text(render_invoice(s)).lower().splitlines()
    total = f"{s.invoice.total:,.2f}"

    total_lines = [
        line
        for line in lines
        if total in line and ("total" in line or "amount due" in line) and "subtotal" not in line
    ]
    assert total_lines, f"no line shows the total {total}"


# One taxed invoice per layout: with tax, subtotal and total differ, so mixing them up shows.
TAXED = [SCENARIOS["clean-07"], SCENARIOS["clean-02"], SCENARIOS["clean-03"]]


def test_the_taxed_examples_cover_all_three_layouts():
    assert {s.layout for s in TAXED} == {"classic", "modern", "compact"}
    assert all(s.invoice.tax > 0 for s in TAXED)


@pytest.mark.parametrize("s", TAXED, ids=lambda s: s.layout)
def test_subtotal_and_tax_are_printed_on_labelled_lines(s):
    lines = pdf_text(render_invoice(s)).lower().splitlines()
    subtotal, tax = f"{s.invoice.subtotal:,.2f}", f"{s.invoice.tax:,.2f}"

    assert any(subtotal in line and ("subtotal" in line or "net" in line) for line in lines)
    assert any(tax in line and "tax" in line for line in lines)


def test_missing_po_is_left_out_not_printed_as_none():
    text = pdf_text(render_invoice(NO_PO))

    assert "None" not in text


def test_three_layouts_really_look_different():
    texts = [pdf_text(render_invoice(s)) for s in ONE_PER_LAYOUT]
    first_lines = {t.splitlines()[0] for t in texts}

    assert len(first_lines) == 3


def test_rendering_is_repeatable():
    pdf = render_invoice(ONE_PER_LAYOUT[0])

    assert render_invoice(ONE_PER_LAYOUT[0]) == pdf  # byte for byte
    # Two renders in the same second would match anyway, so also check the PDF doesn't
    # record "now": reportlab's invariant mode stamps a fixed date in the year 2000.
    assert PdfReader(BytesIO(pdf)).metadata.creation_date.year == 2000


def test_write_pdfs_makes_one_file_per_scenario(tmp_path):
    (tmp_path / "deleted-scenario.pdf").write_bytes(b"old")  # left over from an earlier run

    write_pdfs(list(SCENARIOS.values()), tmp_path)

    assert sorted(p.stem for p in tmp_path.glob("*.pdf")) == sorted(SCENARIOS)


@pytest.mark.parametrize(("amount", "shown"), [("100", "100"), ("1E+2", "100"), ("2.5", "2.5")])
def test_quantities_print_as_plain_numbers(amount, shown):
    assert qty(Decimal(amount)) == shown
