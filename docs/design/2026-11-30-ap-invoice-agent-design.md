# Design: AP Invoice Agent

**Status:** draft, awaiting owner approval · **Date:** 2026-11-30 · **Owner:** project owner · **Drafted by:** Claude

---

## 1. Intent and why

Build an AI agent that does an accounts-payable (AP) clerk's invoice work: read a vendor invoice, check it against the company's records (a 3-way match against the purchase order and the goods receipt), catch problems, and either approve it, flag it with a clear reason, or hand it to a human.

Why this project:
1. **Hackathon practice.** The owner has a solo, 6-hour hackathon with **Zamp**, which builds finance-ops agents (procure-to-pay, order-to-cash, reconciliation). This mirrors their product category closely.
2. **Learning.** The owner has no AI/ML background. Each milestone teaches one core agent concept, recorded in `docs/LEARNING.md`.
3. **Resume.** It should be clean, tested, measurable ("0 false approvals on a 30-case eval"), and easy to demo.
4. **A reusable skeleton.** By hackathon day the owner should have a practiced structure (LLM adapter, tool registry, agent loop, audit log, eval runner) they can rebuild or adapt fast.

## 2. Goals, non-goals, anti-goals

**Goals**
- G1. Turn an invoice PDF into validated structured data.
- G2. An agent loop, hand-written, that investigates the invoice with tools and ends in a structured decision with evidence.
- G3. Catch the classic AP problems: price mismatch, quantity mismatch vs goods received, duplicates (including near-duplicates), unknown vendor, changed bank details, missing PO, math errors, over the approval limit.
- G4. Hard rules in code that the LLM cannot override (the "policy gate"), plus human review for risky or uncertain cases.
- G5. A complete audit trail: every model call, tool call, decision, and human action.
- G6. An eval suite that scores the agent on synthetic invoices with known right answers. Headline metric: **false approval rate**.
- G7. Free to run: local open-weight models via Ollama.
- G8. Demoable: CLI first, then a simple web UI.
- G9. Later: port the orchestration to LangGraph and compare it with the hand-written version.

**Non-goals (v1)**
- OCR of scanned or photographed invoices (text-based PDFs only; scanned → "needs review").
- Real ERP integrations, real payments, real email inboxes.
- Multi-currency, tax-law rules, multi-user auth, cloud deployment. Possible stretch goals, not v1.

**Anti-goals** (failure even if the code "works")
- **Approving a bad invoice.** One false approval is worse than ten unnecessary reviews.
- A demo that only works on the happy path.
- Code the owner can't explain line by line. Each milestone ends with the owner understanding it.
- Secrets in git, or Claude running git commands.
- Adopting a framework before the hand-written version exists.

## 3. Constraints

- **Hardware:** Windows 11, RTX 5070 Ti (16 GB VRAM), 31 GB RAM. Models must fit in 16 GB at 4-bit quantization (≈ up to 14B dense, or ~20B MoE).
- **Model quality:** small local models are weaker at multi-step tool use and JSON output than frontier models. The design must compensate: strict schemas, validation and retry, few tools, deterministic checks in code, temperature 0.
- **Ollama context length gotcha:** Ollama's default context window is small and silently truncates long prompts. Set `OLLAMA_CONTEXT_LENGTH=16384` (or more) for the Ollama server.
- **Provider portability:** at the hackathon a different (likely stronger, possibly Bedrock/OpenAI-compatible) model will be used. All model calls go through one module.
- **Python:** 3.13, pinned via `.python-version` (one version behind the newest is the stable choice for library support), managed with **uv**.
- **Process:** Claude never runs git; the owner commits at the end of each milestone using commands given in chat. Both docs are updated at every step.

## 4. Approaches considered

| Approach | Trade-off | Verdict |
|----------|-----------|---------|
| **Hand-written loop on an OpenAI-compatible client** | Most to write, but every step is visible and debuggable; works with any provider | **Chosen** (owner) |
| LangGraph from the start | Built-in state and pause-for-human, a resume keyword, but more abstraction before the basics | Deferred to milestone 9 as a port-and-compare |
| Hosted agent platform (Anthropic Managed Agents, Bedrock Agents) | Least code, but hides the loop and locks to one paid provider | Rejected: defeats the learning goal and the zero-cost goal |

