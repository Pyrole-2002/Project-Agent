# Milestone 2: Domain Models, Mock ERP, Synthetic Invoices — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans. Owner chose native execution. Steps use checkbox (`- [ ]`) syntax.

**Goal:** Typed domain models for invoices and ERP records, a SQLite mock ERP that can be seeded from data, and 30 labelled test scenarios with each invoice rendered as a PDF in one of 3 layouts.

**Architecture:** `domain.py` holds Pydantic models (frozen, `extra="forbid"`, money as `Decimal`) plus the `Outcome` and `ReasonCode` enums and `outcome_for(reasons)`. `erp/db.py` creates the SQLite schema and exposes read-only query functions that return domain models. `erp/seed.py` loads an `ErpState` into a connection inside one transaction. `scenarios.py` defines `Scenario` and loads `data/scenarios/*.json`. `scripts/build_scenarios.py` defines the 30 cases in Python (shared base world plus variations) and writes the JSON. `scripts/generate_invoices.py` renders PDFs with reportlab. `ap scenarios` lists them.

**Tech Stack:** Pydantic v2, `decimal.Decimal`, `enum.StrEnum`, sqlite3 (standard library, parameterized SQL, no ORM), reportlab (dev), pypdf (main; needed by ingest in M4).

**Spec:** `docs/design/2026-11-30-ap-invoice-agent-design.md` §5.2, §5.5 (reason codes), §5.10, §8.

## Global Constraints

