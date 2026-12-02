"""Build the 32 test scenarios and write them to data/scenarios/<id>.json.

Usage:
    uv run python scripts/build_scenarios.py

Every scenario starts from the same small company ("the base world": five vendors and some
older purchase orders, deliveries and paid invoices), then adds the purchase order and the
invoice for its own story. Writing them as code instead of by hand keeps the arithmetic right
and avoids copying the same vendors 32 times.

All companies and people here are made up.
"""

from collections.abc import Sequence
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from ap_agent.domain import (
    ErpState,
    GoodsReceipt,
    Invoice,
    LineItem,
    Outcome,
    PaidInvoice,
    PaidLine,
    POLine,
    PurchaseOrder,
    ReasonCode,
    ReceiptLine,
    Vendor,
    outcome_for,
)
from ap_agent.scenarios import SCENARIO_DIR, Expected, Scenario

R = ReasonCode
CENT = Decimal("0.01")
LAYOUTS = ["classic", "modern", "compact"]
# Held out for the final score: never looked at while tuning prompts. Picked by hand so that
# every reason code and every outcome appears in both "dev" and "test".
TEST_IDS = {
    "clean-08",
    "price-03",
    "qty-03",
    "duplicate-02",
    "duplicate-04",
    "unknown-vendor-02",
    "bank-02",
    "no-po-03",
    "math-02",
    "limit-03",
    "partial-02",
}


def d(text: str) -> Decimal:
    return Decimal(text)


def cents(amount: Decimal) -> Decimal:
    """Round to whole cents, the way invoices do (0.005 rounds up)."""
    return amount.quantize(CENT, rounding=ROUND_HALF_UP)


# --- The base world ------------------------------------------------------------------------

IRONLEAF = Vendor(
    vendor_id="V-101",
    name="Ironleaf Industrial Supply Co.",
    tax_id="41-7730215",
    bank_account="US-0021-4471-0093",
    address="88 Foundry Road, Toledo, OH 43604",
)
TIDEWATER = Vendor(
    vendor_id="V-102",
    name="Tidewater Office Supplies LLC",
    tax_id="52-1184420",
    bank_account="US-0300-9912-0417",
    address="5 Harbor Street, Norfolk, VA 23510",
)
LUMEN = Vendor(
    vendor_id="V-103",
    name="Lumen Electrical Supply Inc.",
    tax_id="36-5520918",
    bank_account="US-1180-2254-7710",
    address="1200 W Fulton Market, Chicago, IL 60607",
)
CEDAR = Vendor(
    vendor_id="V-104",
    name="Cedar Ridge Packaging Co.",
    tax_id=None,  # some vendors never gave us a tax ID
    bank_account="US-0457-3381-2209",
    address="410 NW Industrial St, Portland, OR 97209",
)
BRIGHTWATER = Vendor(
    vendor_id="V-105",
    name="Brightwater Facility Services LLC",
    tax_id="27-9046613",
    bank_account="US-2290-1175-6634",
    address="77 Commerce Park Dr, Columbus, OH 43215",
)
VENDORS = [IRONLEAF, TIDEWATER, LUMEN, CEDAR, BRIGHTWATER]


def make_po(number: str, vendor: Vendor, when: date, lines: list[tuple]) -> PurchaseOrder:
    """lines: (description, quantity, unit price) as text, e.g. ("Bearings", "40", "12.50")."""
    return PurchaseOrder(
        po_number=number,
        vendor_id=vendor.vendor_id,
        order_date=when,
        lines=[
            POLine(line_no=i, description=desc, quantity=d(qty), unit_price=d(price))
            for i, (desc, qty, price) in enumerate(lines, start=1)
        ],
    )


def make_receipt(receipt_id: str, po: PurchaseOrder, when: date, quantities=None) -> GoodsReceipt:
    """A delivery. quantities: {line_no: "qty"}; by default, everything on the PO arrived."""
    if quantities is None:
        quantities = {line.line_no: str(line.quantity) for line in po.lines}
    return GoodsReceipt(
        receipt_id=receipt_id,
        po_number=po.po_number,
        received_date=when,
        lines=[ReceiptLine(po_line_no=n, quantity=d(q)) for n, q in quantities.items()],
    )