Model access options: HF hosted inference (free credits ~$0.10/month or removed, so rejected), free hosted tiers (rate limits, data-use terms; kept as a fallback), **local Ollama (chosen: free, and the GPU fits)**.

## 5. Architecture

### 5.1 The flow for one invoice

```
 invoice.pdf
     │
     ▼
 [1] INGEST ─────── pypdf → raw text. No text? → status NEEDS_REVIEW ("unreadable")
     │
     ▼
 [2] EXTRACT ────── LLM structured output → Invoice (Pydantic). Invalid → retry ≤2 with the error.
     │              (fixed workflow step: always happens, no agent choice needed)
     ▼
 [3] INVESTIGATE ── AGENT LOOP: the LLM picks tools (vendor, PO, receipts, duplicates, math)
     │              and ends by calling submit_decision(decision, reasons[], summary)
     ▼
 [4] POLICY GATE ── plain code: re-runs the deterministic checks, enforces hard rules,
     │              can only make the outcome MORE cautious, never less
     ▼
 [5] OUTCOME ────── APPROVED  │  FLAGGED (with reasons)  │  NEEDS_REVIEW → human queue
     │
     ▼
 [6] HUMAN REVIEW ─ (for FLAGGED/NEEDS_REVIEW) the person sees the evidence → approve / reject

 Every arrow writes an event to the AUDIT LOG.
```

**Outcome definitions:**
- **APPROVED:** every check passed, under the approval limit, known vendor with matching bank details. It would be scheduled for payment (simulated).
- **FLAGGED:** a specific problem was found (mismatch, duplicate, math error), and the reasons and evidence are attached. Goes to the review queue.
- **NEEDS_REVIEW:** no specific defect, but the system can't or mustn't decide alone (over the approval limit, unknown vendor, changed bank details, unreadable, extraction failed, guardrail tripped). Goes to the review queue.

Design principle: **"The LLM proposes, code disposes."** The model does what it's good at (reading messy documents, deciding what to investigate, explaining findings). Code does what must be exact (math, tolerances, matching, final authority).

Why step 3 is an agent rather than a fixed workflow: which checks matter depends on the invoice (no PO number → a different path; unknown vendor → stop early; partial deliveries → several receipts). To keep ourselves honest, the eval also runs a **fixed-workflow baseline** (run every check in order, no LLM in step 3). If the agent doesn't beat or match it, we learn something important. That's a strong talking point for judges.

### 5.2 Components and repo layout

Uses the **src layout** (the standard for Python packages: it prevents accidentally importing un-installed code).

```
pyproject.toml          # project metadata, deps, ruff + pytest config
uv.lock                 # exact pinned versions (committed)
.python-version         # 3.13
.env.example            # fake config values (committed); real .env is git-ignored
src/ap_agent/
  config.py             # Settings via pydantic-settings (reads .env): base_url, model, limits
  llm.py                # THE ONLY place that talks to a model: chat(), tool calls, retries, usage
  domain.py             # Pydantic models: Invoice, LineItem, Vendor, PurchaseOrder, GoodsReceipt,
                        #   CheckResult, Decision, ReasonCode (enum)
  ingest.py             # PDF → text
  extraction.py         # text → Invoice (structured output + validate + retry)
  erp/
    db.py               # SQLite connection + query functions (parameterized SQL only)
    seed.py             # builds the mock ERP from scenario files
  checks.py             # deterministic business rules (pure functions, heavily unit-tested)
  tools.py              # tool registry: wraps checks/db as LLM tools; JSON schemas generated from Pydantic
  agent.py              # the hand-written agent loop
  prompts/
    extract.md          # extraction prompt (prompts live in files, versioned like code)
    investigate.md      # agent system prompt
  policy.py             # the policy gate
  audit.py              # event log (SQLite table) + run summaries
  review.py             # human review queue operations
  pipeline.py           # wires steps 1-6 together: process_invoice(path) -> Outcome
  cli.py                # `ap process`, `ap review`, `ap runs show`, `ap eval` (typer)
ui/app.py               # Streamlit demo UI (milestone 8)
scripts/generate_invoices.py   # scenario JSON → invoice PDFs (several layouts)
data/scenarios/         # one JSON per case: ERP state + invoice + expected outcome
evals/run.py            # runs the pipeline on scenarios, scores, writes a report
tests/                  # pytest: checks, policy, tools, extraction & agent with a FakeLLM
```