- Money and quantities are `Decimal`, never `float`. Totals have at most 2 decimal places; unit prices at most 4.
- SQLite stores Decimals as TEXT and dates as ISO TEXT; foreign keys ON; every query uses `?` parameters.
- Domain models are frozen with `extra="forbid"`.
- Schema validation checks **shape only**. An invoice whose arithmetic is wrong is still a valid `Invoice` (detecting it is M3's job).
- Currency is a 3-letter code (default `USD`); non-USD handling is M6.
- Approval limit used for labels: total **above** $10,000.00 (exactly $10,000.00 is not above).
- Price tolerance used for labels: ±1% of the PO unit price.
- Generated PDFs are reproducible (reportlab `invariant=1`) and git-ignored (`data/invoices/`); scenario JSON is committed.
- Claude never runs git; no co-author lines in commit messages.

## Labelling rules (Claude's calls, needed so labels are consistent)

| Reason | Implies | Why |
|---|---|---|
| PRICE_MISMATCH, QTY_EXCEEDS_RECEIVED, DUPLICATE, POSSIBLE_DUPLICATE, PO_NOT_FOUND, MATH_ERROR | FLAGGED | a specific defect was found |
| UNKNOWN_VENDOR, BANK_DETAILS_CHANGED, NO_PO, OVER_APPROVAL_LIMIT, EXTRACTION_FAILED, UNREADABLE | NEEDS_REVIEW | no defect proven, but a human must decide |

`outcome_for(reasons)`: any FLAGGED-type reason → FLAGGED; else any reason → NEEDS_REVIEW; else APPROVED.

Duplicates: same vendor + same invoice number after normalization (case, spaces, dashes) → DUPLICATE. Different number but same vendor, same total, dates within 7 days → POSSIBLE_DUPLICATE.

## Review Focus

1. **Float drift in money** (`0.1 + 0.2`): JSON round-trips and SQLite round-trips must return identical Decimals. Tested in Tasks 1 and 2.
2. **SQL injection through an ID** (`PO-1' OR '1'='1`): must find nothing. Tested in Task 2.
3. **Half-seeded database** when one record is bad: the seed must be all-or-nothing. Tested in Task 2.
4. **Mislabelled scenario** (outcome doesn't follow from reasons, or arithmetic broken by accident in a non-math case): tested in Task 3.
5. **PDF text not extractable**, or a layout drops a field: tested in Task 4 with pypdf.

---

### Task 1: Domain models (`src/ap_agent/domain.py`)

**Produces:**
- `Outcome(StrEnum)`: APPROVED, FLAGGED, NEEDS_REVIEW
- `ReasonCode(StrEnum)`: the 12 codes from spec §5.5
- `REASON_OUTCOME: dict[ReasonCode, Outcome]` (table above); `outcome_for(reasons: Iterable[ReasonCode]) -> Outcome`
- `Money = Annotated[Decimal, Field(decimal_places=2)]`; `LineItem(description, quantity > 0, unit_price >= 0 (≤4 dp), line_total: Money)`
- `Invoice(vendor_name, vendor_tax_id | None, invoice_number, invoice_date: date, po_number | None, currency = "USD" (^[A-Z]{3}$), lines (min 1), subtotal, tax, total: Money, bank_account | None)`
- `Vendor(vendor_id, name, tax_id | None, bank_account, address)`; `POLine(line_no ≥ 1, description, quantity > 0, unit_price ≥ 0)`; `PurchaseOrder(po_number, vendor_id, order_date, lines min 1)`; `ReceiptLine(po_line_no, quantity > 0)`; `GoodsReceipt(receipt_id, po_number, received_date, lines min 1)`; `PaidLine(po_line_no, quantity > 0)`; `PaidInvoice(vendor_id, invoice_number, invoice_date, total, po_number | None, lines: list[PaidLine] = [])`
- `ErpState(vendors, purchase_orders, goods_receipts, paid_invoices)` (each defaults to `[]`)
- Strings are stripped; required strings must be non-empty.

**Tests (`tests/test_domain.py`):** valid invoice parses; rejects: no lines, quantity 0, negative price, total with 3 decimals, currency `usd`/`US`, unknown field, blank invoice number; accepts an invoice whose total is wrong; is frozen; `"0.10"` + `"0.20"` from JSON adds to exactly `0.30`; JSON round-trip is lossless; `outcome_for` for empty / review-only / mixed reasons; every `ReasonCode` is in `REASON_OUTCOME`.

### Task 2: Mock ERP (`src/ap_agent/erp/db.py`, `src/ap_agent/erp/seed.py`)

**Produces:** `connect(path: str | Path = ":memory:") -> sqlite3.Connection` (creates tables, foreign keys on, rows by column name); `seed(conn, erp: ErpState) -> None` (one transaction); `list_vendors(conn) -> list[Vendor]`; `get_vendor(conn, vendor_id) -> Vendor | None`; `get_purchase_order(conn, po_number) -> PurchaseOrder | None`; `get_goods_receipts(conn, po_number) -> list[GoodsReceipt]`; `get_paid_invoices(conn, vendor_id) -> list[PaidInvoice]`.

Tables: `vendors`, `purchase_orders`, `po_lines`, `goods_receipts`, `receipt_lines`, `paid_invoices`, `paid_invoice_lines`.

**Tests (`tests/test_erp.py`):** seeded records read back equal to the originals (round-trip); missing IDs → `None` / `[]`; several receipts per PO, in date order; injection string finds nothing; a receipt for an unknown PO raises `sqlite3.IntegrityError` **and leaves no rows from that seed**; Decimal `1310.25` and `0.1` stored exactly; a file database persists across connections (`tmp_path`).

### Task 3: Scenarios (`src/ap_agent/scenarios.py`, `scripts/build_scenarios.py`, `data/scenarios/*.json`)

**Produces:** `Expected(outcome, reasons)` with a validator `outcome == outcome_for(reasons)`; `Scenario(id, category, split: "dev"|"test", layout: "classic"|"modern"|"compact", description, vendor_address, erp: ErpState, invoice: Invoice, expected)`; `SCENARIO_DIR`; `load_scenarios(directory=SCENARIO_DIR) -> list[Scenario]` sorted by id; `build_all() -> list[Scenario]` in the script; running the script writes one JSON per scenario.

The 30 cases (spec §5.10): clean 8, price 3 (+0.5% approved, +1.5% and +8% flagged), qty 3 (over received, over PO, over received minus already-paid), duplicate 3 (exact, normalized number, possible duplicate), unknown vendor 2, bank changed 2 (different account, one digit), no PO / not found 3, math 2 (line total, grand total), over limit 2 ($12,480 review; exactly $10,000.00 approved), partial delivery 2. The last case of each category is `test`, the rest `dev`. Layouts rotate.

**Tests (`tests/test_scenarios.py`):** 30 scenarios, unique ids, category counts as above; ~10 test cases; all 3 outcomes and all layouts appear; a mislabelled `Expected` is rejected; arithmetic is correct in every scenario that doesn't expect MATH_ERROR; every scenario seeds into a fresh ERP; the committed JSON equals what `build_all()` produces (stale-file check).

### Task 4: PDF generator (`scripts/generate_invoices.py`) and `ap scenarios`

**Produces:** `render_invoice(scenario: Scenario) -> bytes`; running the script writes `data/invoices/<id>.pdf` for all scenarios. `ap scenarios` prints id, split, expected outcome, reasons, description.

**Tests (`tests/test_generate_invoices.py`, `tests/test_cli.py`):** for one scenario per layout, pypdf extracts text containing the vendor name, invoice number, PO number (when present), and the total as printed; rendering twice gives identical bytes; `ap scenarios` lists 30 rows and shows `clean-01`.

### Task 5: Review and docs

Fresh reviewer subagent, mutation check, fixes test-first; LEARNING Entry 9 in Entry 7's gentle style; PROJECT_LOG; README; git commands for the owner.

## Changes after review (2026-12-02)

The plan above is kept as written. A fresh reviewer and a mutation check led to these changes:

- **Label fix.** qty-03 billed 30 more pallets at $435.00, six days after a paid $435.00 invoice: that is also a POSSIBLE_DUPLICATE, which the label missed. It now bills 25 ($362.50), so it tests one thing.
- **Wider label audit.** `tests/test_scenarios.py` now rechecks the duplicate, possible-duplicate, 1% price and quantity rules by brute force on every scenario (it caught the qty-03 mistake when run against the old data).
- **32 scenarios, chosen split.** Added duplicate-04 (possible duplicate, 6 days apart) and limit-03 (subtotal $9,434.00 under the limit, total with tax $10,000.04 over it). The split is now an explicit list (`TEST_IDS`, 11 test / 21 dev) instead of "last of each category", and a test checks that every reason and outcome used appears in both splits.
- **Money has one spelling.** `Money` is quantized to 2 decimals ("541.2" and "5.412E+2" become "541.20"; "-0.00" becomes "0.00") so SQL `WHERE total = ?` matches. Money is also never negative (credit notes are out of scope).
- **Deeply frozen.** `frozen=True` only blocks `record.x = ...`; lists inside could still be appended to. All lists in the models are now tuples. The builder uses a `changed()` helper (validate again) instead of `model_copy(update=...)`, which skips validation.
- **Smaller checks.** Blank optional text ("", "  ") means None; line numbers can't repeat within a PO, receipt or paid invoice; a paid invoice's lines need a `po_number`.
- **PDFs.** In the classic layout, "INVOICE" and the vendor name were read back as one word; they are now 24pt apart. No full stop after the bank account. Quantities never print as "1E+2". `write_pdfs` removes PDFs of deleted scenarios. Tests also read back the subtotal and tax.
- **Data fix.** Base paid invoice LES-22870 is $281.88 (260.40 + 8.25% tax), not $281.92.