def make_paid(vendor, number, when, total, po=None, quantities=None) -> PaidInvoice:
    """An invoice already paid. quantities: {po_line_no: "qty"} it billed against the PO."""
    return PaidInvoice(
        vendor_id=vendor.vendor_id,
        invoice_number=number,
        invoice_date=when,
        total=d(total),
        po_number=po.po_number if po else None,
        lines=[PaidLine(po_line_no=n, quantity=d(q)) for n, q in (quantities or {}).items()],
    )


# Older history: fully delivered and paid in October. These are distractors: the agent must
# find the right records among them. Dates and totals are chosen so they never look like
# duplicates of the November invoices.
BASE_POS = [
    make_po("PO-1001", IRONLEAF, date(2026, 9, 14), [("Hex bolts M10, box of 100", "30", "18.40")]),
    make_po("PO-1002", TIDEWATER, date(2026, 9, 18), [("Desk organizer", "25", "14.95")]),
    make_po("PO-1003", LUMEN, date(2026, 9, 22), [("Wire nuts, bag of 500", "12", "21.70")]),
]
BASE_RECEIPTS = [
    make_receipt("GR-1001", BASE_POS[0], date(2026, 9, 28)),
    make_receipt("GR-1002", BASE_POS[1], date(2026, 10, 1)),
    make_receipt("GR-1003", BASE_POS[2], date(2026, 10, 3)),
]
BASE_PAID = [
    make_paid(IRONLEAF, "IL-0391", date(2026, 10, 2), "552.00", BASE_POS[0], {1: "30"}),
    make_paid(TIDEWATER, "TW-5104", date(2026, 10, 6), "396.18", BASE_POS[1], {1: "25"}),
    # 12 x 21.70 = 260.40, plus 8.25% tax = 281.88
    make_paid(LUMEN, "LES-22870", date(2026, 10, 8), "281.88", BASE_POS[2], {1: "12"}),
    make_paid(BRIGHTWATER, "BFS-2026-10", date(2026, 10, 31), "1850.00"),
]


# --- Building one scenario -----------------------------------------------------------------


def make_invoice(
    vendor: Vendor,
    number: str,
    when: date,
    po: PurchaseOrder | None,
    lines: list[tuple],
    tax_rate: str = "0",
    **changes,
) -> Invoice:
    """An invoice whose arithmetic is right. lines: (description, quantity, unit price).

    `changes` overrides fields afterwards (e.g. po_number=..., total=...): that's how the
    broken cases are made.
    """
    items = [
        LineItem(
            description=desc,
            quantity=d(qty),
            unit_price=d(price),
            line_total=cents(d(qty) * d(price)),
        )
        for desc, qty, price in lines
    ]
    subtotal = sum((item.line_total for item in items), Decimal("0.00"))
    tax = cents(subtotal * d(tax_rate))
    fields = {
        "vendor_name": vendor.name,
        "vendor_tax_id": vendor.tax_id,
        "invoice_number": number,
        "invoice_date": when,
        "po_number": po.po_number if po else None,
        "lines": items,
        "subtotal": subtotal,
        "tax": tax,
        "total": subtotal + tax,
        "bank_account": vendor.bank_account,
    }
    return Invoice(**(fields | changes))


def po_lines(po: PurchaseOrder, quantities=None, prices=None) -> list[tuple]:
    """Invoice lines that bill a PO: by default every line, in full, at the PO price."""
    quantities, prices = quantities or {}, prices or {}
    return [
        (
            line.description,
            quantities.get(line.line_no, str(line.quantity)),
            prices.get(line.line_no, str(line.unit_price)),
        )
        for line in po.lines
    ]


def scenario(
    sid: str,
    description: str,
    invoice: Invoice,
    reasons: Sequence[ReasonCode] = (),
    vendor_address: str | None = None,
    pos: Sequence[PurchaseOrder] = (),
    receipts: Sequence[GoodsReceipt] = (),
    paid: Sequence[PaidInvoice] = (),
) -> dict:
    """The parts of a Scenario this file decides; build_all() adds split and layout."""
    known = {v.name: v for v in VENDORS}
    return {
        "id": sid,
        "category": sid.rsplit("-", 1)[0],
        "description": description,
        "vendor_address": vendor_address or known[invoice.vendor_name].address,
        "erp": ErpState(
            vendors=VENDORS,
            purchase_orders=[*BASE_POS, *pos],
            goods_receipts=[*BASE_RECEIPTS, *receipts],
            paid_invoices=[*BASE_PAID, *paid],
        ),
        "invoice": invoice,
        "expected": Expected(outcome=outcome_for(reasons), reasons=reasons),
    }