### 5.3 The LLM adapter (`llm.py`)

- Uses the `openai` Python package pointed at `base_url` (Ollama: `http://localhost:11434/v1`). Swapping providers = changing `.env`.
- A small `LLMClient` interface (a Python `Protocol`) so tests can inject a **FakeLLM** that returns scripted responses (dependency injection: tests never need a GPU or network).
- Temperature 0 and a fixed seed where supported, for repeatable runs.
- Records tokens and latency for every call (to the audit log).
- Retries on connection errors and timeouts, with backoff. Bad JSON is handled by the caller's validate-and-retry, not here.

### 5.4 Extraction

- Input: raw invoice text. Output: `Invoice` (vendor name, vendor tax ID if present, invoice number, invoice date, PO number or null, currency, line items [description, qty, unit price, line total], subtotal, tax, total, remit-to bank account).
- Uses the model's structured-output / JSON-schema mode where the server supports it, but **always validates with Pydantic regardless**. On failure: send the validation error back and retry (max 2), then fall back to NEEDS_REVIEW with reason `EXTRACTION_FAILED`.
- Extraction does **not** judge the invoice. It only transcribes. (Separation of concerns makes each part easy to test and evaluate.)

### 5.5 Tools (what the agent can call)

All tools are thin wrappers over `checks.py` and `erp/db.py`. Each has a clear description of *when* to use it, and a strict input schema generated from a Pydantic model. Inputs are validated before running; errors go back to the model as tool results (never crash the loop).

| Tool | Purpose |
|------|---------|
| `lookup_vendor(name, tax_id?)` | Find the vendor in the vendor master (fuzzy name match). Returns the vendor record or "not found" |
| `get_purchase_order(po_number)` | PO header + lines, or "not found" |
| `get_goods_receipts(po_number)` | All receipts for the PO (supports partial deliveries) |
| `check_duplicates(vendor_id, invoice_number, total, invoice_date)` | Exact and near-duplicates (normalized invoice numbers, same amount within days) |
| `verify_invoice_math(invoice)` | Line totals, subtotal, tax, total reconcile? |
| `three_way_match(invoice, po_number)` | Per-line price vs PO (±1% tolerance), qty vs received; returns per-line results |
| `check_bank_details(vendor_id, bank_account)` | Does the remit-to account match the vendor master? |
| `submit_decision(decision, reasons[], summary)` | **Terminal tool.** Ends the loop with a structured decision |

Reason codes (enum): `PRICE_MISMATCH`, `QTY_EXCEEDS_RECEIVED`, `DUPLICATE`, `POSSIBLE_DUPLICATE`, `UNKNOWN_VENDOR`, `BANK_DETAILS_CHANGED`, `NO_PO`, `PO_NOT_FOUND`, `MATH_ERROR`, `OVER_APPROVAL_LIMIT`, `EXTRACTION_FAILED`, `UNREADABLE`. Each reason carries an `evidence` string ("Line 2: invoiced 100 units, received 98").

### 5.6 The agent loop (`agent.py`)

Hand-written, roughly 100 lines:
1. Messages = system prompt (`investigate.md`) + user message (extracted invoice JSON + raw text).
2. Loop: call the model with the tool schemas. If it requests tools, validate the args, run them, append the results (errors included, marked as errors), and continue. If it calls `submit_decision`, validate it and stop.
3. Guardrails: **max 12 steps**, overall timeout, and a repeated-identical-call detector. If the model replies with text instead of a tool call, nudge it once ("call a tool or submit_decision"). If any guardrail trips, the outcome is NEEDS_REVIEW with the reason logged.
4. Every step goes to the audit log.

