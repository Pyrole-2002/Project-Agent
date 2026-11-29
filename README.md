# AP Invoice Agent

An AI agent that processes vendor invoices the way an accounts-payable team does. It reads the invoice, checks it against purchase orders and goods receipts (a 3-way match), catches duplicates and errors, and then approves it, flags it with a clear reason, or asks a human to decide. Every step is logged in an audit trail.

> **Status:** early development. The design is being finalized.

## Why

Finance teams spend hours matching invoices by hand, and mistakes (duplicate payments, overbilling, vendor fraud) cost real money. This project explores how an LLM agent can handle the messy parts, like reading varied documents and deciding what to check next. Exact checks (math, tolerances, duplicates) stay in deterministic code, and risky decisions go to a human.

## Planned features

- Invoice extraction to validated structured data
- Agent loop with tools for vendor, PO, and goods-receipt lookups, duplicate detection, and math checks
- Decisions: approve, flag with reason, or human-in-the-loop review
- Full audit trail of every model and tool call
- Evaluation suite of synthetic invoices with known correct outcomes
- Runs on free local open-weight models; the model provider can be swapped

## Docs

- [Learning journal](docs/LEARNING.md): everything learned while building this, step by step
- [Project log](docs/PROJECT_LOG.md): milestones and decisions