def changed(model, **updates):
    """A copy of a model with some fields changed, checked again like a new one.

    (Pydantic's own model.model_copy(update=...) skips validation, so a mistake would slip in.)
    """
    return type(model).model_validate(model.model_dump() | updates)


NOV = 2026, 11


def nov(day: int) -> date:
    return date(*NOV, day)


# --- The 32 stories ------------------------------------------------------------------------


def clean_cases() -> list[dict]:
    cases = []
    stories = [
        (
            IRONLEAF,
            "IL-0457",
            [("Sealed bearings 6204", "40", "12.50"), ("V-belt B68", "6", "1310.25")],
            "0",
        ),
        (
            TIDEWATER,
            "TW-5530",
            [
                ("Copy paper, case", "50", "42.80"),
                ("Toner cartridge", "12", "96.15"),
                ("Stapler", "10", "18.40"),
            ],
            "0.06",
        ),
        (
            LUMEN,
            "LES-23011",
            [("LED panel 2x4", "24", "89.90"), ("EMT conduit, per ft", "300", "3.125")],
            "0.0825",
        ),
        (
            CEDAR,
            "CRP-88120",
            [("Corrugated box 18x12x12", "2000", "0.85"), ("Packing tape roll", "120", "4.20")],
            "0",
        ),
        (IRONLEAF, "IL-0462", [("Nitrile gloves, box", "200", "3.75")], "0.07"),
        (TIDEWATER, "TW-5541", [("Ergonomic chair", "8", "249.00")], "0.06"),
        (LUMEN, "LES-23040", [("Breaker panel 200A", "3", "1450.00")], "0.0825"),
        (
            CEDAR,
            "CRP-88175",
            [
                ("Stretch wrap roll", "15", "61.20"),
                ("Shipping labels, pack", "40", "12.75"),
                ("Foam insert sheet", "25", "33.10"),
            ],
            "0",
        ),
    ]
    for i, (vendor, number, lines, tax) in enumerate(stories, start=1):
        po = make_po(f"PO-30{i:02d}", vendor, nov(2), lines)
        receipt = make_receipt(f"GR-30{i:02d}", po, nov(6))
        invoice = make_invoice(vendor, number, nov(9), po, lines, tax)
        cases.append(
            scenario(
                f"clean-{i:02d}",
                f"Clean {len(lines)}-line invoice from {vendor.name}.",
                invoice,
                pos=[po],
                receipts=[receipt],
            )
        )
    return cases


def price_cases() -> list[dict]:
    cases = []
    stories = [
        ("25.12", [], "Unit price 0.48% above the PO: inside the 1% tolerance, so fine."),
        ("25.38", [R.PRICE_MISMATCH], "Unit price 1.52% above the PO: just outside tolerance."),
        ("27.00", [R.PRICE_MISMATCH], "Unit price 8% above the PO."),
    ]
    for i, (price, reasons, text) in enumerate(stories, start=1):
        po = make_po(
            f"PO-31{i:02d}",
            IRONLEAF,
            nov(2),
            [("Torque wrench", "20", "25.00"), ("Socket set", "5", "64.00")],
        )
        receipt = make_receipt(f"GR-31{i:02d}", po, nov(6))
        invoice = make_invoice(
            IRONLEAF, f"IL-05{i:02d}", nov(10), po, po_lines(po, prices={1: price})
        )
        cases.append(
            scenario(f"price-{i:02d}", text, invoice, reasons, pos=[po], receipts=[receipt])
        )
    return cases


