"""Model bake-off: score local models on the three skills our agent needs.

Usage:
    uv run python scripts/smoke_test.py qwen3:14b qwen3.5:9b gpt-oss:20b --runs 3

For each model, each check runs `--runs` times (results can vary run to run, even at
temperature 0), then a Markdown table is printed:
  - chat:        follows a simple instruction ("reply with exactly: pong")
  - tool call:   calls the right tool with the right arguments
  - structured:  returns JSON matching a schema via response_format (spec section 8 asks
                 whether Ollama's OpenAI-compatible endpoint honors this)
"""

import argparse
import statistics
from dataclasses import dataclass, field

import httpx2
from pydantic import BaseModel, ValidationError

from ap_agent.config import get_settings
from ap_agent.llm import LLMError, LLMResponse, OpenAICompatClient

PO_TOOL = {
    "type": "function",
    "function": {
        "name": "get_purchase_order",
        "description": "Look up a purchase order by its number.",
        "parameters": {
            "type": "object",
            "properties": {"po_number": {"type": "string", "description": "e.g. PO-1001"}},
            "required": ["po_number"],
        },
    },
}


class InvoiceSummary(BaseModel):
    vendor: str
    total: float


SUMMARY_FORMAT = {
    "type": "json_schema",
    "json_schema": {
        "name": "invoice_summary",
        "strict": True,
        "schema": InvoiceSummary.model_json_schema(),
    },
}


def check_chat(resp: LLMResponse) -> bool:
    return (resp.content or "").strip().lower().rstrip(".") == "pong"


def check_tool(resp: LLMResponse) -> bool:
    return (
        len(resp.tool_calls) == 1
        and resp.tool_calls[0].name == "get_purchase_order"
        and resp.tool_calls[0].arguments == {"po_number": "PO-1001"}
    )


def check_structured(resp: LLMResponse) -> bool:
    try:
        summary = InvoiceSummary.model_validate_json(resp.content or "")
    except ValidationError:
        return False
    return "acme" in summary.vendor.lower() and summary.total == 1250.0


# (name, messages, chat() keyword args, pass/fail check)
CHECKS = [
    ("chat", [{"role": "user", "content": "Reply with exactly the word: pong"}], {}, check_chat),
    (
        "tool",
        [{"role": "user", "content": "Look up purchase order PO-1001."}],
        {"tools": [PO_TOOL]},
        check_tool,
    ),
    (
        "structured",
        [
            {
                "role": "user",
                "content": "Extract the vendor and total. "
                "Invoice from Acme Supplies Ltd. Total due: $1,250.00",
            }
        ],
        {"response_format": SUMMARY_FORMAT},
        check_structured,
    ),
]


@dataclass
class ModelResult:
    model: str
    passes: dict[str, int] = field(default_factory=dict)
    latencies_ms: list[float] = field(default_factory=list)
    output_tokens: list[int] = field(default_factory=list)
    context_length: str = "n/a"


def loaded_context_length(base_url: str, model: str) -> str:
    """Ask Ollama's native /api/ps endpoint how big a context window the model was loaded with."""
    host = base_url.removesuffix("/").removesuffix("/v1")
    try:
        data = httpx2.get(f"{host}/api/ps", timeout=5).json()
    except (httpx2.HTTPError, ValueError):
        return "n/a"
    for m in data.get("models", []):
        if m.get("name") == model or m.get("model") == model:
            return str(m.get("context_length", "n/a"))
    return "n/a"


def run_model(model: str, runs: int) -> ModelResult:
    settings = get_settings().model_copy(update={"llm_model": model})
    llm = OpenAICompatClient(settings)
    result = ModelResult(model=model, passes={name: 0 for name, *_ in CHECKS})
    for i in range(runs):
        for name, messages, kwargs, check in CHECKS:
            try:
                resp = llm.chat(messages, **kwargs)
            except LLMError as e:
                print(f"  [{model}] run {i + 1} {name}: ERROR {e}")
                continue
            ok = check(resp)
            result.passes[name] += ok
            result.latencies_ms.append(resp.latency_ms)
            result.output_tokens.append(resp.output_tokens)
            if not ok:
                shown = resp.content if resp.content is not None else resp.tool_calls
                print(f"  [{model}] run {i + 1} {name}: FAIL -> {shown!r:.200}")
    result.context_length = loaded_context_length(settings.llm_base_url, model)
    return result


def to_markdown(results: list[ModelResult], runs: int) -> str:
    lines = [
        "| model | chat | tool call | structured | avg latency | avg output tokens | context |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in results:
        lat = f"{statistics.mean(r.latencies_ms):.0f} ms" if r.latencies_ms else "n/a"
        tok = f"{statistics.mean(r.output_tokens):.0f}" if r.output_tokens else "n/a"
        p = r.passes
        lines.append(
            f"| {r.model} | {p['chat']}/{runs} | {p['tool']}/{runs} | {p['structured']}/{runs} "
            f"| {lat} | {tok} | {r.context_length} |"
        )
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("models", nargs="+", help="Ollama model tags to compare")
    parser.add_argument("--runs", type=int, default=3, help="repeats per check (default 3)")
    args = parser.parse_args()

    results = []
    for model in args.models:
        print(f"Testing {model} ...")
        results.append(run_model(model, args.runs))
    print()
    print(to_markdown(results, args.runs))


if __name__ == "__main__":
    main()