### 5.7 Policy gate (`policy.py`)

Runs after the agent, in plain code:
- Re-runs the deterministic checks independently of what the agent did.
- If any check failed but the agent said APPROVE → override to FLAGGED and record a `policy_override` event (an important metric: it shows where the model was wrong).
- Total above the **approval limit ($10,000)** → NEEDS_REVIEW, always.
- Unknown vendor or changed bank details → NEEDS_REVIEW, always (fraud risk).
- The gate can only make an outcome *more* cautious, never approve something the agent didn't.

### 5.8 Human review (`review.py`)

- FLAGGED and NEEDS_REVIEW invoices go into a review queue (SQLite table).
- CLI: `ap review list`, `ap review show <id>`, `ap review approve|reject <id> --note "..."`. Later the same actions appear in the UI.
- v1 reviews happen *after* the run. Pausing mid-run for a human ("interrupts") is introduced with LangGraph in milestone 9.

### 5.9 Audit trail (`audit.py`)

- `runs` table: one row per invoice processed (id, file, model, start/end, final outcome, total tokens, cost estimate = 0 locally).
- `events` table: (run_id, seq, timestamp, type [ingest|llm_call|tool_call|tool_error|decision|policy_override|guardrail|human_action], payload JSON, tokens, latency_ms).
- `ap runs show <id>` prints a readable timeline: the "why did it do that?" view for debugging and demos.

### 5.10 Data: mock ERP and synthetic invoices

- Each scenario is one JSON file holding: the ERP state it needs (vendors, POs, receipts, prior paid invoices), the invoice content, the PDF layout to render, and the **expected outcome** (decision + reason codes).
- `scripts/generate_invoices.py` renders invoices to PDF with **reportlab** in 3 different layouts, so extraction can't overfit to one format.
- About 30 scenarios: clean invoices (~8), price mismatch inside/outside tolerance (3), quantity over received (3), duplicate exact/near (3), unknown vendor (2), bank details changed (2), no PO / PO not found (3), math error (2), over the approval limit (2), partial deliveries that *are* fine (2).
- **Dev/test split:** ~20 dev cases we look at while tuning prompts, and ~10 held-out test cases we only score. This is standard ML practice: it catches "overfitting" the prompt to cases we've seen.

### 5.11 Evals (`evals/run.py`)

Runs the full pipeline on every scenario and reports:
- **False approval rate** (bad invoice ended APPROVED). Target: **0**.
- Decision accuracy (outcome matches expected).
- Reason-code precision and recall (did it find the right problems, and only those?).
- Extraction field accuracy (per field).
- Policy overrides count, avg steps, avg latency, tokens.
- Comparison columns: agent vs **fixed-workflow baseline**, and model A vs model B.

Results are saved as JSON + a Markdown table per run, so prompt and model changes can be compared over time.

### 5.12 Testing

- **Unit tests (pytest)** for everything deterministic: `checks.py`, `policy.py`, tool argument validation, duplicate normalization. These must be fast and need no model.
- **Agent/extraction tests with FakeLLM:** scripted model responses verify the loop's mechanics (tool dispatch, error handling, max steps, nudges, terminal tool).
- **Evals** (above) test the real model's behavior. They are slower and run on demand, not on every test run.
- **ruff** for linting and formatting; run before every commit.

### 5.13 Model choice

No guessing: milestone 1 includes a **mini bake-off**. Pull 2–3 candidates and run a tiny tool-calling smoke test on the owner's GPU; milestone 7 then compares them properly on the eval. Starting candidates (Nov 2026 community reports for 16 GB): **Qwen3 14B / Qwen3.5 9B** (strong tool-calling accuracy) and **gpt-oss 20B** (clean tool-call JSON, MoE so it fits). Exact Ollama tags are confirmed at setup.

## 6. Milestones

Each milestone: build → owner understands it → LEARNING entry → PROJECT_LOG update → owner commits.