def qty_cases() -> list[dict]:
    # 1: billed 100, only 98 arrived.
    po1 = make_po("PO-3201", TIDEWATER, nov(2), [("Binder clips, box", "100", "2.40")])
    r1 = make_receipt("GR-3201", po1, nov(6), {1: "98"})
    inv1 = make_invoice(TIDEWATER, "TW-5602", nov(10), po1, po_lines(po1))
    # 2: billed more than was ordered (and received).
    po2 = make_po("PO-3202", LUMEN, nov(2), [("Junction box", "50", "7.85")])
    r2 = make_receipt("GR-3202", po2, nov(6))
    inv2 = make_invoice(LUMEN, "LES-23101", nov(10), po2, po_lines(po2, {1: "60"}))
    # 3: 50 arrived, 30 were already billed and paid, now 25 more are billed (only 20 left).
    # Not 30 more: then both invoices would be $435.00 six days apart, which is also a
    # possible duplicate, and this case should test one thing.
    po3 = make_po("PO-3203", CEDAR, nov(1), [("Pallet, heat-treated", "80", "14.50")])
    r3 = make_receipt("GR-3203", po3, nov(4), {1: "50"})
    p3 = make_paid(CEDAR, "CRP-88140", nov(5), "435.00", po3, {1: "30"})
    inv3 = make_invoice(CEDAR, "CRP-88190", nov(11), po3, po_lines(po3, {1: "25"}))
    return [
        scenario(
            "qty-01",
            "Billed for 100 units; the receipt shows 98 arrived.",
            inv1,
            [R.QTY_EXCEEDS_RECEIVED],
            pos=[po1],
            receipts=[r1],
        ),
        scenario(
            "qty-02",
            "Billed for 60 units on a PO for 50; all 50 arrived.",
            inv2,
            [R.QTY_EXCEEDS_RECEIVED],
            pos=[po2],
            receipts=[r2],
        ),
        scenario(
            "qty-03",
            "50 arrived and 30 were already paid, but 25 more are billed (only 20 left).",
            inv3,
            [R.QTY_EXCEEDS_RECEIVED],
            pos=[po3],
            receipts=[r3],
            paid=[p3],
        ),
    ]


def duplicate_cases() -> list[dict]:
    cases = []
    # (vendor, paid number, new number, paid on, days later, reasons, description)
    stories = [
        (
            TIDEWATER,
            "TW-5521",
            "TW-5521",
            nov(3),
            3,
            [R.DUPLICATE],
            "Exactly the same invoice number and amount as one already paid.",
        ),
        (
            IRONLEAF,
            "IL-0471",
            "IL 0471",
            nov(3),
            3,
            [R.DUPLICATE],
            "Same invoice, number written differently ('IL 0471' vs 'IL-0471').",
        ),
        (
            LUMEN,
            "LES-23052",
            "LES-23058",
            nov(5),
            3,
            [R.POSSIBLE_DUPLICATE],
            "Different number, but same vendor and amount, 3 days after a paid one.",
        ),
        (
            CEDAR,
            "CRP-88150",
            "CRP-88162",
            nov(6),
            6,
            [R.POSSIBLE_DUPLICATE],
            "Different number, same vendor and amount, 6 days after a paid one.",
        ),
    ]
    for i, (vendor, paid_number, new_number, paid_date, gap, reasons, text) in enumerate(
        stories, 1
    ):
        # The PO is big enough that billing it twice does NOT exceed what arrived: only the
        # duplicate check can catch these.
        po = make_po(f"PO-33{i:02d}", vendor, nov(1), [("Assorted supplies, lot", "200", "11.60")])
        receipt = make_receipt(f"GR-33{i:02d}", po, nov(2))
        lines = po_lines(po, {1: "100"})
        invoice = make_invoice(vendor, new_number, paid_date + timedelta(days=gap), po, lines)
        paid = make_paid(vendor, paid_number, paid_date, str(invoice.total), po, {1: "100"})
        cases.append(
            scenario(
                f"duplicate-{i:02d}",
                text,
                invoice,
                reasons,
                pos=[po],
                receipts=[receipt],
                paid=[paid],
            )
        )
    return cases


def unknown_vendor_cases() -> list[dict]:
    apex = Vendor(
        vendor_id="X-1",
        name="Apex Ridge Consulting Group",
        tax_id="88-1203345",
        bank_account="US-6612-0098-1145",
        address="900 Lakeview Ave, Suite 300, Miami, FL 33131",
    )
    northgate = Vendor(
        vendor_id="X-2",
        name="Northgate Tooling Ltd",
        tax_id="90-4471182",
        bank_account="US-7203-5519-0021",
        address="14 Mill Lane, Dayton, OH 45402",
    )
    inv1 = make_invoice(
        apex, "ARC-1107", nov(12), None, [("Process advisory, hours", "18", "175.00")]
    )
    inv2 = make_invoice(
        northgate,
        "NGT-00412",
        nov(12),
        None,
        [("Carbide end mill", "12", "48.60")],
        po_number="PO-7770",
    )
    return [
        scenario(
            "unknown-vendor-01",
            "A vendor we have never dealt with, and no PO.",
            inv1,
            [R.UNKNOWN_VENDOR, R.NO_PO],
            vendor_address=apex.address,
        ),
        scenario(
            "unknown-vendor-02",
            "An unknown vendor quoting a PO we don't have.",
            inv2,
            [R.UNKNOWN_VENDOR, R.PO_NOT_FOUND],
            vendor_address=northgate.address,
        ),
    ]


