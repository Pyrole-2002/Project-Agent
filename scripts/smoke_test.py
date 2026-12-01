"""Model bake-off: score local models on the skills our agent needs.

Usage:
    uv run python scripts/smoke_test.py qwen3:14b qwen3.5:9b gpt-oss:20b --runs 3

Each model first gets one untimed warm-up call, because the first call also loads the model
into GPU memory and would make the timings unfair. Then each check runs `--runs` times and a
Markdown table is printed. The checks:
  - chat:       follows a simple instruction ("reply with exactly: pong")
  - tool:       calls the one available tool with the right arguments
  - pick tool:  chooses the right tool out of four and copies IDs exactly
  - next step:  continues a conversation: after one tool result, calls the next right tool
  - no tool:    answers directly when no tool is needed
  - json:       returns JSON matching a schema (response_format). The prompt never says "JSON",
                so passing suggests the server enforced the schema (spec section 8)
  - messy json: extracts an untidy invoice without inventing the missing PO number
"""

import argparse
import statistics
from dataclasses import dataclass, field

import httpx2
from pydantic import BaseModel, ConfigDict, ValidationError

from ap_agent.cli import use_utf8_output
from ap_agent.config import get_settings
from ap_agent.llm import LLMError, LLMResponse, OpenAICompatClient

# --- Tools the model may call (only their descriptions; nothing is really executed) ---------


def tool(name: str, description: str, /, **params: str) -> dict:
    """Build a tool definition whose parameters are all required strings."""
    properties = {p: {"type": "string", "description": desc} for p, desc in params.items()}
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": properties,
                "required": list(params),
            },
        },
    }


PO_TOOL = tool(
    "get_purchase_order", "Look up a purchase order by its number.", po_number="e.g. PO-1001"
)
RECEIPT_TOOL = tool(
    "get_goods_receipts",
    "Look up what was physically received for a purchase order.",
    po_number="e.g. PO-1001",
)
VENDOR_TOOL = tool("lookup_vendor", "Find a vendor by name.", name="Vendor name")
BANK_TOOL = tool(
    "check_bank_details",
    "Compare a bank account on an invoice with the one on file for the vendor.",
    vendor_id="e.g. V-12",
    bank_account="Account number on the invoice",
)
ALL_TOOLS = [PO_TOOL, RECEIPT_TOOL, VENDOR_TOOL, BANK_TOOL]

# --- Shapes for the structured-output checks -----------------------------------------------


class Exact(BaseModel):
    """No extra fields, and no conversions (the text "1250" is not the number 1250)."""

    model_config = ConfigDict(extra="forbid", strict=True)


class InvoiceSummary(Exact):
    vendor: str
    total: float


class Line(Exact):
    description: str
    quantity: float
    unit_price: float


class InvoiceDetail(Exact):
    vendor: str
    invoice_number: str
    po_number: str | None
    lines: list[Line]
    total: float


def schema_format(model: type[BaseModel]) -> dict:
    """Wrap a Pydantic class as a response_format, asking the server to return that JSON."""
    return {
        "type": "json_schema",
        "json_schema": {
            "name": model.__name__,
            "strict": True,
            "schema": model.model_json_schema(),
        },
    }


# Deliberately untidy, like real invoices: no PO number, and prices with commas.
MESSY_INVOICE = """Northwind Industrial Supply Co.       INVOICE
Inv no: NW-2024-0091 ... Terms: net 30
  Bearings, sealed 6204      qty 40   @ 12.50        500.00
  Belt, V-type B68           qty 6    @ 1,310.25   7,861.50
Subtotal 8,361.50
Tax (none)
AMOUNT DUE USD 8,361.50
"""

# --- The pass/fail functions: each looks at one reply and returns True or False -------------


def args_of(resp: LLMResponse, name: str) -> list[dict | None]:
    """The arguments of every call to the tool called `name` in this reply."""
    return [tc.arguments for tc in resp.tool_calls if tc.name == name]


def is_single_call(resp: LLMResponse, name: str, arguments: dict) -> bool:
    """True if the reply makes exactly one tool call, to `name`, with exactly `arguments`."""
    return len(resp.tool_calls) == 1 and args_of(resp, name) == [arguments]


def check_chat(resp: LLMResponse) -> bool:
    return (resp.content or "").strip().lower().rstrip(".") == "pong"


def check_tool(resp: LLMResponse) -> bool:
    return is_single_call(resp, "get_purchase_order", {"po_number": "PO-1001"})


def check_pick_tool(resp: LLMResponse) -> bool:
    return is_single_call(
        resp, "check_bank_details", {"vendor_id": "V-12", "bank_account": "DE-5540-0021"}
    )


def check_next_step(resp: LLMResponse) -> bool:
    return is_single_call(resp, "get_goods_receipts", {"po_number": "PO-1001"})


def check_no_tool(resp: LLMResponse) -> bool:
    return not resp.tool_calls and bool((resp.content or "").strip())


def check_json(resp: LLMResponse) -> bool:
    try:
        summary = InvoiceSummary.model_validate_json(resp.content or "")
    except ValidationError:
        return False
    return "acme" in summary.vendor.lower() and summary.total == 1250.0


def check_messy_json(resp: LLMResponse) -> bool:
    try:
        inv = InvoiceDetail.model_validate_json(resp.content or "")
    except ValidationError:
        return False
    lines = [(line.quantity, line.unit_price) for line in inv.lines]
    return (
        "northwind" in inv.vendor.lower()
        and inv.invoice_number == "NW-2024-0091"
        and inv.po_number is None  # it must not invent a PO number
        and lines == [(40.0, 12.5), (6.0, 1310.25)]
        and inv.total == 8361.5
    )