| # | Milestone | Main concept learned | Done when |
|---|-----------|----------------------|-----------|
| 1 | **Setup + first model call:** uv project, ruff, pytest, config, `llm.py`, pull models, bake-off smoke test | Tokens, chat messages, API calls, local inference | `ap hello` gets a reply from the local model; smoke test results logged |
| 2 | **Domain models + mock ERP + synthetic data:** Pydantic models, SQLite (incl. prior invoices), scenarios, PDF generator | Data modeling, schemas, test data design | 30 scenario PDFs generated; ERP seeded; unit tests pass |
| 3 | **Deterministic checks + tools:** `checks.py`, tool registry with generated schemas | Tool definitions, JSON Schema, why code beats the LLM for exact work | All checks unit-tested; tool schemas print correctly |
| 4 | **Extraction:** PDF → text → validated `Invoice` with retry | Structured output, validation, retry-with-feedback | Extraction works on all dev PDFs; per-field accuracy printed |
| 5 | **The agent loop:** hand-written loop + guardrails + `ap process` | Tool calling, the loop, stop conditions, prompt design | Processes an invoice end-to-end and outputs a decision; FakeLLM tests pass |
| 6 | **Policy gate + human review + audit trail** | Guardrails, HITL, observability | `ap runs show` timeline; review queue works; overrides logged |
| 7 | **Evals:** runner, metrics, baseline, model comparison, dev/test split | Evaluating non-deterministic systems | Report shows false-approval rate, accuracy, baseline vs agent, model A vs B |
| 8 | **Demo UI:** Streamlit (upload → live timeline → decision → review buttons) | Building demos, separating UI from core logic | A 2-minute demo works start to finish |
| 9 | **Port to LangGraph + compare** (including mid-run human interrupts) | Frameworks, graphs, checkpoints, interrupts | Same eval run on both; comparison written up in LEARNING |
| 10 | **Polish + hackathon playbook:** README, architecture diagram, demo GIF, resume bullets, a 6-hour hackathon plan, provider-swap rehearsal | Presenting work; time-boxing | README complete; playbook written; one timed rebuild drill done |

## 7. Decisions made, and who made them

- Owner: finance-ops domain; Python; hand-written loop first, then LangGraph; free models; Claude never runs git.
- Claude's calls (correct any): AP invoice agent as the specific problem; Ollama + OpenAI-compatible client; Python 3.13 + uv; src layout; SQLite with plain parameterized SQL (no ORM, so less to learn and the SQL stays visible); reportlab for synthetic PDFs; typer CLI then Streamlit UI; the approval limit ($10k) and price tolerance (±1%); max 12 agent steps; ~30 scenarios with a dev/test split; false approval rate as the headline metric; a fixed-workflow baseline in evals; post-run human review in v1, mid-run interrupts in milestone 9.

## 8. Clarifications from the builder review

Questions a builder would ask, settled here (all Claude's calls unless marked):
- **Quantity check with earlier invoices on the same PO:** invoiced qty must be ≤ (received qty − qty already invoiced on that PO). Prior paid invoices live in the mock ERP.
- **Tax:** only arithmetic is checked (subtotal + tax = total). Tax-rate correctness is out of scope.
- **Currency:** single currency (USD) in v1. An invoice in another currency → NEEDS_REVIEW.
- **What the agent sees:** the extracted `Invoice` JSON **and** the raw text, so it can notice things extraction missed.
- **Structured output on Ollama:** verify in milestone 1 that the OpenAI-compatible endpoint honors `response_format` with a JSON schema. If not, use Ollama's native `format` parameter via the adapter. Validation with Pydantic happens either way.
- **If extraction is wrong, the checks are wrong too:** accepted. This is why extraction accuracy is measured separately in evals, and why math/consistency failures route to review.
- **One invoice at a time:** no concurrency in v1. Batches are a simple loop in the CLI.
- **Future owner decision (not blocking):** whether to host a public demo for the resume. That needs a hosted model, so it has a cost. Revisit at milestone 10.

## 9. Left to the builder

Exact model tags (decided by the bake-off); exact prompt wording; library versions (whatever uv resolves, then locked); PDF layout visuals; UI styling; fuzzy-matching thresholds for vendor names and near-duplicates (tuned on dev cases).