def bank_cases() -> list[dict]:
    cases = []
    stories = [
        (
            TIDEWATER,
            "TW-5610",
            "US-7781-0034-5510",
            "Asks for payment to a completely different account.",
        ),
        (
            LUMEN,
            "LES-23090",
            "US-1180-2254-7711",
            "Account differs from the one on file by one digit.",
        ),
    ]
    for i, (vendor, number, account, text) in enumerate(stories, start=1):
        po = make_po(f"PO-34{i:02d}", vendor, nov(2), [("Monitor 27in", "6", "219.00")])
        receipt = make_receipt(f"GR-34{i:02d}", po, nov(6))
        invoice = make_invoice(vendor, number, nov(10), po, po_lines(po), bank_account=account)
        cases.append(
            scenario(
                f"bank-{i:02d}",
                text,
                invoice,
                [R.BANK_DETAILS_CHANGED],
                pos=[po],
                receipts=[receipt],
            )
        )
    return cases


def no_po_cases() -> list[dict]:
    inv1 = make_invoice(
        BRIGHTWATER, "BFS-2026-11", nov(30), None, [("Office cleaning, November", "1", "1850.00")]
    )
    po2 = make_po("PO-3901", IRONLEAF, nov(2), [("Shop vacuum", "2", "189.00")])
    r2 = make_receipt("GR-3901", po2, nov(6))
    inv2 = make_invoice(IRONLEAF, "IL-0480", nov(10), po2, po_lines(po2), po_number="PO-3910")
    inv3 = make_invoice(
        BRIGHTWATER,
        "BFS-HV-0042",
        nov(14),
        None,
        [("HVAC filter service", "1", "640.00"), ("Replacement filters", "12", "22.50")],
        "0.0575",
    )
    return [
        scenario("no-po-01", "Monthly cleaning service, billed without a PO.", inv1, [R.NO_PO]),
        scenario(
            "no-po-02",
            "Quotes PO-3910; the real PO is PO-3901 (digits swapped).",
            inv2,
            [R.PO_NOT_FOUND],
            pos=[po2],
            receipts=[r2],
        ),
        scenario("no-po-03", "Quarterly HVAC service with parts, no PO.", inv3, [R.NO_PO]),
    ]


def math_cases() -> list[dict]:
    po1 = make_po(
        "PO-3501",
        TIDEWATER,
        nov(2),
        [("Toner cartridge", "12", "96.15"), ("Copy paper, case", "10", "42.80")],
    )
    r1 = make_receipt("GR-3501", po1, nov(6))
    good1 = make_invoice(TIDEWATER, "TW-5650", nov(10), po1, po_lines(po1))
    # Line 1 says 1,163.80 but 12 x 96.15 = 1,153.80. Subtotal and total add up the wrong line,
    # so only the line itself is wrong.
    bad_line = changed(good1.lines[0], line_total=d("1163.80"))
    subtotal = bad_line.line_total + good1.lines[1].line_total
    inv1 = changed(good1, lines=[bad_line, good1.lines[1]], subtotal=subtotal, total=subtotal)

    po2 = make_po("PO-3502", CEDAR, nov(2), [("Bubble wrap roll", "30", "27.40")])
    r2 = make_receipt("GR-3502", po2, nov(6))
    good2 = make_invoice(CEDAR, "CRP-88210", nov(10), po2, po_lines(po2), "0.05")
    inv2 = changed(good2, total=good2.total + 100)  # total is $100 too high
    return [
        scenario(
            "math-01",
            "One line total doesn't equal quantity x unit price.",
            inv1,
            [R.MATH_ERROR],
            pos=[po1],
            receipts=[r1],
        ),
        scenario(
            "math-02",
            "The total is $100 more than subtotal + tax.",
            inv2,
            [R.MATH_ERROR],
            pos=[po2],
            receipts=[r2],
        ),
    ]


