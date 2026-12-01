# AP Invoice Agent

An AI agent that processes vendor invoices the way an accounts-payable team does. It reads the invoice, checks it against purchase orders and goods receipts (a 3-way match), catches duplicates and errors, and then approves it, flags it with a clear reason, or asks a human to decide. Every step is logged in an audit trail.

> **Status:** early development. Working today: settings, the model adapter, `ap hello`, and a model bake-off. Invoice processing comes next.

## Why

Finance teams spend hours matching invoices by hand, and mistakes (duplicate payments, overbilling, vendor fraud) cost real money. This project explores how an LLM agent can handle the messy parts, like reading varied documents and deciding what to check next. Exact checks (math, tolerances, duplicates) stay in deterministic code, and risky decisions go to a human.

## Planned features

- Invoice extraction to validated structured data
- Agent loop with tools for vendor, PO, and goods-receipt lookups, duplicate detection, and math checks
- Decisions: approve, flag with reason, or human-in-the-loop review
- Full audit trail of every model and tool call
- Evaluation suite of synthetic invoices with known correct outcomes
- Runs on free local open-weight models; the model provider can be swapped

## Quickstart

You need [uv](https://docs.astral.sh/uv/) and [Ollama](https://ollama.com/), plus a GPU with about 16 GB of memory for the default model.

```bash
ollama pull gpt-oss:20b   # download the default model (13 GB)
uv sync                   # install Python and the dependencies
uv run ap hello           # ask the model to say hello
uv run pytest             # run the tests (no GPU or Ollama needed)
```

Ollama's default context window can be too small for long prompts. Set the environment variable `OLLAMA_CONTEXT_LENGTH=16384` and restart Ollama.

To use another model or provider, copy `.env.example` to `.env` and edit it. Any OpenAI-compatible server works.

To compare models on your own machine:

```bash
uv run python scripts/smoke_test.py qwen3:14b qwen3.5:9b gpt-oss:20b --runs 3
```

## Docs

- [Learning journal](docs/LEARNING.md): everything learned while building this, step by step
- [Project log](docs/PROJECT_LOG.md): milestones and decisions