# --- What each check sends -----------------------------------------------------------------


def user(text: str) -> dict:
    return {"role": "user", "content": text}


# A conversation in progress: the model already looked up the PO and received the result.
MULTI_STEP = [
    user(
        "Check invoice INV-7 against PO-1001. First look up the purchase order, then the goods "
        "receipts, then tell me whether they agree. Call one tool at a time."
    ),
    {
        "role": "assistant",
        "content": None,
        "tool_calls": [
            {
                "id": "call_1",
                "type": "function",
                "function": {
                    "name": "get_purchase_order",
                    "arguments": '{"po_number": "PO-1001"}',
                },
            }
        ],
    },
    {
        "role": "tool",
        "tool_call_id": "call_1",
        "content": '{"po_number": "PO-1001", "vendor_id": "V-12", "qty": 40, "unit_price": 12.5}',
    },
]

PICK_TOOL_PROMPT = (
    "Vendor V-12 sent an invoice asking for payment to account DE-5540-0021. "
    "Is that the account we have on file?"
)
JSON_PROMPT = "Extract the vendor and total. Invoice from Acme Supplies Ltd. Total due: $1,250.00"
MESSY_PROMPT = "Extract this invoice. Use null for anything not stated.\n\n" + MESSY_INVOICE

# (name, messages, extra arguments for chat(), pass/fail function)
CHECKS = [
    ("chat", [user("Reply with exactly the word: pong")], {}, check_chat),
    ("tool", [user("Look up purchase order PO-1001.")], {"tools": [PO_TOOL]}, check_tool),
    ("pick tool", [user(PICK_TOOL_PROMPT)], {"tools": ALL_TOOLS}, check_pick_tool),
    ("next step", MULTI_STEP, {"tools": ALL_TOOLS}, check_next_step),
    (
        "no tool",
        [user("In one sentence, what is a purchase order?")],
        {"tools": ALL_TOOLS},
        check_no_tool,
    ),
    ("json", [user(JSON_PROMPT)], {"response_format": schema_format(InvoiceSummary)}, check_json),
    (
        "messy json",
        [user(MESSY_PROMPT)],
        {"response_format": schema_format(InvoiceDetail)},
        check_messy_json,
    ),
]

# --- Running and reporting -----------------------------------------------------------------


@dataclass
class ModelResult:
    model: str
    passes: dict[str, int] = field(default_factory=dict)
    latencies_ms: list[float] = field(default_factory=list)
    output_tokens: list[int] = field(default_factory=list)
    context_length: str = "n/a"
    skipped: bool = False


def loaded_context_length(base_url: str, model: str) -> str:
    """Ask Ollama's native /api/ps endpoint how big a context window the model was loaded with."""
    host = base_url.removesuffix("/").removesuffix("/v1")
    try:
        data = httpx2.get(f"{host}/api/ps", timeout=5).json()
    except (httpx2.HTTPError, ValueError):
        return "n/a"
    for m in data.get("models") or []:
        if m.get("name") == model or m.get("model") == model:
            return str(m.get("context_length", "n/a"))
    return "n/a"


def run_model(model: str, runs: int) -> ModelResult:
    settings = get_settings().model_copy(update={"llm_model": model})
    llm = OpenAICompatClient(settings)
    result = ModelResult(model=model, passes={name: 0 for name, *_ in CHECKS})
    try:
        llm.chat([user("hi")])  # warm-up: loads the model; not timed or scored
    except LLMError as e:
        print(f"  [{model}] skipped: {e}")
        result.skipped = True
        return result
    for i in range(runs):
        for name, messages, kwargs, check in CHECKS:
            try:
                resp = llm.chat(messages, **kwargs)
            except LLMError as e:
                print(f"  [{model}] run {i + 1} {name}: ERROR {e}")
                continue
            ok = check(resp)
            result.passes[name] += ok  # True counts as 1, False as 0
            result.latencies_ms.append(resp.latency_ms)
            result.output_tokens.append(resp.output_tokens)
            if not ok:
                calls = [(tc.name, tc.raw_arguments) for tc in resp.tool_calls]
                print(f"  [{model}] run {i + 1} {name}: FAIL {calls} {resp.content!r:.300}")
    result.context_length = loaded_context_length(settings.llm_base_url, model)
    return result


def to_markdown(results: list[ModelResult], runs: int) -> str:
    names = [name for name, *_ in CHECKS]
    header = ["model", *names, "median latency", "median output tokens", "context"]
    rows = [header, ["---"] * len(header)]
    for r in results:
        scores = ["skipped" if r.skipped else f"{r.passes[n]}/{runs}" for n in names]
        lat = f"{statistics.median(r.latencies_ms):.0f} ms" if r.latencies_ms else "n/a"
        tok = f"{statistics.median(r.output_tokens):.0f}" if r.output_tokens else "n/a"
        rows.append([r.model, *scores, lat, tok, r.context_length])
    return "\n".join("| " + " | ".join(row) + " |" for row in rows)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("models", nargs="+", help="Ollama model tags to compare")
    parser.add_argument("--runs", type=int, default=3, help="repeats per check (default 3)")
    args = parser.parse_args()

    use_utf8_output()
    results = []
    for model in args.models:
        print(f"Testing {model} ...", flush=True)
        results.append(run_model(model, args.runs))
    print()
    print(to_markdown(results, args.runs))


if __name__ == "__main__":
    main()