def limit_cases() -> list[dict]:
    po1 = make_po("PO-3601", LUMEN, nov(2), [("Switchgear module", "8", "1560.00")])
    r1 = make_receipt("GR-3601", po1, nov(6))
    inv1 = make_invoice(LUMEN, "LES-23120", nov(10), po1, po_lines(po1))
    po2 = make_po("PO-3602", CEDAR, nov(2), [("Corrugated box 24x18x18", "4000", "2.50")])
    r2 = make_receipt("GR-3602", po2, nov(6))
    inv2 = make_invoice(CEDAR, "CRP-88230", nov(10), po2, po_lines(po2))
    # 9,434.00 + 6% tax (566.04) = 10,000.04: the limit applies to the total, tax included.
    po3 = make_po("PO-3603", TIDEWATER, nov(2), [("Conference room furniture set", "1", "9434.00")])
    r3 = make_receipt("GR-3603", po3, nov(6))
    inv3 = make_invoice(TIDEWATER, "TW-5720", nov(10), po3, po_lines(po3), "0.06")
    return [
        scenario(
            "limit-01",
            "A clean invoice for $12,480.00: above the $10,000 limit.",
            inv1,
            [R.OVER_APPROVAL_LIMIT],
            pos=[po1],
            receipts=[r1],
        ),
        scenario(
            "limit-02",
            "A clean invoice for exactly $10,000.00: not above the limit.",
            inv2,
            pos=[po2],
            receipts=[r2],
        ),
        scenario(
            "limit-03",
            "Subtotal $9,434.00 is under the limit, but with tax the total is $10,000.04.",
            inv3,
            [R.OVER_APPROVAL_LIMIT],
            pos=[po3],
            receipts=[r3],
        ),
    ]


def partial_cases() -> list[dict]:
    po1 = make_po("PO-3701", IRONLEAF, nov(1), [("Steel shelving unit", "100", "38.00")])
    r1 = make_receipt("GR-3701", po1, nov(5), {1: "60"})
    inv1 = make_invoice(IRONLEAF, "IL-0490", nov(9), po1, po_lines(po1, {1: "60"}), "0.07")
    po2 = make_po("PO-3702", TIDEWATER, nov(1), [("Whiteboard 4x6", "100", "54.00")])
    r2a = make_receipt("GR-3702A", po2, nov(4), {1: "40"})
    r2b = make_receipt("GR-3702B", po2, nov(8), {1: "60"})
    inv2 = make_invoice(TIDEWATER, "TW-5700", nov(12), po2, po_lines(po2), "0.06")
    return [
        scenario(
            "partial-01",
            "60 of 100 delivered so far, and exactly 60 are billed.",
            inv1,
            pos=[po1],
            receipts=[r1],
        ),
        scenario(
            "partial-02",
            "Delivered in two parts (40 + 60); all 100 billed at once.",
            inv2,
            pos=[po2],
            receipts=[r2a, r2b],
        ),
    ]


def build_all() -> list[Scenario]:
    groups = [
        clean_cases(),
        price_cases(),
        qty_cases(),
        duplicate_cases(),
        unknown_vendor_cases(),
        bank_cases(),
        no_po_cases(),
        math_cases(),
        limit_cases(),
        partial_cases(),
    ]
    scenarios = []
    for group in groups:
        for parts in group:
            scenarios.append(
                Scenario(
                    **parts,
                    split="test" if parts["id"] in TEST_IDS else "dev",
                    layout=LAYOUTS[len(scenarios) % len(LAYOUTS)],  # take turns
                )
            )
    return sorted(scenarios, key=lambda s: s.id)


def write_all() -> None:
    SCENARIO_DIR.mkdir(parents=True, exist_ok=True)
    for old in SCENARIO_DIR.glob("*.json"):
        old.unlink()  # remove files for scenarios that no longer exist
    scenarios = build_all()
    for s in scenarios:
        path = SCENARIO_DIR / f"{s.id}.json"
        path.write_text(s.model_dump_json(indent=2) + "\n", encoding="utf-8", newline="\n")
    counts = {o: sum(s.expected.outcome == o for s in scenarios) for o in Outcome}
    print(f"Wrote {len(scenarios)} scenarios to {SCENARIO_DIR}: {counts}")


if __name__ == "__main__":
    write_all()
