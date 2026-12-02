# Learning Journal: Building AI Agents

> **Append-only.** New entries go at the bottom. Old entries are never edited. If something earlier turns out to be wrong or incomplete, a later entry says so ("Correction to Entry N").

---

## Entry 1 (2026-11-29): What an AI agent is, and what Zamp builds

### 1.1 The one-sentence definition

An **AI agent** is a program where an LLM (large language model) decides, step by step, what to do next. It uses **tools** (functions you give it) to act on the world, looks at the results, and repeats until the task is done.

Compare three things people mix up:

| Thing | Who decides the steps? | Example |
|-------|------------------------|---------|
| **Chatbot** | Nobody. One question in, one answer out. | "Summarize this email." |
| **Workflow / pipeline** | **You** (the code). The LLM fills in fixed steps. | Step 1: extract invoice fields. Step 2: check the PO. Step 3: write a summary. |
| **Agent** | **The LLM.** It picks which tool to call next and when to stop. | "Process this invoice." The model decides to look up the vendor, find the PO, notice a mismatch, and flag it. |

Most real products, Zamp's included, are a **mix**: a workflow for the predictable parts and agent-style decisions where things vary. Knowing when to use which is a sign of maturity, and judges notice it.

### 1.2 The agent loop (the core idea; memorize this)

```
messages = [system prompt, user task]
loop:
    response = LLM(messages, tools)
    if response asks to call a tool:
        result = run that tool in YOUR code
        messages += [the tool call, the result]
    else:
        return response   # the model says it's done
```

Key facts:
- **The LLM never runs anything itself.** It only *asks* for a tool call (a tool name plus JSON arguments). Your code runs the tool and sends the result back. This is called **tool use** or **function calling**.
- The model has **no memory between calls**. "Memory" is just the `messages` list you keep sending back. That's why context length and cost grow each step.
- The loop needs a **stopping condition** (the model stops asking for tools) and a **safety cap** (max steps), so a confused agent can't loop forever and burn money.

Every agent framework (LangGraph, CrewAI, the OpenAI Agents SDK, the Claude Agent SDK, Vercel AI SDK) is a wrapper around this loop. If you can write the loop by hand, you understand all of them. We'll build it by hand first.

### 1.3 The parts of an agent (the map of what you'll learn)

1. **Model:** the LLM (Claude, GPT, Llama, ...). It drives the reasoning.
2. **System prompt:** the agent's job description, rules, and tone.
3. **Tools:** functions with a name, a description, and an input schema (JSON Schema). The *description* is what the model reads to decide when to use a tool, so writing good descriptions is a real skill.
4. **The loop / orchestration:** the code above, plus retries, step limits, and error handling.
5. **Memory/state:** short-term (the message list) and long-term (a database or files the agent can read and write).
6. **Knowledge/retrieval (RAG):** looking things up in documents the model wasn't trained on (policies, past invoices).
7. **Structured output:** making the model return JSON that matches a schema, so code can trust it.
8. **Guardrails & human-in-the-loop:** checks before risky actions ("approve payment over $10k?"). This is huge in finance.
9. **Evals:** tests for an agent. Since outputs vary, you score them on a set of example cases. Few hackathon teams do this, so it's a way to stand out.
10. **Observability:** logging every step (which tool, what input, how long, how many tokens) so you can debug and *show* judges what the agent did.

We'll hit each of these as a milestone.

### 1.4 What Zamp builds (why it shapes our practice project)

Zamp (zamp.ai) builds AI agents for **enterprise finance and operations**. Their site and an AWS case study describe agents for:
- **Order-to-cash:** invoicing customers, matching incoming payments to invoices, chasing late payers.
- **Procure-to-pay:** receiving vendor invoices, checking them against purchase orders, routing for approval, paying.
- **Accounting & reporting:** reconciliations (does the bank statement match the books?), month-end close.
- **Banking ops:** for example, handling card chargebacks. The AWS case study says they cut a two-month backlog to minutes.

They call these agents "digital employees" and run them on **Amazon Bedrock** (AWS's service for calling many LLMs through one API).

**Why this matters for the hackathon:** the problem statement will likely be finance/ops flavored, which means:
- **Messy documents in:** PDFs, emails, spreadsheets, bank statements. You'll need document parsing and extraction.
- **Correctness matters more than flashiness.** A wrong number in finance is a real cost. Validation, confidence scores, and human review steps score points.
- **Auditability:** every decision should be explainable ("I flagged this because the invoice total is $1,240 but the PO says $1,200").
- **Integrations:** agents act on other systems (ERP, email, banking). In a hackathon you'll mock these.

> Heads-up: there is a *different* company called Zamp (zamp.com) that does sales-tax compliance. If your hackathon is theirs, the domain shifts to tax rules, but every agent concept above still applies.

### 1.5 Vocabulary from this entry

- **LLM:** large language model; predicts text, and can be trained to emit tool calls.
- **Token:** a chunk of text (~¾ of a word). You pay per token, and context limits are counted in tokens.
- **Context window:** the maximum tokens the model can see at once (prompt + history + tool results).
- **Tool use / function calling:** the model outputs a structured request to call a function you defined.
- **JSON Schema:** a standard way to describe the shape of JSON (fields, types, required fields). Used for tool inputs and structured outputs.
- **Bedrock:** AWS's managed LLM service. **ERP:** enterprise resource planning software (SAP, NetSuite), where companies keep their books.
- **Human-in-the-loop (HITL):** a person approves or corrects the agent at chosen points.

### 1.6 Check yourself

1. In the agent loop, who actually executes a tool: the model or your code? Why does that matter for safety?
2. Why would an agent with no step limit be dangerous for your wallet?
3. For "match these 500 bank transactions to invoices", which parts would you make a fixed workflow and which parts would you leave to the agent?

---

## Entry 2 (2026-11-29): The domain (accounts payable), ways to build an agent, and industry best practices

### 2.1 Domain crash course: accounts payable (AP)

You can't build a good finance agent without knowing the finance process. Zamp's judges will notice whether you understand the business problem. Here is the minimum.

**Accounts payable** = the team that pays the company's bills (vendor invoices). The standard flow is **procure-to-pay (P2P)**:

1. **Purchase order (PO):** before buying, the company issues a PO: "We will buy 100 laptops from Dell at $900 each." It has a PO number.
2. **Goods receipt (GR):** when the stuff arrives, the warehouse records what was actually received: "Received 98 laptops."
3. **Invoice:** the vendor sends a bill: "Invoice #INV-4471, PO #PO-1023, 100 laptops × $900 = $90,000 + tax."
4. **Matching:** AP checks that the invoice agrees with the PO and the GR. This is the famous **3-way match**:
   - Invoice vs PO: right vendor, right items, right price?
   - Invoice vs GR: are we being billed for what we actually received? (Above: billed for 100, received 98. Mismatch!)
5. **Approval & payment:** if everything matches (within a **tolerance**, e.g. ±1% or ±$5 for rounding), it's approved and scheduled for payment. If not, it's an **exception**: a human investigates.

Common problems AP teams fight every day (and your agent should catch):
- **Duplicate invoices:** the same bill sent twice, sometimes with a slightly different number ("INV-4471" vs "INV4471"). Paying twice is a real loss.
- **Price or quantity mismatches** versus the PO or GR.
- **Unknown vendor, or changed bank details.** A classic fraud pattern: "please pay our new account."
- **Missing PO** ("non-PO invoice"), which needs a different approval path.
- **Tax/total math errors:** line items don't add up to the total.

**Why this suits an agent:** invoices arrive in endless formats (PDFs, scans, emails), and every exception needs a different investigation. A fixed script can't cover it all, but an LLM that can read documents and *choose which checks to run next* can. Meanwhile the money decisions stay under hard rules and human approval. That mix (LLM flexibility + code-enforced rules + human sign-off) is exactly what enterprise finance buyers want.

**Vocabulary:** PO (purchase order), GR (goods receipt), 3-way match, tolerance, exception, ERP (the system storing POs/vendors, e.g. SAP, NetSuite), vendor master (the official vendor list with bank details), AP clerk (the human doing this today).

### 2.2 Three ways to build an agent (and the trade-offs)

| Approach | What it means | Good | Bad |
|----------|---------------|------|-----|
| **Hand-written loop on the model's SDK** | You write the `while` loop from Entry 1 yourself, using the official SDK (e.g. `anthropic` for Python). | You understand every step. No magic, easy to debug, works with any provider. | You write retries, state, and approvals yourself. |
| **Agent framework (e.g. LangGraph)** | A library models your agent as a graph of steps, with built-in state saving and pause-for-human ("interrupts"). | Battle-tested patterns for long, stateful flows. Widely used in industry; a known resume keyword. | More concepts up front. When something breaks, the cause is hidden inside the library. |
| **Hosted agent platform** (Anthropic Managed Agents, AWS Bedrock Agents) | The provider runs the loop and the tool sandbox. You send configuration and get results. | Least code to own; scales and hosts for you. | Hides the loop, which is the thing you're trying to learn. Locks you to one provider. |

**Industry wisdom:** "Start with the simplest thing that works, and add a framework when you feel the pain it solves." Anthropic's and OpenAI's own agent guides both say this. Engineers who can explain *what the framework does underneath* are worth far more than ones who can only call it.

### 2.3 Industry best practices: the checklist we'll follow

You asked to always use best practices and to be told what they are. Here is the master list. Each later entry will point back to the items it applies.

**A. Python project hygiene** (applies to any professional codebase)
1. **Version control (git) from the first minute**, with small commits that have clear messages. This is your undo button and your proof of work on GitHub.
2. **Isolated environment + locked dependencies.** Each project gets its own Python environment, so libraries don't clash. We'll use **uv** (a fast modern tool, already installed on your machine) with `pyproject.toml`, the standard project config file. A lock file pins exact versions so it works the same everywhere.
3. **Secrets never in code.** API keys go in a `.env` file that is listed in `.gitignore` (so git never uploads it). We commit a `.env.example` with fake values instead. Leaked keys get scraped from GitHub within minutes.
4. **Type hints + data models.** Write `def total(x: float) -> float`, and use **Pydantic** models for structured data. Bugs surface early, and the same models double as the JSON schemas the LLM needs.
5. **Linting & formatting** with **ruff**: one tool that auto-formats code and catches common mistakes, so style is never debated.
6. **Tests** with **pytest**: plain code (math, matching rules) gets normal unit tests.
7. **Structured logging** instead of `print`, so you can search and filter what happened.
8. **A clear README:** what it is, how to run it, a demo GIF, an architecture diagram. Recruiters read this first.

**B. LLM / agent best practices**
1. **Workflow first, agent where needed.** Use fixed code steps for predictable parts; let the LLM decide only where inputs vary.
2. **Deterministic code for anything that must be exact.** Math, tolerance checks, and duplicate detection are Python functions (tools), not LLM guesses. LLMs are great at reading and judgment and unreliable at arithmetic.
3. **Few, well-described tools.** Clear names, clear descriptions of *when* to use each, strict input schemas. The model chooses tools by reading their descriptions.
4. **Structured outputs.** Make the model return JSON that matches a schema, and validate it with Pydantic before trusting it.
5. **Guardrails:** step limits, timeouts, and input validation on every tool call. Never let the model trigger an irreversible action (a payment) on its own.
6. **Human-in-the-loop** for high-stakes or low-confidence decisions.
7. **Audit trail / observability:** log every model call and tool call with inputs, outputs, tokens, cost, and latency. In finance this is a hard requirement, and it makes a great demo ("here's exactly why it flagged this").
8. **Evals from day one:** a set of test invoices with known correct outcomes, plus a script that scores the agent. This is how you know a prompt change helped rather than hurt. Most hackathon teams skip it, so it sets you apart.
9. **Provider-agnostic boundary:** keep model calls behind one small module, so switching providers (your hackathon credits may not be for the same one) is a small change.
10. **Cost awareness:** track tokens per run, and use cheaper models for simple sub-tasks once evals prove they're good enough.
11. **Prompts are code:** keep them in files, version them, and change them deliberately (and re-run the evals).

### 2.4 Check yourself

1. An invoice says 100 units at $10; the PO says 100 at $10; the goods receipt says 90. Which part of the 3-way match fails, and what should the agent do?
2. Why should the "is the total within 1% tolerance?" check be a Python function and not something the LLM decides?
3. You accidentally commit your API key to a public GitHub repo. What's the fix? (Hint: deleting the commit isn't enough. *Revoke the key* first.)
4. What's one reason *not* to start with a framework when you're learning?

---

## Entry 3 (2026-11-29): Free models (open weights, running locally) and git/GitHub basics

### 3.1 Closed vs open-weight models

- **Closed models** (Claude, GPT, Gemini): you can only use them through the company's paid API. The model files (the "weights") are secret. They're the most capable.
- **Open-weight models** (Qwen, Llama, Mistral, Gemma, DeepSeek): the company publishes the weights, and anyone can download and run them. **Hugging Face (HF)** is the "GitHub for models", where they are hosted.
- **Weights** = the billions of numbers learned during training. A "14B" model has 14 billion of them. More parameters usually means smarter, but also slower and more memory-hungry.

### 3.2 Three ways to use an open model, and why we picked local

| Option | Cost | Catch |
|--------|------|-------|
| HF's hosted API (Inference Providers) | Free accounts get ~$0.10/month at most; several reports say that allowance was removed in Oct 2026 | Effectively not free for real use |
| Other free hosted tiers (Groq, Google Gemini free tier, OpenRouter free models) | Free with rate limits | Limits change often; some free tiers may use your data for training |
| **Run it on your own PC** | **Free** (just electricity) | Needs a good GPU. **You have one** (RTX 5070 Ti, 16 GB) |

**Ollama** is the standard easy tool for running models locally. It downloads a model and serves it on your machine at `http://localhost:11434`. It can also pull models straight from Hugging Face (`ollama pull hf.co/<user>/<repo>`).

**Sizing a model to your GPU.** The model must fit in **VRAM** (the GPU's own memory) to run fast.
- Full precision is 2 bytes per parameter, so a 14B model needs ~28 GB. Too big.
- **Quantization** shrinks the weights to fewer bits (e.g. 4-bit, written "Q4"), so ~0.6 GB per billion parameters. A 14B model drops to ~9 GB and fits in 16 GB, with room left over for the conversation (the context also uses VRAM). Quality drops a little, usually acceptable.
- **GGUF** is the file format quantized models come in for Ollama and llama.cpp.
- Rule of thumb for 16 GB of VRAM: 7–14B models at Q4 run comfortably; ~30B models only if they're "MoE" (mixture-of-experts, where only part of the model runs per word).

**The honest trade-off.** A local 8–14B model is noticeably weaker than Claude or GPT at long, multi-step tool use. It forgets instructions, calls the wrong tool, or returns broken JSON more often. We handle this the way industry does:
- keep the deterministic checks in Python (the model just calls them),
- use strict schemas and **validate every output**, retrying with the error message if it's invalid,
- keep the tool list small and the prompts clear,
- measure with **evals**, so we *know* how good it is instead of guessing.

The upside: an agent that works well on a small model will work *even better* when you switch to a frontier model at the hackathon with the $2.5k credits.

### 3.3 The "OpenAI-compatible API": the industry's common plug

Many providers copy the request format of OpenAI's Chat Completions API: Ollama, vLLM, Groq, Hugging Face, OpenRouter, and others (AWS Bedrock also offers an OpenAI-compatible endpoint). So the same Python code (the `openai` library) can talk to any of them. You change only two settings:

```python
from openai import OpenAI
client = OpenAI(base_url="http://localhost:11434/v1", api_key="ollama")  # local Ollama
# client = OpenAI(base_url="https://<hackathon-provider>/v1", api_key=KEY)  # later: one-line swap
```

**Best practice it follows:** "provider-agnostic boundary" (Entry 2, B9). We'll still wrap this in our own small `llm.py` module, so even a provider that *isn't* OpenAI-compatible (like Anthropic's native API) is a small change in one file.

### 3.4 Git and GitHub basics (the commands you're about to run)

- **git** = version control on your machine: a history of snapshots ("commits") of your project.
- **GitHub** = a website that hosts a copy of your git repository (a "remote") so it's backed up and visible.
- **Repository (repo)** = the project folder plus its full history.

| Command | What it does |
|---------|--------------|
| `git init -b main` | Turns this folder into a git repo, with the main branch named `main` (the modern default; older tools used `master`) |
| `git add .` | "Stages" all files: marks them to go into the next snapshot. `.gitignore` decides what's skipped (e.g. `.env`) |
| `git status` | Shows what's staged, changed, or untracked. **Check this before every commit**, so you never commit secrets by accident |
| `git commit -m "msg"` | Saves the staged snapshot with a message |
| `git remote add origin <url>` | Tells your local repo where the GitHub copy lives; `origin` is the conventional nickname |
| `git push -u origin main` | Uploads your commits. `-u` remembers the pairing, so next time a plain `git push` works |

**Best practices:**
- **Conventional Commits:** start messages with a type, like `feat:` (new feature), `fix:` (bug fix), `docs:`, `chore:` (housekeeping), `test:`, or `refactor:`. Example: `feat: add PO lookup tool`. Many companies use this, and it makes history readable.
- **Small, frequent commits**, one logical change each.
- **`.gitignore` before the first commit**, so secrets and junk never enter history. Once a file is committed, deleting it later doesn't remove it from the history.
- Create the GitHub repo **empty** (no README or license from GitHub). Otherwise your first push is rejected, because GitHub has a commit your local repo doesn't.

### 3.5 Check yourself

1. Why can't you just download a 14B model at full precision onto a 16 GB GPU? What makes it fit?
2. Your agent works with Ollama locally. At the hackathon you get an OpenAI-compatible endpoint. What do you change in the code?
3. You ran `git add .` and `git status` shows `.env` in the list. What went wrong, and what do you do *before* committing?

---

## Entry 4 (2026-11-30): Design docs, and the architecture ideas behind ours

Our design lives at `docs/design/2026-11-30-ap-invoice-agent-design.md`. This entry explains the *ideas* in it, which are reusable for any agent, including the one you'll build at the hackathon.

### 4.1 Why engineers write a design doc before coding

At most tech companies, any non-trivial project starts with a short design doc (Google calls them "design docs", Amazon writes "6-pagers", others say "RFCs"). It forces you to settle **what** and **why** before **how**, and it's far cheaper to change a paragraph than a codebase. The standard sections, all in ours:
- **Goals / non-goals:** what's in and what's explicitly *out*. Non-goals stop scope creep ("let's also add OCR!").
- **Anti-goals:** outcomes that count as failure even if the code runs. Ours: approving a bad invoice.
- **Constraints:** hardware, money, time, rules.
- **Approaches considered:** alternatives and why they lost. Reviewers trust a design more when they see the options were weighed.
- **Milestones:** small, checkable chunks. Each ends with something that *works*.

**Hackathon tip:** spend the first 20–30 minutes of the 6 hours writing a one-page version of this. It feels slow, but it's the single biggest predictor of finishing.

### 4.2 "The LLM proposes, code disposes"

The most important architecture idea in this project, and in enterprise AI in general.
- The LLM is good at **fuzzy** work: reading a messy PDF, deciding what to look into, explaining findings in plain English.
- Code is good at **exact** work: arithmetic, comparing numbers to tolerances, matching IDs, enforcing rules.
- So the LLM never has the final say on money. A **policy gate** in plain Python re-checks everything and can only make the result *more cautious*. If the model says "approve" but a check failed, the gate overrides it to "flagged" and logs that it did.

This is a form of **defense in depth**: several independent layers of protection, so one failing layer (the model hallucinating) doesn't cause harm.

### 4.3 Workflow + agent hybrid

Our pipeline is mostly a fixed **workflow** (ingest → extract → investigate → policy → outcome), with an **agent** in only one step (investigate), where the right next action depends on the invoice. That's the "workflow first, agent where needed" practice (Entry 2, B1).

We'll also build a **baseline**: the same pipeline with the agent replaced by "run every check in order." If the agent doesn't beat the baseline, the agent isn't earning its cost. Comparing against a simple baseline is standard in ML and in any serious engineering evaluation. Always ask: "better than what?"

### 4.4 Separation of concerns

Each module has one job: `ingest` reads PDFs, `extraction` transcribes, `checks` judges, `agent` orchestrates, `policy` enforces, `audit` records. Benefits:
- each part can be **tested alone**,
- each part can be **measured alone** (e.g. "extraction is 97% accurate, but decisions are 85%" tells you where to look),
- each part can be **swapped** (a new model, a new UI) without touching the rest.

### 4.5 Dependency injection and the FakeLLM

The agent doesn't create its own model client; it's **handed one** (that's "dependency injection"). In tests we hand it a **FakeLLM** that returns scripted replies ("first call `get_purchase_order`, then `submit_decision`"). So we can test the loop's logic (tool dispatch, error handling, step limits) instantly, for free, with no GPU, and get the same result every time. Real-model behavior is tested separately by evals.

**Test pyramid:** many fast unit tests at the bottom (pure functions), fewer integration tests in the middle (FakeLLM), a few slow end-to-end evals at the top (the real model).

### 4.6 Evals: measuring something that isn't deterministic

The same prompt can produce different outputs, so "it worked when I tried it" means little. Evals fix that:
- **A labeled dataset:** inputs with known correct answers (our ~30 scenario invoices).
- **Metrics that match the business risk.** Our headline is the **false approval rate**: how often a *bad* invoice got approved. In finance that's the expensive mistake. A false flag just costs a human a minute.
- **Precision and recall** for the problems found:
  - *Precision* = of the problems the agent reported, how many were real? (Low precision = crying wolf.)
  - *Recall* = of the real problems, how many did the agent catch? (Low recall = missing fraud.)
- **Dev/test split:** tune prompts while looking at the dev cases only, and score on held-out test cases you never tune against. Otherwise you **overfit**: the prompt gets great at the cases you've seen and no better at new ones.

### 4.7 Guardrails on the loop

Agents fail in predictable ways, so the loop defends against each:
- **Infinite loops** → max 12 steps, plus a detector for the same call repeated.
- **Hangs** → an overall timeout.
- **Model chats instead of acting** → one nudge ("call a tool or submit your decision").
- **Bad tool arguments** → validate before running; send the error back as the tool result so the model can fix it.
- **Any guardrail trips** → the outcome is NEEDS_REVIEW. *Fail safe*: when unsure, hand it to a human.

### 4.8 A gotcha worth remembering: context length on Ollama

Ollama's default context window is small. If your prompt plus history is longer, the **oldest text gets silently cut**, often the system prompt with all your rules! Symptom: the agent "forgets" instructions. Fix: start the Ollama server with `OLLAMA_CONTEXT_LENGTH=16384` (or more). Larger contexts use more VRAM.

### 4.9 Vocabulary

Design doc / RFC, non-goal, anti-goal, defense in depth, baseline, separation of concerns, dependency injection, FakeLLM / test double, test pyramid, precision, recall, overfitting, dev/test split, fail safe, src layout (Python's standard folder structure: your package lives in `src/`, which stops tests from accidentally importing code that isn't installed).

### 4.10 Check yourself

1. The agent says APPROVE, but `three_way_match` found a 5% price difference. What happens, and which component makes it happen?
2. Your agent catches every real problem but also flags half the clean invoices. Is precision or recall low? Which matters more for a demo to a finance team, and why do both matter?
3. Why test the agent loop with a FakeLLM instead of the real model?
4. Your agent suddenly ignores a rule in the system prompt on long invoices only. What's the first thing you'd check?

---

## Entry 5 (2026-11-30): From design to implementation plan

You approved the design. Before writing code, I wrote an **implementation plan** for milestone 1: `docs/plans/2026-11-30-m1-setup-first-model-call.md`. This entry explains what a plan is and the practices built into it.

### 5.1 Design doc vs implementation plan

- The **design doc** says *what* we're building and *why*: goals, the flow, the rules. It changes rarely.
- The **implementation plan** says *how*, broken into small steps: which files, which function names and signatures, which tests. Each milestone gets one.

Why bother? When the plan fixes the names and interfaces up front, the pieces fit together. Without it, `chat()` in one file and `send_chat()` in another becomes a bug. On a team, a plan also lets several people (or AI agents) work at once without stepping on each other.

### 5.2 Tasks, interfaces, and "done when"

The plan has 6 tasks. Each one ends in something you can test on its own: scaffold → settings → LLM adapter → CLI → bake-off → docs. Every task lists:
- **Files** it creates or changes.
- **Interfaces:** what it **consumes** from earlier tasks and **produces** for later ones (exact names and types). This is a contract between parts of the code.
- **Steps**, each with a check (a test or a command with its expected output).

### 5.3 TDD (test-driven development)

Each code task follows **red → green → refactor**:
1. **Red:** write a test for the behavior you want, then run it and watch it *fail*. A test you've never seen fail might not test anything.
2. **Green:** write the minimum code to make it pass.
3. **Refactor:** clean up while the tests keep you safe.

The test also documents the behavior. For example, `test_bad_tool_json_does_not_crash` tells future you that this case was thought about.

### 5.4 "Review focus": designing for the unhappy path

A spec describes what should happen. Real software also meets inputs the spec never mentions. The plan names the five most likely to bite in M1 and gives each one a test:
1. Ollama isn't running → a friendly message, not a 40-line traceback.
2. The model isn't downloaded → tell the user the exact fix (`ollama pull <model>`).
3. A small model writes broken JSON for tool arguments → don't crash; keep the raw text so the agent can ask again.
4. "Thinking" models put `<think>…</think>` in their answer → strip it.
5. A server leaves out token counts → record 0 instead of crashing.

The industry name for this mindset is **defensive programming** at the boundary. Anything coming from outside your code (a network, a model, a user, a file) can be wrong, so you check it there.

### 5.5 Don't hand-roll what the library already does

The plan uses the `openai` client's built-in retries (`max_retries`, with **exponential backoff**: wait 0.5 s, then 1 s, then 2 s…) instead of writing our own retry loop. Rule of thumb: well-used libraries have already fixed the edge cases you haven't thought of yet.

### 5.6 Small commits with Conventional Commit messages

Each task ends in a commit (you run the commands): `build:` for tooling, `feat:` for features, `docs:` for docs. Small commits make history readable and make it easy to undo one thing without undoing everything.

### 5.7 Vocabulary

Implementation plan, interface / contract, TDD, red-green-refactor, unhappy path, defensive programming, exponential backoff, mocking (faking a dependency in tests; we'll fake the HTTP layer with `httpx.MockTransport`).

### 5.8 Check yourself

1. Why write the test *before* the code, and why run it to watch it fail first?
2. Task 4 (the CLI) uses `get_llm`, which Task 3 produces. If Task 3 renamed it to `make_llm` without updating the plan, what would break, and when would you find out?
3. Name two "unhappy path" inputs for a feature you've built before that the spec never mentioned.
4. Why use the library's retries instead of a `for` loop with `time.sleep`?

---

## Entry 6 (2026-11-30): Milestone 1 code, explained line by line, and how tests work (from zero)

From here on, every code step gets two levels of explanation:
- **High level:** what each file is for and how the pieces connect.
- **Low level:** the actual code, line by line where it matters.

Tests get the same treatment, starting from zero. Open the files next to this entry as you read.

### 6.1 The big picture: what we built

```
pyproject.toml        the project's ID card: name, dependencies, tool settings
.python-version       "3.13": which Python uv uses
uv.lock               exact versions of every installed package (generated; commit it)
.env.example          example settings (committed). Your real .env is git-ignored.
src/ap_agent/
  __init__.py         marks the folder as a package; holds __version__
  config.py           Settings: reads AP_* env vars / .env into one typed object
  llm.py              the ONLY file that talks to a model
  cli.py              the `ap` command (`ap hello`)
tests/
  __init__.py         makes tests/ a package so tests can `from tests.fakes import ...`
  fakes.py            FakeLLM + make_response(): stand-ins used by tests
  test_package.py     1 test
  test_config.py      4 tests
  test_llm.py         9 tests
  test_cli.py         4 tests
scripts/smoke_test.py the model bake-off (results come once models are downloaded)
```

**What happens when you type `uv run ap hello`:**

```
you ──► uv run ap hello
         │  uv makes sure .venv matches uv.lock, then runs the `ap` entry point
         ▼
cli.py   hello()  ── get_llm() ──► llm.py  OpenAICompatClient(settings)
         │                                   ▲
         │                         config.py get_settings() reads AP_* env vars / .env
         ▼
llm.py   chat([{"role": "user", "content": "Say hello..."}])
         │  openai library sends HTTP POST http://localhost:11434/v1/chat/completions
         ▼
Ollama   runs the model on your GPU, returns JSON
         ▼
llm.py   converts that JSON into OUR LLMResponse (content, tool_calls, tokens, latency)
         ▼
cli.py   prints the reply + "model=… tokens=…/… latency=…ms"
```

Notice the direction of dependencies: `cli.py` knows about `llm.py`, and `llm.py` knows about `config.py` and `openai`. Nothing else will ever import `openai`. That one rule is what makes "swap the provider by editing `.env`" true.

### 6.2 Core concepts this milestone touches (tokens, messages, temperature)

- **Token:** models don't read letters or words. They read **tokens**, chunks of text of roughly ¾ of a word on average ("invoice" might be 1 token, "reconciliation" 3). Everything is counted in tokens: how much you can send (the **context window**, which we set to 16,384), how long a reply takes, and with paid APIs, the cost. `input_tokens` = what we sent; `output_tokens` = what the model generated.
- **How a model "replies":** it predicts the next token, appends it, predicts the next, and so on. That's why replies stream out word by word, and why longer outputs take longer.
- **Chat messages:** a conversation is a list of dicts, each with a `role`:
  - `system`: standing instructions ("You are an AP clerk. Never approve without a PO.")
  - `user`: the human's (or our program's) input
  - `assistant`: the model's earlier replies
  - `tool`: the result of a tool the model asked us to run (milestone 5)

  The model has **no memory** between calls. Every call, you send the whole conversation again. That's why context length matters.
- **Temperature:** at each step the model has a probability for every possible next token. Temperature 0 means "always take the most likely one". It's as repeatable as possible, which is what you want for finance. Higher temperatures pick less likely tokens sometimes, which is "creative".
- **Seed:** the random-number starting point. A fixed seed makes any leftover randomness repeatable. Even so, GPUs can give tiny run-to-run differences. That's why the bake-off runs each check 3 times.

### 6.3 Project files (Task 1), line by line

**`pyproject.toml`**: the standard config file for a Python project (defined by PEP 621, an official Python standard).

```toml
[project]
name = "ap-agent"               # the distribution name (what you'd `pip install`)
version = "0.1.0"               # semantic versioning: MAJOR.MINOR.PATCH
requires-python = ">=3.13"
dependencies = ["httpx2>=2.16.2", "openai>=3.60.0", ...]   # needed to RUN the app
```
- `dependencies` were added by `uv add openai ...`, which also installs them and updates `uv.lock`. `>=3.60.0` means "this version or newer". The *exact* versions live in `uv.lock`.
- **Why a lockfile?** `pyproject.toml` says what's *allowed*; `uv.lock` records what was *actually installed*, down to every sub-dependency. Commit it, and anyone (or you at the hackathon) gets the identical environment with `uv sync`. "Works on my machine" stops being a problem. This is a **reproducible build**.

```toml
[project.scripts]
ap = "ap_agent.cli:app"
```
- An **entry point**: "create a command named `ap` that calls the object `app` in the module `ap_agent.cli`". That's why `uv run ap hello` works.

```toml
[build-system]
requires = ["uv_build>=0.12.1,<0.13.0"]
build-backend = "uv_build"
```
- How to turn the source into an installable package. uv installs *our own project* into `.venv` in "editable" mode, so code changes take effect immediately, without reinstalling.

```toml
[dependency-groups]
dev = ["pytest>=9.2.0", "ruff>=0.17.6"]
```
- **Dev dependencies:** needed to *develop* (test, lint), not to *run* the app. Added with `uv add --dev`. Keeping them separate keeps production installs small.

```toml
[tool.ruff]
line-length = 100
target-version = "py313"
extend-exclude = ["docs"]
[tool.ruff.lint]
select = ["E", "F", "I", "UP", "B", "SIM"]
```
- **ruff** is two tools in one:
  - A **linter** (`ruff check`) finds likely bugs and bad patterns. The rule families we turned on:
    - `E`: pycodestyle (PEP 8 style errors)
    - `F`: pyflakes (unused imports, undefined names: real bugs)
    - `I`: import sorting
    - `UP`: pyupgrade (use modern syntax for our Python version)
    - `B`: bugbear (common bug patterns, like mutable default arguments)
    - `SIM`: simplify (code that could be simpler)
  - A **formatter** (`ruff format`) rewrites code into one consistent style, so nobody argues about spacing.
  - `extend-exclude = ["docs"]`: this ruff version also reformats Python code *inside Markdown*. It tried to change this append-only file, so we excluded `docs/`.

```toml
[tool.pytest.ini_options]
testpaths = ["tests"]
addopts = "-ra --strict-markers"
```
- `testpaths`: where pytest looks for tests.
- `-ra`: print a short summary of every non-passing test at the end.
- `--strict-markers`: a typo in a test marker becomes an error instead of being silently ignored.

**`.python-version`** contains `3.13`. uv reads it and uses (downloading if needed) exactly that Python. 3.14 is newest, but some libraries lag behind a new release, so one version back is the safe choice.

**`src/ap_agent/__init__.py`**
```python
from importlib.metadata import version
__version__ = version("ap-agent")
```
- A folder with `__init__.py` is a **package** (importable as `ap_agent`).
- `importlib.metadata.version("ap-agent")` reads the version from the *installed* package metadata, which came from `pyproject.toml`. So the version is written in exactly one place. This is the **single source of truth** principle: duplicate facts drift apart.

**Why the `src/` folder?** If the package sat at the top level, `import ap_agent` could import the raw folder even when the package isn't installed properly. Tests would then pass on your machine and fail elsewhere. With `src/`, tests can only import the *installed* package.

**Two surprises during setup (lessons, not just trivia):**
1. `uv init` copied your git name *and email* into `pyproject.toml`. Since this repo is public, I removed the email. **Lesson:** read what generators write before committing it.
2. The installed `openai` library is version **3.60** and uses a networking library called **`httpx2`**, not the older `httpx` I'd planned. I found this by inspecting the installed package, not from memory. **Lesson:** libraries change. Check the version you actually have (`inspect.signature(...)`, `dir(module)`, the docs) before writing code against it.

### 6.4 `config.py` (Task 2): high level

**Purpose:** one typed object holding all settings, filled from environment variables or a `.env` file, with safe defaults. This is the **12-factor app** practice (a well-known set of rules for building apps): *config lives in the environment, not in code*. The same code then runs against local Ollama, a hosted API at the hackathon, or a test server, and only the environment differs.

**Where a value comes from (highest priority first):**
1. Arguments passed in code: `Settings(llm_model="x")` (tests use this)
2. Real environment variables: `AP_LLM_MODEL=x`
3. The `.env` file
4. The default written in the class

### 6.5 `config.py`: low level

```python
from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
```
- **Pydantic** is a library that *validates data against type hints*. You declare fields with types, and Pydantic checks and converts incoming data, raising a clear error if it doesn't fit. `BaseSettings` (from `pydantic-settings`) is a Pydantic model that also knows how to read env vars and `.env` files.

```python
    model_config = SettingsConfigDict(
        env_prefix="AP_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )
```
- `model_config` is a special attribute Pydantic reads for class-wide options.
- `env_prefix="AP_"`: the field `llm_model` is read from `AP_LLM_MODEL`. The prefix prevents clashes with other programs' variables (lots of tools read `MODEL` or `API_KEY`).
- `extra="ignore"`: unknown keys in `.env` aren't an error.

```python
    llm_base_url: str = Field(default="http://localhost:11434/v1", description="...")
    llm_timeout_s: float = Field(default=120.0, gt=0, description="...")
    llm_max_retries: int = Field(default=2, ge=0, description="...")
```
- `name: type = default` is a **class attribute with a type annotation**. Pydantic turns each one into a validated field.
- `Field(...)` adds rules: `gt=0` means "greater than 0" and `ge=0` means "≥ 0". `AP_LLM_TIMEOUT_S=-5` fails *at startup* with a clear message, instead of misbehaving later. This is called **fail fast**.
- **Type conversion:** environment variables are always strings. Pydantic converts `"5"` into `5.0` because the field is `float`. `test_env_vars_override_defaults` checks this.

```python
    llm_api_key: SecretStr = Field(default=SecretStr("ollama"), ...)
```
- `SecretStr` wraps a string so that printing or logging it shows `**********`. To get the real value you must ask explicitly: `.get_secret_value()`. Keys leak most often through logs and error messages, so this makes leaking hard by accident. It's a **secure by default** practice.

```python
@lru_cache
def get_settings() -> Settings:
    return Settings()
```
- `@lru_cache` is a **decorator**: a function that wraps another function to add behavior. This one remembers the result, so the first call builds `Settings()` (reading `.env`) and later calls return the same object instantly.
- `-> Settings` is a return **type hint**. Python doesn't enforce it at runtime, but editors and tools use it, and it documents the function.

**`.env.example`** lists every setting with its default and a comment. New users copy it to `.env`. The real `.env` is in `.gitignore`, so secrets never reach GitHub. A test checks that the example file actually loads.

### 6.6 `llm.py` (Task 3): high level

This file is an **adapter**, a design pattern: it converts one interface (the `openai` library's objects) into the interface *our* app wants (`LLMResponse`). The rest of the app only ever sees our types. If we swap libraries or providers, only this file changes.

It has five parts:
1. `ToolCall` and `LLMResponse`: our data types.
2. `LLMError`: our one error type, with messages safe to show a user.
3. `LLMClient`: the **interface** (what any LLM must look like).
4. `OpenAICompatClient`: the real implementation.
5. `get_llm()`: the one place the app gets an LLM, which tests can replace.

### 6.7 `llm.py`: low level

**Data types**
```python
@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: dict | None
    raw_arguments: str
```
- `@dataclass` auto-writes the boring methods for a class that mostly holds data: `__init__` (so `ToolCall(id=..., name=...)` works), `__repr__` (nice printing), and `__eq__` (two ToolCalls with equal fields are `==`, which our tests rely on).
- `frozen=True` makes instances **immutable**: assigning `tc.name = "x"` raises an error. An LLM reply is a record of what happened, and records shouldn't change after the fact (important for audit trails later).
- `dict | None` means "a dict, or None". `None` here means "the model wrote broken JSON". It's an explicit, type-visible way to say "might be missing".
- Why a dataclass here but Pydantic in config? Pydantic *validates* untrusted input (env vars). These objects are built by our own code from already-parsed data, so a plain dataclass is lighter and enough.

**The interface**
```python
class LLMClient(Protocol):
    def chat(self, messages: list[dict], *, tools: list[dict] | None = None,
             response_format: dict | None = None) -> LLMResponse: ...
```
- A `Protocol` describes a *shape*: "anything that has a `chat` method with this signature". Classes don't need to inherit from it. `FakeLLM` never mentions `LLMClient`, yet it counts as one because it has a matching `chat`. This is **structural typing** (also called "duck typing, but checked": if it quacks like a duck...).
- The body `...` (Ellipsis) means "no implementation here; this is only a description".
- The `*` in the parameter list makes everything after it **keyword-only**: you must write `chat(msgs, tools=[...])`, not `chat(msgs, [...])`. That prevents mixing up arguments with similar types.
- `= None` defaults make `tools` and `response_format` optional.

**Building the real client**
```python
def __init__(self, settings: Settings, *, http_client: httpx2.Client | None = None):
    self._settings = settings
    self._client = openai.OpenAI(
        base_url=settings.llm_base_url,
        api_key=settings.llm_api_key.get_secret_value(),
        timeout=settings.llm_timeout_s,
        max_retries=settings.llm_max_retries,
        http_client=http_client,
    )
```
- The settings are **passed in** rather than read inside, which is **dependency injection**: the caller decides what the object depends on. Tests pass test settings; the app passes real ones.
- The leading underscore in `self._client` is a Python convention for "internal, don't touch from outside".
- `http_client`: normally `None` (the openai library makes a real network client). Tests pass a client with a fake transport. That one seam is what lets us test this class with no network.
- `max_retries`: the library's built-in retry with exponential backoff (Entry 5.5).

**Making the call**
```python
optional: dict = {}
if tools is not None:
    optional["tools"] = tools
...
completion = self._client.chat.completions.create(
    model=s.llm_model, messages=messages, temperature=0, seed=s.llm_seed, **optional,
)
```
- `**optional` **unpacks a dict into keyword arguments**: if `optional == {"tools": [...]}`, the call becomes `create(..., tools=[...])`. If it's empty, nothing extra is sent. We avoid sending `"tools": null` because some servers reject it.
- Under the hood, `create(...)` sends an HTTP POST to `{base_url}/chat/completions` with a JSON body like:
  ```json
  {"model": "qwen3:14b", "messages": [{"role": "user", "content": "hi"}], "temperature": 0, "seed": 42}
  ```
  and gets back JSON like:
  ```json
  {"model": "qwen3:14b",
   "choices": [{"message": {"role": "assistant", "content": "Hello!"}, "finish_reason": "stop"}],
   "usage": {"prompt_tokens": 12, "completion_tokens": 3}}
  ```
  This JSON format is the "OpenAI-compatible API" that Ollama, vLLM, Groq and many others copy.

**Timing**
```python
start = time.perf_counter()
... the call ...
latency_ms = (time.perf_counter() - start) * 1000
```
- `perf_counter()` is a high-resolution clock meant for measuring durations. (`time.time()` can jump if the system clock changes.) Multiply by 1000 to turn seconds into milliseconds.

**Turning library errors into our error**
```python
except (openai.APIConnectionError, openai.APITimeoutError) as e:
    raise LLMError(f"Can't reach the model server at {s.llm_base_url}. Is Ollama running?") from e
except openai.NotFoundError as e:
    raise LLMError(f"Model '{s.llm_model}' not found on the server. Try: ollama pull {s.llm_model}") from e
except openai.APIError as e:
    raise LLMError(f"Model server error: {e}") from e
```
- `try/except` catches exceptions. `except (A, B) as e` catches either type and names it `e`.
- **Order matters:** Python checks `except` clauses top to bottom, and `APIError` is the *parent* of the others (an exception hierarchy). If `APIError` came first, it would catch everything and the specific messages would never run. **Rule: most specific first.**
- `raise NewError(...) from e` **chains** exceptions: the new error keeps the original as its "cause", so a developer debugging can still see the real low-level error. The user sees only our friendly message.
- Why translate at all? Callers (the CLI now, the agent later) only need to handle **one** error type, `LLMError`, and never need to know about `openai`. Errors stay inside the adapter like everything else.
- The f-strings (`f"...{s.llm_model}..."`) insert values into text.

**Parsing the reply**
```python
message = completion.choices[0].message
usage = completion.usage
return LLMResponse(
    content=_clean_content(message.content),
    tool_calls=[_to_tool_call(tc) for tc in (message.tool_calls or [])],
    model=completion.model,
    input_tokens=usage.prompt_tokens if usage else 0,
    output_tokens=usage.completion_tokens if usage else 0,
    latency_ms=latency_ms,
)
```
- `choices[0]`: the API can return several alternative replies; we ask for one, so we take the first.
- `message.tool_calls or []`: if `tool_calls` is `None`, use an empty list instead (`x or y` returns `y` when `x` is "falsy": None, empty, 0).
- `[_to_tool_call(tc) for tc in ...]` is a **list comprehension**: "build a list by applying this to each item". It's the same as a `for` loop with `append`, in one line.
- `usage.prompt_tokens if usage else 0` is a **conditional expression** (one-line if/else). This handles servers that omit `usage`.

**Helpers**
```python
_THINK_BLOCK = re.compile(r"^\s*<think>.*?</think>\s*", flags=re.DOTALL)
```
- A **regular expression** (a pattern for matching text), compiled once at import time for speed:
  - `^`: start of text
  - `\s*`: any whitespace
  - `<think>` and `</think>`: the literal tags
  - `.*?`: any characters, **non-greedy**, so it stops at the *first* `</think>`
  - `re.DOTALL`: lets `.` match newlines too (thinking spans many lines)
  - The `r"..."` raw string stops Python from interpreting the backslashes itself.
- `_clean_content` replaces that block with `""`. A leading underscore on a module-level name means "private to this module".

```python
def _to_tool_call(tc) -> ToolCall:
    raw = tc.function.arguments or ""
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        parsed = None
    if not isinstance(parsed, dict):
        parsed = None
    return ToolCall(id=tc.id, name=tc.function.name, arguments=parsed, raw_arguments=raw)
```
- Tool arguments arrive as a **JSON string**, written by the model one token at a time, so it can be malformed. `json.loads` turns valid JSON text into Python objects and raises `JSONDecodeError` otherwise.
- We catch that and set `None` instead of crashing. Even *valid* JSON like `[1, 2]` isn't usable as named arguments, so `isinstance(parsed, dict)` filters it out.
- Keeping `raw_arguments` means the agent loop (milestone 5) can show the model exactly what it wrote and ask it to fix it. This is **graceful degradation**: one bad reply shouldn't take the whole program down.

```python
def get_llm(settings: Settings | None = None) -> LLMClient:
    return OpenAICompatClient(settings or get_settings())
```
- A **factory function**: the one place that decides which concrete LLM the app uses. The return type is the *interface* `LLMClient`, not the concrete class, so callers depend on the shape, not the implementation.

### 6.8 `cli.py` (Task 4)

**High level:** the user-facing layer. It does only three things: get an LLM, call it, and print the result or a friendly error. There's no business logic here, so it stays thin and easy to test.

**Low level**
```python
app = typer.Typer(no_args_is_help=True, help="AP Invoice Agent.")
```
- **Typer** builds command-line apps from normal Python functions. It reads your type hints and defaults to create options, `--help` pages, and argument validation.
- `no_args_is_help=True`: typing just `ap` shows help instead of doing nothing.

```python
@app.callback()
def main() -> None:
    """AP Invoice Agent: ..."""
```
- With only one command, Typer would make `ap` *itself* run `hello`. Registering a callback forces a "group" layout: `ap <command>`. Then `ap process` and `ap review` can be added later without changing how `ap hello` is called.

```python
@app.command()
def hello(prompt: str = typer.Option("Say hello in one short sentence.", help="...")) -> None:
```
- `@app.command()` registers the function as the subcommand `hello` (the function's name becomes the command's name).
- `typer.Option(default, help=...)` makes `--prompt "..."` an optional flag with that default. The docstring becomes the command's help text.

```python
    llm = get_llm()
    try:
        resp = llm.chat([{"role": "user", "content": prompt}])
    except LLMError as e:
        typer.echo(f"Error: {e}", err=True)
        raise typer.Exit(code=1) from None
```
- `typer.echo(..., err=True)` prints to **stderr** (standard error), not **stdout** (standard output). Programs have two output channels: stdout for results, stderr for problems. Scripts can then capture results without errors mixed in.
- `raise typer.Exit(code=1)` ends the program with **exit code 1**. Exit codes are how programs report success to other programs: 0 = success, anything else = failure. CI systems and scripts check them. PowerShell shows the last one in `$LASTEXITCODE`.
- `from None` hides the chained exception, so the user sees one clean line, not a traceback.

```python
    typer.echo(resp.content or "(no text in reply)")
    stats = (f"model={resp.model} tokens={resp.input_tokens}/{resp.output_tokens} "
             f"latency={resp.latency_ms:.0f}ms")
    typer.secho(stats, dim=True)
```
- `:.0f` in an f-string formats a float with 0 decimal places (`1234.567` → `1235`).
- `secho` = "styled echo"; `dim=True` prints it greyed out.
- Two f-strings side by side inside parentheses are joined automatically (implicit string concatenation), which keeps long lines readable.

**Real-world check:** with Ollama running but no model pulled, `uv run ap hello` printed
`Error: Model 'qwen3:14b' not found on the server. Try: ollama pull qwen3:14b` and exited with code 1. That's the exact unhappy path from the plan, working against the real server.

### 6.9 Testing from zero

#### What a test is

A **test** is a small program that runs your code with a known input and checks the output. Instead of manually running `ap hello` after every change and eyeballing it, you run 18 tests in one second and they tell you exactly what broke. That gives you:
- **Confidence to change code:** a refactor that breaks something fails a test immediately (a **regression** is when something that used to work breaks).
- **Living documentation:** a test named `test_bad_tool_json_does_not_crash` tells you that case was handled on purpose.
- **Design pressure:** code that's hard to test is usually badly structured. Making `llm.py` testable forced the clean adapter design.

#### How pytest finds and runs tests

When you run `uv run pytest`:
1. pytest looks in `testpaths` (`tests/`) for files named `test_*.py`.
2. Inside them, it collects every function whose name starts with `test_`.
3. It runs each one. A test **passes** if it finishes without an exception and **fails** if anything raises, usually a failed `assert`.
4. It prints a report.

```
tests/test_llm.py::test_plain_reply_is_parsed PASSED      <- -v (verbose) shows each test
18 passed in 1.00s                                        <- -q (quiet) shows only this
```
- `ERROR ... during collection` (which you saw when the module didn't exist) means pytest couldn't even *import* the test file. That's different from a test *failing*.
- Run one file: `uv run pytest tests/test_llm.py`. Run one test: `uv run pytest tests/test_llm.py::test_plain_reply_is_parsed`. Run tests whose name matches a word: `uv run pytest -k think`.

#### `assert`, and why pytest's failures are readable

```python
assert resp.content == "Hello!"
```
`assert <condition>` does nothing if the condition is true and raises `AssertionError` if it's false. pytest rewrites asserts behind the scenes so a failure shows both values:
```
E   AssertionError: assert '<think>hmm</think>\n\nHello' == 'Hello'
```
That's why plain `assert` is the norm in pytest; there's no need for special `assertEqual` methods.

#### The shape of every test: Arrange, Act, Assert (AAA)

```python
def test_missing_usage_gives_zero_tokens():
    body = completion_body({"role": "assistant", "content": "hi"}, usage=None)  # Arrange
    resp = make_client(reply_with(body)).chat(USER_HI)                           # Act
    assert (resp.input_tokens, resp.output_tokens) == (0, 0)                     # Assert
```
- **Arrange:** set up inputs and fakes.
- **Act:** call the one thing being tested.
- **Assert:** check the outcome.

The blank lines between the three parts are deliberate. One behavior per test, and the name says which behavior, so a failure's name alone tells you what broke.

#### Red → green, as it actually happened

For every task, I wrote the tests first and ran them:
- Task 1: `AttributeError: module 'ap_agent' has no attribute '__version__'` (red), then I added it (green).
- Tasks 2–4: `ERROR during collection` (red, because the module didn't exist), then I wrote the module (green).

Seeing red first proves the test can fail. A test that passes before the code exists is testing nothing.

#### Test doubles: fakes, stubs, spies, mocks

A **test double** stands in for a real dependency, like a stunt double. The vocabulary:

| Kind | What it does | Ours |
|---|---|---|
| **Stub** | returns canned answers | `reply_with(body)`: the fake server always answers with `body` |
| **Fake** | a working but simplified implementation | `FakeLLM`: really implements `chat()`, from a script |
| **Spy** | records how it was called, to check later | `FakeLLM.calls`; the `captured` dict in `test_request_uses_temperature_0_seed_and_model` |
| **Mock** | pre-programmed expectations, often auto-generated (`unittest.mock`) | not used yet; we prefer simple hand-written fakes because they're easier to read |

**Why fake the LLM at all?** A real model is slow (seconds per call), needs the GPU, and isn't perfectly repeatable. Tests must be **fast, isolated, and deterministic** (same result every run). Otherwise people stop running them.

#### `tests/fakes.py`, line by line

```python
class FakeLLM:
    def __init__(self, responses: list[LLMResponse]):
        self._responses = list(responses)
        self.calls: list[dict] = []
```
- It takes a **script**: the replies to give, in order. `list(responses)` makes a copy, so popping from it doesn't modify the test's own list (a classic surprise bug).
- `self.calls` records every call, which is the spy part.

```python
    def chat(self, messages, *, tools=None, response_format=None) -> LLMResponse:
        self.calls.append({"messages": messages, "tools": tools, "response_format": response_format})
        if not self._responses:
            raise AssertionError("FakeLLM ran out of responses")
        return self._responses.pop(0)
```
- The same signature as `LLMClient.chat`, which is why it counts as an `LLMClient` (Protocol, 6.7).
- `pop(0)` removes and returns the first item, so replies come out in order.
- Running out raises immediately. If code calls the model more times than the test expected, that's a bug worth failing on loudly.

```python
def make_response(content="ok", **overrides) -> LLMResponse:
    fields = {"content": content, "tool_calls": [], "model": "fake-model", ...}
    fields.update(overrides)
    return LLMResponse(**fields)
```
- A **test data builder**: defaults for every field, so a test only spells out what it cares about: `make_response("Hi", input_tokens=10)`. `**overrides` collects any extra keyword arguments into a dict; `.update` overwrites the defaults; `LLMResponse(**fields)` unpacks the dict back into arguments.

#### `test_config.py`: monkeypatch

```python
def test_defaults_point_at_local_ollama(monkeypatch):
    for key in ["AP_LLM_BASE_URL", "AP_LLM_MODEL", "AP_LLM_API_KEY", "AP_LLM_SEED"]:
        monkeypatch.delenv(key, raising=False)
    s = Settings(_env_file=None)
```
- **Fixtures:** when a test function has a parameter named `monkeypatch`, pytest sees the name and *passes in* a ready-made helper object. Fixtures are pytest's way of providing setup to tests, and `monkeypatch` is a built-in one.
- **monkeypatch** temporarily changes things (env vars, attributes) and **automatically undoes the change after the test**. Without that, one test's `setenv` would leak into the next test, and tests would pass or fail depending on their order. That's the worst kind of flaky test.
  - `delenv(key, raising=False)`: remove the env var if it exists; don't complain if it doesn't.
  - `setenv("AP_LLM_MODEL", "gpt-oss:20b")`: set one for this test only.
- `Settings(_env_file=None)` tells pydantic-settings to ignore any real `.env` on disk, so the test checks *defaults*, not whatever your `.env` says. **A test must not depend on the machine it runs on.**

What each config test proves:
| Test | Proves |
|---|---|
| `test_defaults_point_at_local_ollama` | zero-config works against local Ollama |
| `test_env_vars_override_defaults` | env vars win over defaults, and `"5"` becomes `5.0` |
| `test_api_key_is_hidden_when_printed` | the key never shows up in `repr()`/`str()` (so not in logs) |
| `test_env_example_file_is_valid` | the file new users copy actually loads |

#### `test_llm.py`: testing the real adapter against a fake *server*

This is the cleverest part. Instead of faking `OpenAICompatClient` (that would test nothing), we run the **real** class, with the real openai library, and fake only the **network**:

```python
def make_client(handler) -> OpenAICompatClient:
    http_client = httpx2.Client(transport=httpx2.MockTransport(handler))
    return OpenAICompatClient(make_settings(), http_client=http_client)
```
- In httpx2, a **transport** is the layer that actually sends bytes over the network. `MockTransport(handler)` replaces it: every request goes to *our Python function* `handler(request)`, which returns a response. Nothing leaves your computer.
- So the full real path runs: our `chat()` → openai library builds the request → "sent" → our handler replies with JSON → openai parses it → our parsing code → `LLMResponse`. Only the wire is fake.

```python
def reply_with(body: dict, status: int = 200):
    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(status, json=body)
    return handler
```
- A function that *builds and returns another function*. The inner `handler` "remembers" `body` and `status` from the outer call; this is called a **closure**. It lets each test say `reply_with(some_body)` in one line.

```python
def test_request_uses_temperature_0_seed_and_model():
    captured = {}
    def handler(request):
        captured["url"] = str(request.url)
        captured["body"] = json.loads(request.content)
        return httpx2.Response(200, json=completion_body({...}))
    make_client(handler).chat(USER_HI)
    assert captured["body"]["temperature"] == 0
```
- Here the handler is a **spy**: it saves what was sent, and then we assert on the *request*. This proves our design rules (temperature 0, seed 42, right model, no `tools` key when there are no tools) are really sent over the wire, not just written in a docstring.

```python
def test_connection_error_becomes_friendly_llm_error():
    def handler(request):
        raise httpx2.ConnectError("connection refused", request=request)
    with pytest.raises(LLMError) as excinfo:
        make_client(handler).chat(USER_HI)
    assert "Is Ollama running?" in str(excinfo.value)
```
- The handler *raises* a connection error, exactly what happens when Ollama is off.
- `with pytest.raises(LLMError) as excinfo:` means "the code inside this block **must** raise `LLMError`; if it doesn't, the test fails". Afterwards, `excinfo.value` is the exception that was raised, so we can check its message.
- `make_settings()` sets `llm_max_retries=0`. Otherwise the openai client would retry with backoff and the test would take seconds.

What each LLM test proves:
| Test | Proves |
|---|---|
| `test_plain_reply_is_parsed` | text, model, token counts and latency are extracted |
| `test_request_uses_temperature_0_seed_and_model` | the request has the right URL, model, messages, temperature 0, seed 42 |
| `test_tool_call_arguments_are_parsed` | a tool call becomes a `ToolCall` with a parsed dict |
| `test_bad_tool_json_does_not_crash` | broken JSON → `arguments=None`, raw text kept |
| `test_think_block_is_stripped` | `<think>…</think>` is removed |
| `test_missing_usage_gives_zero_tokens` | no `usage` → 0, no crash |
| `test_connection_error_becomes_friendly_llm_error` | server down → friendly `LLMError` |
| `test_model_not_found_becomes_friendly_llm_error` | 404 → message with `ollama pull <model>` |
| `test_fake_llm_returns_scripted_responses_in_order` | the test double itself works (a broken fake would make other tests lie) |

#### `test_cli.py`: CliRunner and swapping `get_llm`

```python
runner = CliRunner()

def use_fake_llm(monkeypatch, llm) -> None:
    monkeypatch.setattr("ap_agent.cli.get_llm", lambda *args, **kwargs: llm)
```
- `CliRunner().invoke(app, ["hello"])` runs the command **in-process**, as if you typed `ap hello`, and captures `result.output` (what was printed) and `result.exit_code`.
- `monkeypatch.setattr("ap_agent.cli.get_llm", ...)` replaces the name `get_llm` *inside the `cli` module* for this test only. Note it's `ap_agent.cli.get_llm`, not `ap_agent.llm.get_llm`: `cli.py` did `from ap_agent.llm import get_llm`, which copied the name into `cli`'s namespace, and that copy is what `hello()` looks up. **Rule: patch where the name is used, not where it's defined.** Getting this wrong is the most common mocking mistake.
- `lambda *args, **kwargs: llm` is a tiny anonymous function that accepts any arguments and returns our fake.

```python
class BrokenLLM:
    def chat(self, messages, **kwargs):
        raise LLMError("Can't reach the model server at http://x/v1. Is Ollama running?")

def test_hello_server_down_exits_1_with_friendly_message(monkeypatch):
    use_fake_llm(monkeypatch, BrokenLLM())
    result = runner.invoke(app, ["hello"])
    assert result.exit_code == 1
    assert "Is Ollama running?" in result.output
    assert "Traceback" not in result.output
```
- A second, tiny fake that always fails. It tests the CLI's error handling without needing Ollama to actually be off.
- The three asserts pin down the user-facing contract: it fails (exit 1), explains why, and shows no scary traceback.

Notice the **layering**: `test_llm.py` proves "server down → `LLMError`", and `test_cli.py` proves "`LLMError` → friendly exit 1". Together they cover the whole path, and each test file only tests its own layer.

#### What we did NOT test (on purpose)

- The real model's answers. That's not a unit test's job; it's what the bake-off and the evals (milestone 7) are for. Unit tests check *our code*; evals check *the model's behavior*.
- The openai library's internals. We trust well-used libraries and test our use of them.

### 6.10 `scripts/smoke_test.py`: the bake-off (results in the next entry)

**High level:** for each model you name, it runs three checks a few times and prints a Markdown table:
- **chat:** can it follow an exact instruction ("reply with exactly: pong")?
- **tool call:** given a `get_purchase_order` tool and "Look up PO-1001", does it call that tool with `{"po_number": "PO-1001"}`?
- **structured output:** given a JSON schema, does it reply with JSON that matches (vendor contains "Acme", total = 1250.0)?

It also asks Ollama which context length the model was actually loaded with, which checks that your `OLLAMA_CONTEXT_LENGTH` setting worked.

**Low-level highlights:**
- `PO_TOOL` is a **tool definition**: a name, a description, and a **JSON Schema** for the parameters. This is exactly what the model sees; it decides whether to call the tool based on the name and description. (Milestone 3 goes deep on this.)
- `InvoiceSummary(BaseModel)` + `model_json_schema()`: Pydantic generates the JSON Schema from the class. Then `model_validate_json()` checks the reply against the same class, so one definition does both jobs.
- `CHECKS` is a list of tuples `(name, messages, kwargs, check_function)`. Functions are values in Python and can be stored in lists. The loop is generic: adding a check means adding one tuple. This is called **data-driven** design.
- `result.passes[name] += ok` works because `True` counts as 1 and `False` as 0.
- `get_settings().model_copy(update={"llm_model": model})` makes a copy of the settings with only the model changed, without modifying the cached original.
- An `LLMError` is printed and counted as a fail, and the script **keeps going**. A bake-off should report on every model even if one is broken.
- `if __name__ == "__main__": main()`: Python sets `__name__` to `"__main__"` only when a file is run directly. So `main()` runs for `python scripts/smoke_test.py` but not if another file imports it.

### 6.11 Vocabulary

Token, context window, chat roles (system/user/assistant/tool), temperature, seed, entry point, lockfile / reproducible build, dev dependency, linter vs formatter, single source of truth, 12-factor config, fail fast, SecretStr / secure by default, adapter pattern, dataclass, immutable, Protocol / structural typing, keyword-only argument, dependency injection, factory function, exception hierarchy / chaining, graceful degradation, regular expression (non-greedy), list comprehension, stdout vs stderr, exit code, test / test suite, regression, pytest collection, assert rewriting, Arrange-Act-Assert, fixture, monkeypatch, test double (stub, fake, spy, mock), transport, closure, `pytest.raises`, "patch where it's used", unit test vs eval, data-driven design.

### 6.12 Check yourself

1. You set `AP_LLM_MODEL=gpt-oss:20b` in your terminal *and* `AP_LLM_MODEL=qwen3:14b` in `.env`. Which model does `ap hello` use, and why?
2. Why does `LLMResponse` use `frozen=True`? Name one bug it prevents.
3. In `chat()`, what would happen if `except openai.APIError` were moved *above* `except openai.NotFoundError`?
4. `FakeLLM` never says `class FakeLLM(LLMClient)`. Why can it still be used wherever an `LLMClient` is expected?
5. In `test_cli.py`, why do we patch `ap_agent.cli.get_llm` and not `ap_agent.llm.get_llm`? What would happen if we patched the wrong one?
6. `test_llm.py` fakes the *network*, not the `OpenAICompatClient` class. What would we lose if we faked the class instead?
7. Why does `monkeypatch` undo its changes after each test? Describe the bug you'd get if it didn't.
8. A test passes the very first time you run it, before you wrote any code. What should you suspect?
9. What's the difference between a unit test and an eval? Which one would catch "the model started approving duplicate invoices"?

---

## Entry 7 (2026-12-01): Entry 6 again, slower (replaces 6.4 to 6.10)

Entry 6 explained too much at once and used words it hadn't taught yet. **Skip sections 6.4 to 6.10 and read this instead.** (They stay in the file because this document is append-only.)

How this entry works:
- **Part A** teaches the 12 Python ideas our code uses, one at a time, with tiny examples.
- **Part B** walks through our real code using only those ideas.
- **Part C** teaches testing from zero.

How to read it: open a terminal in the project folder, run `uv run python`, and paste the examples in. Change something, guess what will happen, then check. A comment like `# -> 8` shows what that line prints. You don't have to do it all in one sitting. If you already know an idea in Part A, skip it.

---

### Part A: the 12 Python ideas

#### A1. Passing arguments by position or by name

```python
def total(price, quantity=1):
    return price * quantity

print(total(10))                    # -> 10
print(total(10, 3))                 # -> 30
print(total(price=10, quantity=3))  # -> 30
```

- `quantity=1` in the `def` line is a **default**: used when the caller doesn't give one.
- `total(10, 3)` passes by **position**: first value to `price`, second to `quantity`.
- `total(price=10, quantity=3)` passes by **name** (a "keyword argument"). It's longer but you can't mix the two up.

Sometimes we want to *force* the caller to use names. A lone `*` does that: everything after it must be named.

```python
def pay(amount, *, currency):
    return f"{amount} {currency}"

print(pay(50, currency="USD"))  # -> 50 USD
```

`pay(50, "USD")` would be an error. **In our project:** `chat(messages, *, tools=None, ...)`.

#### A2. `**`: packing and unpacking named arguments

`**` in a **call** opens up a dict and passes each entry as a named argument:

```python
def pay(amount, currency):
    return f"{amount} {currency}"

details = {"amount": 50, "currency": "USD"}
print(pay(**details))  # -> 50 USD
```

`pay(**details)` is exactly the same as writing `pay(amount=50, currency="USD")`.

`**` in a **def** does the opposite: it collects any extra named arguments into a dict:

```python
def show(**anything):
    return anything

print(show(a=1, b=2))  # -> {'a': 1, 'b': 2}
```

**In our project:** `create(..., **optional)` adds `tools` only when we have some.

#### A3. Type hints

```python
def total(price: float, quantity: int = 1) -> float:
    return price * quantity

print(total(2.5, 4))  # -> 10.0
```

`price: float` says "this should be a float", and `-> float` says "this returns a float". Python itself **ignores** them when running. They're labels for humans and for your editor, which can warn you about mistakes.

`str | None` means "either a string, or None". `None` is Python's "nothing here".

#### A4. Classes: a blueprint for objects

A **class** bundles data together with the functions that use it.

```python
class Account:
    def __init__(self, owner):
        self.owner = owner
        self.balance = 0

    def deposit(self, amount):
        self.balance = self.balance + amount

a = Account("Asha")
a.deposit(50)
print(a.owner, a.balance)  # -> Asha 50
```

- `Account` is the blueprint. `Account("Asha")` builds one real object from it.
- `__init__` runs automatically when an object is built. It sets up the starting data.
- `self` means "this particular object". `self.balance` is *this* account's balance. You never pass `self` yourself; Python does it.
- A function inside a class is called a **method**.

#### A5. Dataclasses: classes that only hold data

Many classes just store values. `@dataclass` writes `__init__` for you:

```python
from dataclasses import dataclass

@dataclass(frozen=True)
class Payment:
    vendor: str
    amount: float

p = Payment(vendor="Acme", amount=50.0)
print(p.amount)                      # -> 50.0
print(p == Payment("Acme", 50.0))    # -> True
```

- Two payments with the same values count as equal. With a normal class they wouldn't.
- `frozen=True` means it can't be changed afterwards. `p.amount = 99` gives an error. That's good for records of things that already happened.

**In our project:** `LLMResponse` (one reply from the model) and `ToolCall` (one request to use a tool).

#### A6. Inheritance: "is a kind of"

```python
class Animal:
    def breathe(self):
        return "in, out"

class Dog(Animal):
    def speak(self):
        return "woof"

d = Dog()
print(d.speak())    # -> woof
print(d.breathe())  # -> in, out
```

`class Dog(Animal)` means "a Dog is a kind of Animal", so Dog gets everything Animal can do for free. Animal is the **parent** and Dog is the **child**.

**In our project:** `class Settings(BaseSettings)`. `BaseSettings` comes from a library and already knows how to read settings. We only list which settings we have.

#### A7. Errors: raising and catching

When something goes wrong, Python **raises** an exception. If nobody **catches** it, the program stops and prints a long message called a **traceback**.

```python
try:
    number = int("hello")
except ValueError:
    print("that was not a number")  # -> that was not a number
```

Python tries the code under `try`. If a `ValueError` happens, it jumps to `except` instead of crashing.

You can make your own kind of error, and raise it:

```python
class PaymentError(Exception):
    pass

def pay(amount):
    if amount < 0:
        raise PaymentError("amount can't be negative")

try:
    pay(-5)
except PaymentError as e:
    print(e)  # -> amount can't be negative
```

`class PaymentError(Exception)` uses inheritance (A6): "a PaymentError is a kind of Exception". `as e` gives the caught error a name so we can print it.

#### A8. Error families: why the order of `except` matters

Catching a parent also catches its children. Python checks from top to bottom and uses the **first** one that fits.

```python
class ServerError(Exception):
    pass

class NotFound(ServerError):
    pass

try:
    raise NotFound()
except ServerError:
    print("some server problem")  # -> some server problem
except NotFound:
    print("not found")
```

We raised `NotFound`, but the first `except` caught it, because NotFound *is a kind of* ServerError. The specific message never ran. **So the most specific error goes first.**

#### A9. Functions are values

A function can be stored in a variable, put in a list, or passed to another function, like a number can. Without the `()` you have the function itself; with `()` you run it.

```python
def shout(text):
    return text.upper()

f = shout
print(f("hi"))  # -> HI
```

`lambda` makes a tiny function with no name. These two are the same:

```python
def double(x):
    return x * 2

double_too = lambda x: x * 2
print(double(4), double_too(4))  # -> 8 8
```

A function can also build and return another function. The inner one remembers the values from when it was built:

```python
def make_greeter(greeting):
    def greet(name):
        return f"{greeting}, {name}"
    return greet

hello = make_greeter("Hello")
namaste = make_greeter("Namaste")
print(hello("Asha"))    # -> Hello, Asha
print(namaste("Asha"))  # -> Namaste, Asha
```

A function that remembers like this is called a **closure**. Our tests use one.

#### A10. Decorators: the `@` line above a function

A decorator takes the function below it and adds something to it. You rarely need to write one; you need to know what the ones you use do.

```python
from functools import lru_cache

@lru_cache
def load():
    print("loading...")
    return 42

print(load())
print(load())
# -> loading...
# -> 42
# -> 42
```

`load()` was called twice but "loading..." printed once. `@lru_cache` remembers the first answer and hands it back next time.

| Decorator in our code | What it adds |
|---|---|
| `@dataclass` | writes `__init__` and `==` for you (A5) |
| `@lru_cache` | remembers the answer |
| `@app.command()` | turns the function into a terminal command |
| `@pytest.mark.parametrize` | runs one test many times with different inputs |

#### A11. JSON: data as text

Programs send each other **text**. JSON is a standard way to write lists and dicts as text. `json.loads` turns JSON text into Python data, and `json.dumps` does the reverse.

```python
import json

data = json.loads('{"po_number": "PO-1001"}')
print(data["po_number"])  # -> PO-1001

try:
    json.loads('{"po_number": PO-1001')
except json.JSONDecodeError:
    print("broken JSON")  # -> broken JSON
```

Models write JSON one piece at a time, so they sometimes get it wrong. We must always be ready for that second case.

#### A12. Three shortcuts you'll see a lot

**`x or y`** gives `y` when `x` is empty or None:

```python
print(None or [])     # -> []
print([1, 2] or [])   # -> [1, 2]
```

**One-line if:** `A if condition else B`:

```python
usage = None
print("has usage" if usage else "no usage")  # -> no usage
```

**List comprehension:** build a list in one line. These two do the same thing:

```python
names = ["acme", "bolt"]

result = []
for n in names:
    result.append(n.upper())
print(result)  # -> ['ACME', 'BOLT']

print([n.upper() for n in names])  # -> ['ACME', 'BOLT']
```

---

### Part B: our code, using only those ideas

The code changed a little since Entry 6 (Entry 8 explains why). What you read here matches the files as they are now. Open each file beside this text. Numbers like (A5) point back to the idea in Part A.

#### B0. The story in one picture

Think of a restaurant where the kitchen speaks another language.

| File | Role | Job |
|---|---|---|
| `cli.py` | the **customer** | asks for something, shows what came back |
| `llm.py` | the **waiter** | the only one who speaks to the kitchen; translates both ways |
| Ollama | the **kitchen** | runs the model and produces an answer |
| `config.py` | the **waiter's notebook** | which kitchen, which dish, how long to wait |

If the restaurant switches kitchens, only the notebook changes. The customer never notices. That's the whole reason for this structure: at the hackathon, switching from Ollama to their provider should mean editing `.env`, not rewriting code.

#### B1. `config.py`: the notebook

**The problem it solves.** The model's address, its name and the secret key differ between your laptop and the hackathon. If they were typed inside the code, you'd have to edit the code each time, and your secret key could end up on GitHub.

**The solution: environment variables.** These are named values that live *outside* your program, in your terminal or operating system. You already used one: `OLLAMA_CONTEXT_LENGTH`. A `.env` file is just a text file with lines like `AP_LLM_MODEL=gpt-oss:20b`, for convenience.

**The code:**

```python
class Settings(BaseSettings):
```

Our class is a kind of `BaseSettings` (A6). That parent class, from a library called Pydantic, does the work: it reads the environment variables and checks them. We only describe which settings exist.

```python
        env_prefix="AP_",
        env_file=".env",
```

- Every variable name starts with `AP_`, so ours can't clash with another program's.
- Also look in a file called `.env`.

```python
    llm_seed: int = Field(default=42, description="Fixed seed for repeatable outputs.")
```

One line per setting. Read it as: "a setting called `llm_seed`; it must be a whole number (`int`); if nobody sets it, use 42." Pydantic takes the name, makes it upper case, adds the prefix, and looks for `AP_LLM_SEED`.

Some lines have extra rules. `gt=0` means **g**reater **t**han 0. `ge=0` means **g**reater than or **e**qual to 0. `min_length=1` means not empty. A wrong value is reported right at the start, instead of causing a strange failure later.

Which value wins if it's set in several places? The first one found in this order:
1. a value given directly in code (our tests do this)
2. an environment variable
3. the `.env` file
4. the default

```python
    llm_api_key: SecretStr = Field(
```

`SecretStr` is a string wearing a mask. If you print it you get `**********`. You must deliberately ask for the real value with `.get_secret_value()`. So a key can't slip into a log by accident.

```python
    @field_validator("llm_base_url")
    @classmethod
    def check_url(cls, value: str) -> str:
        parts = urlsplit(value)  # splits a URL into its pieces: scheme, hostname, port, ...
        if parts.scheme not in ("http", "https") or not parts.hostname:
            raise ValueError("must look like http://host/v1 or https://host/v1")
```

A **validator** is our own extra rule. `@field_validator("llm_base_url")` is a decorator (A10) that tells Pydantic "run this function on that setting". It either returns the value (fine) or raises an error (not fine). Don't worry about `@classmethod` and `cls`; Pydantic requires them, and that's all you need to know for now.

```python
@lru_cache
def get_settings() -> Settings:
    """Load settings once and reuse them (reading .env on every call would be wasteful)."""
    return Settings()
```

The first call reads the settings. Later calls get the same answer from memory (A10).

#### B2. `llm.py`: the waiter

Read this file from top to bottom in five pieces.

**Piece 1: our own types.** Two dataclasses (A5).

```python
@dataclass(frozen=True)
class ToolCall:
    """The model asking us to run one of our tools."""
```

`LLMResponse` is "one reply from the model": the text, any tool requests, how many tokens, how long it took. `ToolCall` is "the model asking us to run something". A model can't run anything itself. It can only *ask*, in writing. Our code decides whether to do it.

**Piece 2: our own error.**

```python
class LLMError(Exception):
    """Something went wrong talking to the model. The message is safe to show a user."""
```

As in A7. The openai library has about ten kinds of errors. The waiter translates all of them into this **one**, so the customer (`cli.py`) only has to know about one.

**Piece 3: the job description.**

```python
class LLMClient(Protocol):
    """Anything with this chat() method can be used as the app's LLM (a real one or a fake)."""
```

A `Protocol` is a job description: "to work here as an LLM, you must have a `chat` method that takes these things and returns an `LLMResponse`." The real client fits it. So does `FakeLLM` in our tests. Neither has to be related to the other; they just both fit the description. The `...` at the end of it means "no code here, this is only a description".

**Piece 4: the shape of a proper reply.** A server can send us *anything*: an error page, half a message, nonsense. So before using a reply we check it, with Pydantic again:

```python
class _Reply(BaseModel):
    choices: list[_Choice] = Field(min_length=1)
    model: str | None = None
    usage: _Usage | None = None
```

Read it as: "a proper reply has a list of choices with at least one in it. It may have a model name and it may have token counts." `_Choice`, `_Message` and the others describe the parts inside it. The `_` at the start of a name is a habit meaning "only used inside this file".

**Piece 5: the client itself.** The method `chat` is short, because it hands the work to two helpers:

```python
        start = time.perf_counter()
        raw_reply = self._send(messages, tools, response_format)
        latency_ms = (time.perf_counter() - start) * 1000
        return self._to_response(raw_reply, latency_ms)
```

1. Look at the stopwatch.
2. `_send`: send the request and get the raw reply back.
3. Look at the stopwatch again. The difference is in seconds; times 1000 gives milliseconds.
4. `_to_response`: check the reply and convert it to our own type.

**Inside `_send`:**

```python
        optional = {}  # only send these when given: some servers reject "tools": null
        if tools is not None:
            optional["tools"] = tools
```

Start with an empty dict, and add `tools` only if we have some. Later, `**optional` opens it up into named arguments (A2).

```python
            reply = self._client.chat.completions.with_raw_response.create(
                model=model,
                messages=messages,
                temperature=0,  # always pick the most likely next token
                seed=self._settings.llm_seed,
                **optional,
            )
```

This one call sends the request over the network and waits. That long dotted name is just how the openai library is organized, like folders inside folders.

```python
        except openai.APITimeoutError as e:
            seconds = self._settings.llm_timeout_s
            raise LLMError(f"The model server didn't answer within {seconds:g} seconds.") from e
        except openai.APIConnectionError as e:
            raise LLMError(f"Can't reach the model server at {url}. Is Ollama running?") from e
```

Catch the library's error, and raise ours with a message a human can act on (A7). The order matters (A8): a timeout *is a kind of* connection error. If the second one came first, it would catch timeouts too and say "Is Ollama running?" when the real problem was slowness.

`from e` means "and remember the original error", which helps when debugging.

**Inside `_to_response`:**

```python
            reply = _Reply.model_validate_json(raw_reply)
        except ValidationError as e:
```

Compare the raw reply with the shape from Piece 4. If it doesn't fit, whatever the reason, it becomes one clear `LLMError`. After this line we know the reply is well-formed, so the rest of the function can be simple.

```python
            tool_calls=[_to_tool_call(tc) for tc in choice.message.tool_calls or []],
```

Two shortcuts from A12 together: "take the list of tool calls (or an empty list if there are none), and convert each one."

**The helpers.** Some models write their private reasoning before the answer, like `<think>hmm...</think>Hello`. We keep only the answer:

```python
    if "</think>" in content:
        answer = content.split("</think>")[-1]  # the part after the last closing tag
        return answer.lstrip()
```

`split` cuts the text into a list at each `</think>`. `[-1]` is the last piece. `lstrip()` removes blank space from the start. Try it:

```python
pieces = "<think>hmm</think>\n\nHello".split("</think>")
print(pieces)               # -> ['<think>hmm', '\n\nHello']
print(pieces[-1].lstrip())  # -> Hello
```

(Entry 6 used a "regular expression" here. This does the job better and is easier to read.)

```python
    try:
        parsed = json.loads(raw, parse_constant=_reject_constant)
    except (ValueError, RecursionError):  # broken JSON, a silly number, or endless nesting
        return None
    if isinstance(parsed, dict):
        return parsed
    return None  # valid JSON such as [1, 2], but not named arguments
```

The model's arguments arrive as JSON text (A11), and it may be broken. If it is, we return `None` rather than crash. `isinstance(parsed, dict)` asks "is this a dict?". `parse_constant` names a function to call if the JSON contains `NaN` ("not a number"), and ours refuses it.

**Finally, `get_llm()`** is the front door. It loads the settings and builds the client. Everyone who needs a model asks here, which gives tests one single place to swap in a fake.

#### B3. `cli.py`: the customer

CLI means **command-line interface**: a program you use by typing commands. The library **Typer** turns a normal function into a command:

```python
@app.command()
def hello(
    prompt: str = typer.Option("Say hello in one short sentence.", help="What to ask the model."),
) -> None:
```

- `@app.command()` (A10) makes `hello` available as `ap hello`.
- The parameter `prompt` automatically becomes the option `--prompt`, with that default.

```python
    try:
        llm = get_llm()
        resp = llm.chat([{"role": "user", "content": prompt}])
    except LLMError as e:
        typer.echo(f"Error: {e}", err=True)  # err=True prints to stderr, the channel for errors
        raise typer.Exit(code=1) from None  # exit code 1 means "failed"
```

Ask for a model, then send it one message. If anything goes wrong, print one friendly line and stop. Two terms:

- **stdout and stderr:** a program has two output channels, one for results (stdout) and one for problems (stderr). Both normally appear in your terminal, but they can be separated, so someone saving your results to a file doesn't get error messages mixed in.
- **exit code:** a number every program leaves behind when it ends. 0 means success, anything else means failure. Other programs check it. In PowerShell, type `$LASTEXITCODE` to see the last one.

`from None` means "don't show the original error", the opposite of `from e`. Here a user is reading, not a developer.

```python
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
```

**Encoding** is the rule for turning letters into bytes. Windows sometimes uses an old one that has no emoji, so printing 😀 would crash. UTF-8 has every character.

---

### Part C: testing, from zero

#### C1. You already test; this just automates it

Say you write this:

```python
def add_tax(price):
    return price * 1.10

print(add_tax(100))  # -> 110.00000000000001
```

You run it, look at the number, and think "yes, about 110, fine". That *is* a test. The problem is that **you** have to look, every time, after every change, for every function. A test is a small program that does the looking for you.

(That odd `...01` is normal. Computers store decimals imprecisely, which is why serious money code uses exact decimals. We'll do that in milestone 2.)

#### C2. `assert`: "this must be true"

```python
assert 2 + 2 == 4
print("still running")  # -> still running
```

If the statement after `assert` is true, nothing happens. If it's false, Python raises an error. **That's the whole mechanism of testing:** no error means pass, and an error means fail.

#### C3. Your first test file (do this one by hand)

Make a file `tests/test_practice.py`:

```python
def add_tax(price):
    return price * 1.10

def test_tax_is_added():
    assert round(add_tax(100), 2) == 110.00
```

Run it:

```powershell
uv run pytest tests/test_practice.py
```

You'll see `1 passed`. **pytest** is the tool that runs tests. It found yours because of two naming rules:
- the file name starts with `test_`
- the function name starts with `test_`

You never call `test_tax_is_added()` yourself. pytest does.

Now **break it on purpose**: change `1.10` to `1.20` and run it again. Part of what you'll see:

```
>       assert round(add_tax(100), 2) == 110.00
E       assert 120.0 == 110.0
1 failed
```

- The `>` line is the line that failed.
- The `E` line shows the real values: we got 120.0 and wanted 110.0.

Change it back, see it pass, and delete the file. You've now done the full cycle: pass, fail, read the failure, fix.

#### C4. The three-part shape of a test

Nearly every test has the same shape. Here it is for our real code:

```python
def test_tool_call_arguments_are_parsed():
    raw = '{"po_number": "PO-1001"}'

    resp = make_client(reply_with(tool_body(raw))).chat(USER_HI)

    expected = ToolCall(
        id="call_1",
        name="get_purchase_order",
        arguments={"po_number": "PO-1001"},
        raw_arguments=raw,
    )
    assert resp.content is None
    assert resp.tool_calls == [expected]
```

1. **Set up:** prepare what the fake server will reply.
2. **Do:** call the one thing you're testing.
3. **Check:** assert the result.

People call this **Arrange, Act, Assert**. The test's name is a sentence saying what should be true, so if it fails, its name tells you what broke. (`make_client` and `reply_with` are explained in C7.)

#### C5. The problem: our code needs a model

To test `ap hello` the obvious way, you'd need Ollama running and a 13 GB model loaded. You'd wait seconds per test, and the wording of the answer could differ between models. Tests like that are so annoying that people stop running them.

**The idea: use a stand-in**, like a crash-test dummy. Car makers don't need a real driver to test a seat belt. They need something driver-shaped. We need something **model-shaped**.

#### C6. `FakeLLM`: a stand-in model

The rest of our code only ever does one thing with a model: it calls `.chat(...)` and gets back an `LLMResponse`. So anything with a `chat` method can stand in. Here's the idea in miniature:

```python
class FakeModel:
    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = []

    def chat(self, message):
        self.calls.append(message)
        return self.replies.pop(0)

fake = FakeModel(["Hello!", "Bye!"])
print(fake.chat("hi"))     # -> Hello!
print(fake.chat("leave"))  # -> Bye!
print(fake.calls)          # -> ['hi', 'leave']
```

- You give it a **script** of replies. `pop(0)` removes the first one from the list and returns it, so each call gets the next reply.
- It **remembers what it was asked** in `calls`, so a test can check what our code sent.

Our real `FakeLLM` in `tests/fakes.py` is this with more arguments, plus an error if the script runs out.

#### C7. Faking the server instead of the model

`FakeLLM` is perfect for testing code that *uses* `llm.py`. But how do we test `llm.py` **itself**? If we replaced it with a fake, we'd be testing the fake!

So we keep all of `llm.py` real and fake only the thing it talks to: the server.

```
Normal:   our llm.py -> openai library -> network -> Ollama
In tests: our llm.py -> openai library -> a Python function we wrote
```

```python
def make_client(handler, **overrides) -> OpenAICompatClient:
    """A real OpenAICompatClient whose HTTP requests are answered by `handler`."""
    http_client = httpx2.Client(transport=httpx2.MockTransport(handler))
    return OpenAICompatClient(make_settings(**overrides), http_client=http_client)
```

- `httpx2` is the library that sends web requests.
- `MockTransport(handler)` tells it: "don't use the network. Give each request to the function `handler`, and treat whatever it returns as the server's reply."

```python
def reply_with(body: dict, status: int = 200):
    """Make a handler that always replies with `body`."""

    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(status, json=body)

    return handler
```

This is the closure from A9, like `make_greeter`: it builds a `handler` that remembers which reply to give. `200` is the web's code for "OK". You probably know `404`, "not found", which one test uses to pretend the model isn't installed.

#### C8. Checking that an error happens

Sometimes the *right* behavior is an error. `pytest.raises` means "the code inside this block must raise this error, or the test fails". We use it so often that it has its own helper:

```python
def error_from(handler, **overrides) -> str:
    """Call chat(), require an LLMError, and return its message."""
    with pytest.raises(LLMError) as excinfo:
        make_client(handler, **overrides).chat(USER_HI)
    return str(excinfo.value)
```

`excinfo.value` is the error that was caught, and `str(...)` gets its message. Here it is in use:

```python
def test_connection_error_becomes_friendly_llm_error():
    def handler(request):
        raise httpx2.ConnectError("connection refused", request=request)

    message = error_from(handler)

    assert BASE_URL in message
    assert "Is Ollama running?" in message
```

Read it as: "if the connection fails, we must get an `LLMError`, and its message must say where we tried to connect and what to check." The fake server doesn't reply at all; it *raises* the error you get when Ollama is off.

#### C9. `monkeypatch`: temporarily changing something

`ap hello` gets its model by calling `get_llm()`. For a test we want `get_llm()` to return our fake, **but only during that test**. pytest has a helper for this, called `monkeypatch`:

```python
def use_fake_llm(monkeypatch, llm) -> None:
    """Make the CLI use `llm` instead of creating a real client."""
    monkeypatch.setattr("ap_agent.cli.get_llm", lambda *args, **kwargs: llm)
```

- It means: "inside `ap_agent.cli`, replace `get_llm` with this tiny function that returns our fake."
- `*args, **kwargs` means "accept any arguments at all and ignore them".
- **After the test, pytest puts the original back automatically.** Otherwise one test's change would leak into the next.

**Where does `monkeypatch` come from?** A test asks for it by having a parameter with that exact name. pytest sees the name and passes the helper in. A thing pytest hands you this way is called a **fixture**. `tmp_path` is another: it gives the test an empty folder of its own.

You can write your own fixtures. Ours is in `tests/conftest.py`, a file pytest always loads first. It hides your computer's own `AP_...` variables before every test, so the tests give the same result on any machine.

**Why `ap_agent.cli.get_llm` and not `ap_agent.llm.get_llm`?** `cli.py` says `from ap_agent.llm import get_llm`, which gives `cli.py` its **own** label for that function. Imagine a phone number copied into your address book: changing the original listing doesn't change your copy. `hello()` looks in its own book, so that's the copy to change.

#### C10. Testing a terminal command

```python
def test_hello_prints_reply_and_stats(monkeypatch):
    fake = FakeLLM(
        [make_response("Hi there!", model="m", input_tokens=10, output_tokens=4, latency_ms=50.0)]
    )
    use_fake_llm(monkeypatch, fake)

    result = runner.invoke(app, ["hello"])

    assert result.exit_code == 0
    assert "Hi there!" in result.output
```

1. **Set up:** a fake model that will say "Hi there!", swapped in with `use_fake_llm`.
2. **Do:** `runner.invoke(app, ["hello"])` acts as if you typed `ap hello`, and captures what would have been printed.
3. **Check:** it succeeded (exit code 0) and the reply was printed.

#### C11. One test, many inputs

`@pytest.mark.parametrize` runs the same test once for each item in a list:

```python
@pytest.mark.parametrize(("check", "reply"), WRONG_ANSWERS)
def test_grader_rejects_wrong_answer(check, reply):
    assert check(reply) is False
```

The first argument names the test's parameters; the second is the list of values. `WRONG_ANSWERS` is a list of `(check, reply)` pairs, and each one becomes its own test. Adding a case means adding one line to the list.

**Why test the graders?** The bake-off gave all three models a perfect score. That could mean the models are good, or that our grader says "pass" to anything. So we fed it wrong answers on purpose and made sure it rejects every one. **When a result looks perfect, test the thing that measured it.**

#### C12. Commands to remember

| Command | What it does |
|---|---|
| `uv run pytest` | run every test |
| `uv run pytest -v` | list each test by name |
| `uv run pytest tests/test_llm.py` | run one file |
| `uv run pytest -k think` | run only tests with "think" in the name |
| `uv run pytest -x` | stop at the first failure |

#### C13. What each test file proves

| File | Tests | What it proves |
|---|---|---|
| `test_package.py` | the version | the project is installed properly |
| `test_config.py` | settings | defaults, which source wins, bad values rejected, secrets never shown |
| `test_llm.py` | the waiter | what we send, what we understand, and that every failure becomes one clear `LLMError` |
| `test_cli.py` | the customer | what gets printed, and friendly errors with exit code 1 |
| `test_smoke_checks.py` | the graders | right answers pass, and wrong answers fail |

### Check yourself (Parts A to C)

Try each one before opening the answer.

1. What does `print((None or "a") + ("b" or "c"))` print?
2. Why does `except openai.APITimeoutError` come before `except openai.APIConnectionError`?
3. Why do tests use `FakeLLM` instead of the real model?
4. A test called `check_it()` never runs. Why?
5. In your own words, what is `llm.py`'s job?

<details><summary>Answers</summary>

1. `ab`. `None or "a"` gives `"a"`, because None counts as empty. `"b" or "c"` gives `"b"`, because it isn't empty.
2. A timeout is a kind of connection error, and Python uses the first `except` that fits. The other way round, the timeout message would never be used.
3. The real one is slow and needs a GPU, and its wording can differ. Tests must be quick and give the same result every time.
4. pytest only runs functions whose names start with `test_`.
5. Something like: it's the only part that talks to the model. It sends our request, checks the reply, and turns replies and errors into our own simple types, so the rest of the app doesn't care which model or provider is behind it.

</details>

**If something is still unclear, tell me its number (like "A9" or "B2 piece 4") and I'll explain just that part a different way.**

---

## Entry 8 (2026-12-01): Choosing a model, and what a code review taught us

### 8.1 The bake-off

A **bake-off** runs several candidates through the same tasks and compares them. Ours has seven small tasks, each run three times per model:

| Task | What it checks | Why our agent needs it |
|---|---|---|
| chat | follows an exact instruction | basics |
| tool | calls the one available tool correctly | it must look things up |
| pick tool | chooses the right tool out of four, copies IDs exactly | it will have about 8 tools |
| next step | after one tool's result, calls the right next one | **this is what an agent does** |
| no tool | answers directly when no tool is needed | it shouldn't call tools for no reason |
| json | returns JSON in a required shape | extraction |
| messy json | reads an untidy invoice, and doesn't invent a missing PO number | real invoices are untidy |

Results on your RTX 5070 Ti:

| Model | All 7 tasks | Typical time per reply | Typical tokens written |
|---|---|---|---|
| qwen3:14b | 21 of 21 | 3.6 s | 246 |
| qwen3.5:9b | 21 of 21 | 1.4 s | 138 |
| **gpt-oss:20b** | 21 of 21 | **0.5 s** | 69 |

**We chose `gpt-oss:20b`**: equally correct, and the fastest.

Why is the biggest model the fastest? Partly because it wrote the fewest tokens (the Qwen models "think out loud" more), and a reply takes about as long as it is long. It's also a **mixture-of-experts** model: it has many parts, and only a few work on each token.

### 8.2 How much should you believe that table?

Less than it looks. Knowing the limits of a measurement is a real skill:

- **21 of 21 isn't 21 pieces of evidence.** With temperature 0 and a fixed seed, the three runs are nearly the same run repeated. It's closer to 7.
- **Everyone got full marks, so it can't rank their accuracy.** An exam where everyone scores 100% doesn't tell you who's best. It only ruled out "can't do this at all".
- So this choice is **provisional**. Milestone 7 compares the models on realistic invoices.

The first version of the bake-off had a mistake too. The first call to a model also loads it into the GPU, which takes seconds, and that was being counted as the model's speed. The fix was a **warm-up call** that isn't timed. *When you measure something, ask what else is included in the number.* We also report the **median** (the middle value when sorted) instead of the average, because one slow reply can drag an average a long way.

### 8.3 A schema guarantees the shape, not the truth

We needed to know whether Ollama really *enforces* a required JSON shape, or whether the models were just being cooperative. So we asked each model for a poem about the sea, said "do not output JSON", **and** required the vendor/total shape. All three still returned valid JSON, so it's enforced. But look at what they filled in:

```
qwen3:14b     {"vendor": "", "total": 0}
qwen3.5:9b    {"vendor": "poem", "total": 1}
gpt-oss:20b   {"vendor": "ChatGPT", "total": 1}
```

Perfectly valid, and complete nonsense. **This is one of the most important lessons about LLMs:** forcing the format does not make the content true. If a field is missing from an invoice and the shape *requires* it, the model will invent something. Two defenses we'll use:
1. Let fields be `null` when they may be missing (that's why "messy json" passes: `po_number` was allowed to be null).
2. Check the values with ordinary code, and never trust them just because they parsed.

### 8.4 The code review

A **code review** is when someone who didn't write the code looks for problems before it's accepted. It works because the author knows what the code is *supposed* to do, and tends to see that instead of what it does. Our reviewer was a separate AI agent that hadn't seen our conversation. It found ten important problems, even though all the tests passed at the time. The main ones:

| Problem | Why it matters | Fix |
|---|---|---|
| An odd reply from the server (an HTML page, an empty list) crashed the app | Servers do this, especially at hackathons | check every reply's shape, and turn failures into `LLMError` |
| A reply cut off halfway looked like a complete one | half an invoice could be taken as the whole | record `finish_reason` (`"length"` means cut off) |
| `{"amount": NaN}` was accepted | NaN breaks comparisons: `NaN > 10000` is False, so a limit check would let it through | reject NaN |
| A password inside the URL was printed in the error message | leaks a secret | refuse such URLs, and never show bad values |
| A bad setting gave a wall of traceback | the user can't act on it | one friendly line naming the setting |
| Printing an emoji could crash on Windows | models love emoji | use UTF-8 |
| Tests failed if your computer had certain variables set | tests must not depend on the machine | a fixture that hides them |
| One test passed even with the file it tests deleted | **it was testing nothing** | compare against real contents |
| `FakeLLM` remembered a *reference* to the messages, not a copy | it would show messages added later | take a snapshot |

That NaN one is worth trying yourself:

```python
amount = float("nan")
print(amount > 10000)   # -> False
print(amount <= 10000)  # -> False
```

It's neither above nor below the limit! Any rule like "over $10,000 needs a human" would miss it.

And the reference problem, which surprises everyone once:

```python
a = [1, 2]
b = a           # NOT a copy: b is another name for the same list
c = list(a)     # a real copy
a.append(3)
print(b)  # -> [1, 2, 3]
print(c)  # -> [1, 2]
```

### 8.5 Do your tests actually work? Mutation testing

The reviewer did something clever: it **broke the code on purpose**, one line at a time, and ran the tests after each break. If the tests still passed, nobody was guarding that line. This is called **mutation testing**.

- Before: 17 of 49 breakages were noticed. We had 39 passing tests and they were guarding about a third of what mattered.
- After the fixes: 59 of 59, using our own list of breakages. We have 95 tests now. (The lists aren't identical, so don't compare the two percentages too finely. And 59 of 59 doesn't mean "no bugs". It means no *known kind* of breakage slips by.)

The lesson: **"all tests pass" tells you nothing until you know the tests can fail.** That's the same reason we watch a new test fail before writing the code.

### 8.6 Validate at the boundary

The biggest fix follows one principle: **check data at the moment it enters your program, then trust it.** Data enters from users, files, networks and models. `_Reply.model_validate_json(...)` is our gate. Everything after it can be simple, because anything malformed was already stopped. The alternative, checking for problems everywhere, is how code gets messy and still misses cases. We'll use the same idea for invoices, tool arguments and decisions.

### 8.7 Known limits (written down on purpose)

Professionals list what they chose *not* to fix:
- The openai library also reads some `OPENAI_...` variables (like `OPENAI_ORG_ID`) and sends them to whichever server we use. Harmless with local Ollama. Check this before using a hosted provider.
- With a 120-second timeout and 2 retries, a dead-slow server could keep you waiting about 6 minutes.
- A misspelled setting (`AP_LLM_MODLE`) is silently ignored.

### 8.8 Correction to Entry 6

- Use Entry 7 in place of sections 6.4 to 6.10.
- 6.1 and 6.9 mention 18 tests. There are now 95, some of the tests named there were renamed, and `qwen3:14b` is no longer the default.
- 6.9 said a test that fails with `ERROR during collection` counts as seeing red. That's weak evidence. It only proves the file can't be imported, not that each test can fail. Better: add just enough for the file to load, then watch each test fail by itself.

### 8.9 Words to know

Bake-off, warm-up, median, mixture of experts, provisional, code review, NaN, reference vs copy, mutation testing, boundary validation, truncated reply, `finish_reason`.

### 8.10 Check yourself

1. All three models scored 21 of 21. Give two reasons not to conclude they're equally good.
2. An invoice has no PO number, and your schema says `po_number` is a required string. What will the model probably do? What should the schema say?
3. Your test suite is green. How would you find out whether the tests are any good?
4. Why is it dangerous to let NaN into a check like `if amount > 10000: needs_human()`?

<details><summary>Answers</summary>

1. With temperature 0 and a fixed seed the three runs are nearly identical, so it's about 7 pieces of evidence. And a test that everyone passes can't separate them.
2. Invent one, because the schema forces it to write something. The schema should allow null: `str | None`.
3. Break the code on purpose and see whether a test fails. If not, nothing is guarding that line.
4. `NaN > 10000` is False, so the human check is skipped.

</details>

## Entry 9 (2026-12-02): Milestone 2, the data: invoices, a pretend ERP, and 32 test cases

Milestone 1 taught the program to talk to a model. Milestone 2 gives it something to talk *about*. The agent doesn't exist yet. First we build the world it will work in, and the exam it will sit.

How this entry works (the same as Entry 7):
- **Part A** teaches the new Python ideas, one at a time, with tiny examples.
- **Part B** teaches databases from zero.
- **Part C** walks through our real code using only those ideas.
- **Part D** covers the testing ideas, and what the code review found.

As before, run `uv run python` in the project folder and paste the examples in. A comment like `# -> 8` shows what that line prints. Code blocks that start with `# from <file>` are copied from our real code; open that file beside this text.

---

### 9.0 The big picture

Imagine you've hired a new accounts payable clerk. Before you let them pay real bills, you would:
1. give them the **filing cabinet**: who our vendors are, what we ordered, what arrived, what we already paid;
2. teach them what an **invoice** looks like;
3. set them an **exam**: a pile of invoices where you already know the right answer for each one.

Milestone 2 builds exactly those three things, for an AI clerk.

| What we built | The clerk version | Files |
|---|---|---|
| Domain models | "this is what an invoice, a vendor, a PO look like" | `src/ap_agent/domain.py` |
| A mock ERP | the filing cabinet | `src/ap_agent/erp/db.py`, `seed.py` |
| 32 scenarios | the exam, with the answer key | `data/scenarios/*.json`, `scripts/build_scenarios.py` |
| Invoice PDFs | the exam papers, as the clerk would receive them | `scripts/generate_invoices.py` |

Quick reminder of the words from Entry 2:
- A **purchase order (PO)** is what we agreed to buy and at what price.
- A **goods receipt** records what actually arrived at the warehouse.
- An **invoice** is the vendor's bill.
- The **ERP** ("enterprise resource planning") is the company's main database that holds all of this.
- **Three-way match** means checking that the invoice agrees with the PO and the goods receipt before paying.

Why build the exam *before* the agent? Because otherwise you can't tell whether a change to the agent made it better or worse. You'd just be guessing. (Entry 4.6 called this an **eval**.)

---

### Part A: new Python ideas

#### 9.1 `Decimal`: exact money

You saw this in Entry 7 (C1):

```python
print(0.1 + 0.2)  # -> 0.30000000000000004
```

A `float` (a normal Python decimal number) is stored in binary, and most decimal fractions like 0.1 can't be written exactly in binary. It's the same reason 1/3 can't be written exactly in decimal: 0.3333... goes on forever. Tiny errors like that are fine for physics but not for money. An auditor won't accept "about $0.30".

`Decimal` stores numbers the way you write them on paper:

```python
from decimal import Decimal

print(Decimal("0.1") + Decimal("0.2"))  # -> 0.3
print(Decimal("0.1") + Decimal("0.2") == Decimal("0.3"))  # -> True
```

**Always build a Decimal from text** (`Decimal("0.1")`), never from a float. A float is already wrong before Decimal sees it, and Decimal faithfully keeps the wrongness:

```python
from decimal import Decimal

print(Decimal(0.1))  # -> 0.1000000000000000055511151231257827021181583404541015625
```

**Rounding to cents** is called `quantize`. You give it an example of the precision you want:

```python
from decimal import ROUND_HALF_UP, Decimal

CENT = Decimal("0.01")
print(Decimal("2.665").quantize(CENT))  # -> 2.66
print(Decimal("2.665").quantize(CENT, rounding=ROUND_HALF_UP))  # -> 2.67
```

Surprised by 2.66? By default Decimal uses "banker's rounding": an exact half goes to the nearest *even* digit (6 is even, 7 isn't). Invoices round halves *up*, so our scenario builder says `ROUND_HALF_UP`.

**Same number, different text.** This one matters later:

```python
from decimal import Decimal

a = Decimal("541.2")
b = Decimal("541.20")
print(a == b)  # -> True
print(str(a), str(b))  # -> 541.2 541.20
print(Decimal("5.412E+2"))  # -> 541.2
print(Decimal("-0.00"))  # -> -0.00
print(Decimal("-0.00") + 0)  # -> 0.00
```

As numbers they're equal. As text they're different. And yes, Decimal has a "negative zero". Adding 0 turns it into a plain zero. Keep that in mind for 9.13.

#### 9.2 Dates

```python
from datetime import date, timedelta

d = date(2026, 11, 30)
print(d.isoformat())  # -> 2026-11-30
print(d + timedelta(days=3))  # -> 2026-12-03
print((date(2026, 12, 3) - d).days)  # -> 3
```

- `date(year, month, day)` is a calendar day.
- `timedelta` is a length of time. Adding one to a date moves the date, and it knows how many days each month has.
- Subtracting two dates gives a timedelta; `.days` is the number of days in it.

An earlier version of our builder moved a date by changing its day number directly. That works until you cross the end of a month:

```python
from datetime import date

d = date(2026, 11, 30)
try:
    d.replace(day=d.day + 3)
except ValueError as e:
    print("error:", e)  # -> error: day is out of range for month
```

The reviewer spotted this (it didn't happen to break yet, because all our dates were early in November). We now use `timedelta`.

**ISO format** (`2026-11-30`, year first) has a nice property: sorting the *text* gives the same order as sorting the dates. That's why the database stores dates that way.

```python
print(sorted(["2026-11-05", "2026-10-31", "2026-11-12"]))  # -> ['2026-10-31', '2026-11-05', '2026-11-12']
```

#### 9.3 Enums: a fixed list of allowed values

An invoice ends up APPROVED, FLAGGED, or NEEDS_REVIEW. Nothing else. If we used plain strings, a typo like `"APROVED"` would silently be a fourth outcome. An **enum** (short for "enumeration") is a type with a fixed set of values:

```python
from enum import StrEnum


class Color(StrEnum):
    RED = "RED"
    GREEN = "GREEN"


print(Color.RED == "RED")  # -> True
print(Color("GREEN") is Color.GREEN)  # -> True
print([c.value for c in Color])  # -> ['RED', 'GREEN']
try:
    Color("BLUE")
except ValueError:
    print("BLUE is not a Color")  # -> BLUE is not a Color
```

- `class Color(StrEnum)` makes a new enum. Each line inside is one allowed value.
- **`StrEnum`** members are also real strings. So `Color.RED == "RED"` is True, and they print and save to JSON as plain text.
- `Color("GREEN")` looks a value up from its text, and rejects anything not on the list.
- You can loop over an enum to get every member. Our tests use that to check that every reason code has an outcome.

Writing `Color.REDD` in code is an error the moment that line runs, and your editor underlines it even sooner. That's the point: typos get caught.

#### 9.4 Tuples, and why "frozen" isn't enough on its own

A **tuple** is like a list, written with round brackets, that can't be changed after it's made:

```python
items = ["bolts"]
items.append("nuts")
print(items)  # -> ['bolts', 'nuts']

fixed = ("bolts",)  # the comma makes it a tuple of one item
try:
    fixed.append("nuts")
except AttributeError:
    print("a tuple can't change")  # -> a tuple can't change
```

Entry 7 (A5) showed `frozen=True`: you can't do `p.amount = 99`. But frozen only guards the object's own **labels**. If a label points at a list, the list itself can still change:

```python
from dataclasses import dataclass


@dataclass(frozen=True)
class Order:
    items: list


o = Order(items=["bolts"])
o.items.append("nuts")  # allowed! We didn't reassign o.items; we changed the list it points to
print(o.items)  # -> ['bolts', 'nuts']
```

Think of a locked display case with a box inside. The lock stops you swapping the box for another one, but the box itself still opens. This is called a **shallow** freeze. To freeze all the way down (a **deep** freeze), the things inside must be unchangeable too, so our models use tuples instead of lists. The reviewer caught this; our original test only checked the label.

#### 9.5 Pydantic models: a class that checks its data

You met Pydantic in Entry 7 (B1, `Settings`). Its main job is turning messy outside data into checked Python objects. You describe the shape with type hints (A3), and Pydantic enforces it:

```python
from pydantic import BaseModel, ValidationError


class Item(BaseModel):
    name: str
    quantity: int


i = Item(name="bolt", quantity="3")  # the text "3" is converted to the number 3
print(i.quantity + 1)  # -> 4
try:
    Item(name="bolt", quantity="three")
except ValidationError:
    print("rejected")  # -> rejected
```

The four methods you'll see everywhere:

```python
from pydantic import BaseModel


class Item(BaseModel):
    name: str
    quantity: int


i = Item.model_validate({"name": "nut", "quantity": 2})  # dict -> checked object
print(i)  # -> name='nut' quantity=2
print(i.model_dump())  # -> {'name': 'nut', 'quantity': 2}
print(i.model_dump_json())  # -> {"name":"nut","quantity":2}
j = Item.model_validate_json('{"name": "nut", "quantity": 2}')  # JSON text -> checked object
print(i == j)  # -> True
```

- **validate** means "take outside data, check it, build the object". Data from files, databases and models always comes in through one of these.
- **dump** means the reverse: object to dict, or to JSON text.

**Settings that apply to the whole model** go in `model_config`:

```python
from pydantic import BaseModel, ConfigDict, ValidationError


class Item(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", str_strip_whitespace=True)
    name: str


print(Item(name="  bolt ").name)  # -> bolt
try:
    Item(name="bolt", nmae="typo")
except ValidationError:
    print("unknown field rejected")  # -> unknown field rejected
```

- `str_strip_whitespace=True` trims spaces from the ends of every text field.
- `extra="forbid"` rejects fields the model doesn't know. Without it, Pydantic would quietly *ignore* the misspelled `nmae`, and you'd never find out.
- `frozen=True` you know (9.4).

**A trap: `model_copy` skips the checks.** It's a quick way to copy a model with a change, but it trusts you:

```python
from typing import Annotated

from pydantic import BaseModel, Field


class Price(BaseModel):
    amount: Annotated[int, Field(ge=0)]


p = Price(amount=5)
bad = p.model_copy(update={"amount": -1})
print(bad.amount)  # -> -1
```

`ge=0` should have rejected -1. Our builder used `model_copy` at first, so we replaced it with a small helper that validates again (9.16).

#### 9.6 Reusable field types with `Annotated`

`Annotated[type, rules...]` attaches extra rules to a type. You give it a name once and reuse it everywhere:

```python
from typing import Annotated

from pydantic import BaseModel, Field, ValidationError

Quantity = Annotated[int, Field(gt=0)]  # a whole number, greater than 0


class Line(BaseModel):
    quantity: Quantity


class Receipt(BaseModel):
    quantity: Quantity


try:
    Line(quantity=0)
except ValidationError:
    print("0 rejected")  # -> 0 rejected
```

If the rule ever changes, it changes in one place. Python itself ignores the rules (A3 said type hints are just labels); it's Pydantic that reads them.

#### 9.7 Validators: your own rules

Sometimes `gt` and `min_length` aren't enough. A **validator** is a function Pydantic runs for you. There are three kinds in our code.

**Before and after validators** go on one field. A *before* validator gets the raw input, before Pydantic checks the type. An *after* validator gets the value once it has passed the type check.

```python
from typing import Annotated

from pydantic import AfterValidator, BaseModel, BeforeValidator


def blank_is_none(value):
    return None if value == "" else value


def shout(value):
    return value.upper()


class Form(BaseModel):
    nickname: Annotated[str | None, BeforeValidator(blank_is_none)] = None
    country: Annotated[str, AfterValidator(shout)]


f = Form(nickname="", country="in")
print(f.nickname, f.country)  # -> None IN
```

A validator either returns a value (possibly changed) or raises `ValueError` to reject it.

**Model validators** check rules that involve several fields at once. `mode="after"` means "run once the whole object is built":

```python
from pydantic import BaseModel, ValidationError, model_validator


class Trip(BaseModel):
    start: int
    end: int

    @model_validator(mode="after")
    def check_order(self):
        if self.end < self.start:
            raise ValueError("end is before start")
        return self


try:
    Trip(start=5, end=2)
except ValidationError as e:
    print("end is before start" in str(e))  # -> True
```

`@model_validator(...)` is a decorator (Entry 7, A10): it marks the function so Pydantic knows to run it.

#### 9.8 `with`: "set up, then always clean up"

Some things need cleaning up after use, even if something goes wrong in the middle. A `with` block guarantees the cleanup:

```python
with open("demo.txt", "w") as f:
    f.write("hello")
# here the file is closed, even if write() had failed

with open("demo.txt") as f:
    print(f.read())  # -> hello
```

The object after `with` decides what "set up" and "clean up" mean. For a file, it's open and close. For a database connection (9.12), it's "start a transaction" and "save, or undo everything if there was an error". (Delete `demo.txt` afterwards.)

One more Python word, **`yield`**, because pytest fixtures use it (9.18). A function with `yield` pauses there and can be resumed later:

```python
def visit():
    print("set up")
    yield 42
    print("clean up")


steps = visit()
value = next(steps)  # runs up to the yield  # -> set up
print(value)  # -> 42
next(steps, None)  # runs the rest  # -> clean up
```

---

### Part B: databases from zero

#### 9.9 What a database is

A database is like a workbook of spreadsheets, but strict:
- each sheet is a **table** (vendors, purchase orders, ...);
- each row is one **record** (one vendor);
- each column has a name and a type, and every row must fit.

A database also guarantees things a spreadsheet doesn't: no two vendors share an ID, a delivery can't mention a PO that doesn't exist, and a half-finished change never gets saved.

We use **SQLite**, which is built into Python (`import sqlite3`). The whole database is one file, or lives only in memory. Real ERPs use bigger databases (PostgreSQL, Oracle), but they speak the same language: **SQL**.

#### 9.10 SQL in five commands

SQL ("structured query language") is how you talk to a database. You write a sentence; the database does it.

```python
import sqlite3

conn = sqlite3.connect(":memory:")  # a temporary database in RAM
conn.execute("CREATE TABLE vendors (vendor_id TEXT PRIMARY KEY, name TEXT NOT NULL)")
conn.execute("INSERT INTO vendors (vendor_id, name) VALUES ('V-102', 'Tidewater')")
conn.execute("INSERT INTO vendors (vendor_id, name) VALUES ('V-101', 'Ironleaf')")

print(conn.execute("SELECT name FROM vendors WHERE vendor_id = 'V-102'").fetchall())  # -> [('Tidewater',)]
print(conn.execute("SELECT vendor_id FROM vendors ORDER BY vendor_id").fetchall())  # -> [('V-101',), ('V-102',)]
```

| SQL | Means |
|---|---|
| `CREATE TABLE vendors (...)` | make a new table with these columns |
| `INSERT INTO vendors (...) VALUES (...)` | add a row |
| `SELECT name FROM vendors` | read the `name` column of every row |
| `WHERE vendor_id = 'V-102'` | ...but only rows where this is true |
| `ORDER BY vendor_id` | ...sorted by this column |

Without `ORDER BY`, a database may return rows in any order it likes. If you care about the order, say so. (Our functions do: receipts come back oldest first.)

`connect()` gives you a **connection**: your open line to the database. `execute()` sends one SQL sentence. `fetchall()` collects the answer as a list of rows, each a tuple.

#### 9.11 Keys: no duplicates, no orphans

A **primary key** is the column (or columns) that identifies a row. No two rows may share it:

```python
import sqlite3

conn = sqlite3.connect(":memory:")
conn.execute("CREATE TABLE vendors (vendor_id TEXT PRIMARY KEY, name TEXT NOT NULL)")
conn.execute("INSERT INTO vendors VALUES ('V-101', 'Ironleaf')")
try:
    conn.execute("INSERT INTO vendors VALUES ('V-101', 'Someone else')")
except sqlite3.IntegrityError as e:
    print(e)  # -> UNIQUE constraint failed: vendors.vendor_id
```

A **foreign key** says "this value must exist in that other table". A PO line must belong to a real PO. That stops **orphans**: records that point at nothing.

```python
import sqlite3

conn = sqlite3.connect(":memory:")
conn.execute("PRAGMA foreign_keys = ON")  # SQLite only checks foreign keys when asked to
conn.execute("CREATE TABLE pos (po_number TEXT PRIMARY KEY)")
conn.execute("CREATE TABLE po_lines (po_number TEXT REFERENCES pos (po_number), line_no INTEGER)")
try:
    conn.execute("INSERT INTO po_lines VALUES ('PO-9999', 1)")
except sqlite3.IntegrityError as e:
    print(e)  # -> FOREIGN KEY constraint failed
```

A key can be made of two columns. A PO line is identified by its PO *and* its line number (`PO-1001` line 1 and `PO-1002` line 1 are different rows), so our `po_lines` table says `PRIMARY KEY (po_number, line_no)`.

**Why split a PO into two tables?** One PO has many lines, and a spreadsheet cell can't hold a list. So `purchase_orders` holds one row per PO (number, vendor, date), and `po_lines` holds one row per line, each pointing back at its PO. Receipts and paid invoices are split the same way.

#### 9.12 `?` placeholders, and SQL injection

Our functions search for whatever PO number they're given, and that number will eventually come from a model reading a PDF. Never paste outside text into SQL:

```python
import sqlite3

conn = sqlite3.connect(":memory:")
conn.execute("CREATE TABLE vendors (vendor_id TEXT PRIMARY KEY, name TEXT)")
conn.execute("INSERT INTO vendors VALUES ('V-101', 'Ironleaf'), ('V-102', 'Tidewater')")

sneaky = "x' OR '1'='1"
pasted = f"SELECT name FROM vendors WHERE vendor_id = '{sneaky}'"
print(conn.execute(pasted).fetchall())  # -> [('Ironleaf',), ('Tidewater',)]
print(conn.execute("SELECT name FROM vendors WHERE vendor_id = ?", (sneaky,)).fetchall())  # -> []
```

In the first query the quote mark inside `sneaky` *ended the text early*, and the rest became SQL: `... WHERE vendor_id = 'x' OR '1'='1'`, which is true for every row. That's **SQL injection**, one of the most common security holes there is. A worse string could delete a table.

In the second query, `?` is a **placeholder**. The value is sent separately, and the database treats it as plain data, never as SQL. Every query in our code uses `?`. (`seed.py` uses named placeholders like `:vendor_id`, which work the same way but take their values from a dict.)

`(sneaky,)` is a tuple of one item (9.4), because `execute` wants a sequence of values, one per `?`.

#### 9.13 Transactions: all or nothing

Loading a scenario inserts dozens of rows. If row 30 is bad, we don't want rows 1 to 29 left behind: a half-loaded ERP would give confusing results. A **transaction** groups changes so they're all saved together (**commit**) or all undone (**rollback**). In Python, `with conn:` (9.8) does that:

```python
import sqlite3

conn = sqlite3.connect(":memory:")
conn.execute("CREATE TABLE vendors (vendor_id TEXT PRIMARY KEY)")
try:
    with conn:
        conn.execute("INSERT INTO vendors VALUES ('V-101')")
        conn.execute("INSERT INTO vendors VALUES ('V-101')")  # duplicate: fails
except sqlite3.IntegrityError:
    pass
print(conn.execute("SELECT count(*) FROM vendors").fetchone())  # -> (0,)
```

The first insert worked, but it was undone because the second one failed. Zero rows, not one.

**Why money is stored as TEXT.** SQLite has no Decimal type. Its `REAL` type is a float (9.1), with about 16 significant digits:

```python
import sqlite3

conn = sqlite3.connect(":memory:")
conn.execute("CREATE TABLE t (as_real REAL, as_text TEXT)")
conn.execute("INSERT INTO t VALUES (?, ?)", (12345678901234567.89, "12345678901234567.89"))
print(conn.execute("SELECT as_real, as_text FROM t").fetchone())  # -> (1.2345678901234568e+16, '12345678901234567.89')
```

So we store `"12345678901234567.89"` as text and turn it back into a `Decimal` when reading. But text has its own trap. Remember 9.1: equal numbers can be different text, and SQL compares text letter by letter:

```python
import sqlite3

conn = sqlite3.connect(":memory:")
print(conn.execute("SELECT '100.00' = '100.00', '100' = '100.00'").fetchone())  # -> (1, 0)
```

(1 means true, 0 means false.) A duplicate check that asks `WHERE total = ?` would miss a $100 invoice stored as `"100"`. The fix: every amount gets exactly **one spelling** before it's stored, always two decimals. That's the `_to_cents` validator in 9.14. The reviewer found this gap.

---

### Part C: our code

#### 9.14 `domain.py`: the shapes of our data

**What it's for.** It describes every kind of record the agent will handle: invoices and their lines, plus what the ERP holds (vendors, POs, receipts, paid invoices). Each is a Pydantic model (9.5). Anything that enters the program, whether from JSON files, the database, or a model reading a PDF, gets checked against these shapes first. That's Entry 8.6's "validate at the boundary".

**Shape, not truth.** These models check that a total *is* an amount with two decimals. They don't check that the total is *right*. A wrong invoice must still load, because spotting what's wrong with it is the agent's job (milestone 3).

**The reusable field types (9.6):**

```python
# from src/ap_agent/domain.py
Text = Annotated[str, Field(min_length=1)]  # required text: blank isn't allowed
OptionalText = Annotated[Text | None, BeforeValidator(_blank_is_missing)]
Money = Annotated[Decimal, Field(ge=0, decimal_places=2), AfterValidator(_to_cents)]
Price = Annotated[Decimal, Field(ge=0, decimal_places=4)]  # a unit price; may be finer than cents
Quantity = Annotated[Decimal, Field(gt=0)]  # how many; never zero or negative
LineNo = Annotated[int, Field(ge=1)]  # PO line numbers start at 1
```

- `Text`: a string with at least one character. With whitespace stripping (below), `"   "` becomes `""` and is rejected.
- `OptionalText`: text, or `None` for "not given". The before validator turns `""` into `None` first. Why? When a model reads an invoice with no PO, it might write `""` instead of `null`. Without this, the agent would look for a PO whose number is the empty string.
- `Money`: never negative, at most 2 decimals (`decimal_places=2` rejects `541.255`), and then given its one spelling:

```python
# from src/ap_agent/domain.py
def _to_cents(amount: Decimal) -> Decimal:
    return amount.quantize(CENT) + 0  # "+ 0" turns -0.00 into 0.00
```

  `quantize(CENT)` (9.1) writes it with exactly two decimals; it never actually rounds here, because `decimal_places=2` already rejected anything finer.
- `Price`: unit prices can be finer than a cent (conduit at $3.125 per foot), so up to 4 decimals.
- `Quantity`: greater than zero. A Decimal, not an int, because you can buy 2.5 kg of something.

**The base class** every model shares (inheritance, Entry 7 A6):

```python
# from src/ap_agent/domain.py
class Record(BaseModel):
    model_config = ConfigDict(
        frozen=True,
        extra="forbid",  # an unknown field is a mistake (often a typo), not something to ignore
        str_strip_whitespace=True,  # "  IL-1001 " becomes "IL-1001"
    )
```

Every other model says `class Invoice(Record)`, so it gets these three settings (9.5) without repeating them.

**Outcomes and reasons (9.3).** `Outcome` has the three final answers. `ReasonCode` has 12 reasons an invoice wasn't simply approved. Each reason leads to one outcome:

```python
# from src/ap_agent/domain.py
REASON_OUTCOME: dict[ReasonCode, Outcome] = {
    ReasonCode.PRICE_MISMATCH: Outcome.FLAGGED,
    ReasonCode.UNKNOWN_VENDOR: Outcome.NEEDS_REVIEW,
```

(Only two of the twelve lines are shown.) The rule of thumb: **FLAGGED** means a specific problem was proven (the price is wrong, it's a duplicate). **NEEDS_REVIEW** means nothing is proven wrong, but a human must decide (a new vendor, a changed bank account, a big amount).

When there are several reasons, the most serious wins:

```python
# from src/ap_agent/domain.py
def outcome_for(reasons: Iterable[ReasonCode]) -> Outcome:
    outcomes = {REASON_OUTCOME[reason] for reason in reasons}
    if Outcome.FLAGGED in outcomes:
        return Outcome.FLAGGED
    if Outcome.NEEDS_REVIEW in outcomes:
        return Outcome.NEEDS_REVIEW
    return Outcome.APPROVED
```

- `{... for reason in reasons}` is a **set comprehension**: like the list comprehension in Entry 7 (A12), but with curly brackets it builds a set, which drops repeats.
- `Iterable[ReasonCode]` in the type hint means "anything you can loop over that gives reason codes": a list, a tuple, a set.
- No reasons at all means APPROVED.

**The invoice:**

```python
# from src/ap_agent/domain.py
class Invoice(Record):
    vendor_name: Text
    vendor_tax_id: OptionalText = None
    invoice_number: Text
    invoice_date: date
    po_number: OptionalText = None  # some invoices have no purchase order
    currency: str = Field(default="USD", pattern=r"^[A-Z]{3}$")  # e.g. USD, EUR
    lines: tuple[LineItem, ...] = Field(min_length=1)
    subtotal: Money
    tax: Money
    total: Money
    bank_account: OptionalText = None  # where the vendor asks to be paid
```

- `= None` gives a default, so those fields may be left out.
- `pattern=r"^[A-Z]{3}$"` is a **regular expression**, a tiny language for describing text. This one means: start (`^`), exactly three (`{3}`) capital letters (`[A-Z]`), end (`$`). So `USD` passes, while `usd` and `US` fail.
- `tuple[LineItem, ...]` means "a tuple of any number of LineItems" (the `...` is real Python here, meaning "any length"). Pydantic accepts a list in the input and stores a tuple (9.4).
- `invoice_date: date` accepts `"2026-11-10"` and rejects `"10/11/2026"` (is that 10 November or October 11?).

**The ERP records** follow the same pattern: `Vendor`, `PurchaseOrder` with `POLine`s, `GoodsReceipt` with `ReceiptLine`s, and `PaidInvoice` with `PaidLine`s. A few of them carry a model validator (9.7) for rules that involve the lines together:

```python
# from src/ap_agent/domain.py
    @model_validator(mode="after")
    def check_lines(self) -> "PaidInvoice":
        if self.lines and self.po_number is None:
            raise ValueError("lines need a po_number: they say how much of a PO line was billed")
        _check_no_repeats(line.po_line_no for line in self.lines)
        return self
```

A paid invoice's lines say "we paid for 30 of PO line 1". That means nothing without knowing which PO, hence the first rule. The second rule stops the same line appearing twice: "line 1: 30" and "line 1: 5" on one invoice is almost certainly a data mistake. `"PaidInvoice"` in quotes is how a method names its own class as a type hint.

Finally, `ErpState` bundles everything in the ERP at one moment, as four tuples. A scenario carries one.

#### 9.15 `erp/db.py` and `erp/seed.py`: the filing cabinet

**What it's for.** In a real company the agent would look things up in the ERP. We can't use a real one, so we build a small pretend one (a **mock**) with the same kind of tables. Each test scenario loads its own fresh copy.

**`SCHEMA`** is one big text of `CREATE TABLE` sentences (9.10). Seven tables: `vendors`, `purchase_orders` + `po_lines`, `goods_receipts` + `receipt_lines`, `paid_invoices` + `paid_invoice_lines`. The pairs are split as described in 9.11.

**`connect()`** opens the database and gets it ready:

```python
# from src/ap_agent/erp/db.py
def connect(path: str | Path = ":memory:") -> sqlite3.Connection:
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row  # rows can be read by column name: row["name"]
    conn.execute("PRAGMA foreign_keys = ON")  # SQLite only checks REFERENCES when asked to
    conn.executescript(SCHEMA)
    return conn
```

- `row_factory = sqlite3.Row` makes rows behave like dicts, so `dict(row)` gives `{"vendor_id": "V-101", ...}`. Then `Vendor.model_validate(dict(row))` turns it into a checked `Vendor`.
- `executescript` runs several SQL sentences at once.
- `CREATE TABLE IF NOT EXISTS` (in `SCHEMA`) means opening an existing database file doesn't wipe it.

**Reading.** Each function asks one question and returns domain models:

```python
# from src/ap_agent/erp/db.py
def get_purchase_order(conn: sqlite3.Connection, po_number: str) -> PurchaseOrder | None:
    header = conn.execute(
        "SELECT * FROM purchase_orders WHERE po_number = ?", (po_number,)
    ).fetchone()
    if header is None:
        return None
    lines = conn.execute(
        "SELECT line_no, description, quantity, unit_price FROM po_lines "
        "WHERE po_number = ? ORDER BY line_no",
        (po_number,),
    ).fetchall()
    return PurchaseOrder.model_validate(dict(header) | {"lines": [dict(r) for r in lines]})
```

1. Fetch the PO's own row (`SELECT *` means every column; `fetchone()` gives one row or `None`).
2. Not found? Return `None`. "No such PO" is a normal answer, not an error, because invoices quoting wrong PO numbers are one of our test cases.
3. Fetch its lines, in line order.
4. `dict(header) | {"lines": [...]}` merges two dicts (`|` on dicts means "combine; the right side wins on clashes"). The result has the shape `PurchaseOrder` expects, and `model_validate` checks it on the way out. The text `"12.50"` from the database becomes `Decimal("12.50")`.

Two strings written side by side, like `"... FROM po_lines " "WHERE ..."`, are joined into one by Python. That's just a way to split a long line.

**Writing: `seed()`.** It loads a whole `ErpState` in one transaction (9.13):

```python
# from src/ap_agent/erp/seed.py
    data = erp.model_dump(mode="json")

    with conn:  # commits at the end, or rolls back if anything inside raises an error
```

`model_dump(mode="json")` turns the models into plain dicts where Decimals and dates are already text (`"12.50"`, `"2026-11-05"`). That's exactly the form the database stores. Then there's one `INSERT` per table, using named placeholders (9.12). `executemany` runs the same `INSERT` once for each item in a list.

The order matters: vendors first, then POs, then receipts. A receipt's foreign key points at a PO, so the PO must already be there.

#### 9.16 Scenarios: the exam and its answer key

**What a scenario is.** One test case, saved as one JSON file. It holds:
- `erp`: the ERP's contents for this case;
- `invoice`: what's on the invoice (what a perfect reader would extract from the PDF);
- `expected`: the right answer, an outcome plus reasons;
- `split`: `dev` or `test` (9.20);
- `layout`: which of the three PDF designs to draw it in.

In `src/ap_agent/scenarios.py`, `Scenario` and `Expected` are Pydantic models. `Expected` has a model validator that refuses a label that contradicts itself:

```python
# from src/ap_agent/scenarios.py
        if self.outcome != outcome_for(self.reasons):
            raise ValueError(f"reasons {self.reasons} lead to {outcome_for(self.reasons)}")
```

So "APPROVED, because of PRICE_MISMATCH" can't even be loaded.

**Why generate them with code?** Writing 32 JSON files by hand means 32 chances to add up a total wrong. `scripts/build_scenarios.py` builds every scenario from a few helpers:
- the **base world**: five made-up vendors, three older POs that were delivered and paid in October, plus a few paid invoices. These are **distractors**: the agent must find the right records among them.
- `make_invoice(...)` computes line totals, subtotal, tax and total itself, so the arithmetic is always right. A broken case is made by changing one field afterwards. That way exactly one thing is wrong, on purpose.
- `changed(model, **updates)` copies a model with some fields changed and validates it again. It replaced `model_copy`, which skips validation (9.5).
- One function per category (`clean_cases`, `price_cases`, ...) tells each story.

The 32 cases: 8 clean, 3 price (one is inside the 1% tolerance, so approved), 3 quantity, 4 duplicate, 2 unknown vendor, 2 changed bank account, 3 missing or wrong PO, 2 math errors, 3 approval limit, 2 partial delivery. That gives 12 APPROVED, 13 FLAGGED and 7 NEEDS_REVIEW. Run `uv run ap scenarios` to see them all.

**Edge cases on purpose.** Some cases sit right on a boundary, because that's where code goes wrong:
- price-01: 0.48% over the PO price, inside the 1% tolerance, so APPROVED;
- limit-02: exactly $10,000.00, and the rule is "*above* $10,000", so APPROVED;
- limit-03: subtotal $9,434.00 is under the limit, but $10,000.04 with tax is over it;
- duplicate-02: the same invoice number written `IL 0471` instead of `IL-0471`.

#### 9.17 The PDFs, and `ap scenarios`

`scripts/generate_invoices.py` draws each scenario's invoice as a PDF using **reportlab**, a library for drawing PDFs. You get a **canvas** (a blank page) and draw text at x, y positions, measured in **points** (1/72 of an inch) from the bottom-left corner. A US letter page is 612 × 792 points.

There are three layouts (`classic`, `modern`, `compact`) with different labels ("Invoice No." / "Invoice #" / "INV"), date formats, and column orders. If every invoice looked the same, an extractor could learn the one layout and fail on the first real invoice.

Two details worth knowing:
- `Canvas(..., invariant=1)` leaves the creation time out of the file, so the same scenario always gives exactly the same bytes. Tests can then compare files, and you don't get a "changed" PDF every time you rebuild.
- The PDFs are **git-ignored**: they're made from the JSON, so anyone can rebuild them with one command. Only the source of truth (the JSON) is committed.

`ap scenarios` is a new command. It lists every scenario with its split, expected outcome and reasons. `--split test` shows only the held-out ones. `Split` is a `StrEnum` (9.3), so Typer rejects a misspelled value like `--split tset` for us.

---

### Part D: testing the data

#### 9.18 Fixtures with `yield`, and `tmp_path`

Many ERP tests need the same thing: a fresh database loaded with known records. A **fixture** (Entry 7, C9) makes it:

```python
# from tests/test_erp.py
@pytest.fixture
def erp():
    """A fresh in-memory ERP, seeded with STATE, for each test that asks for it."""
    conn = connect()
    seed(conn, STATE)
    yield conn  # the test runs here
    conn.close()  # then this cleans up
```

- `@pytest.fixture` marks the function as a fixture (it's a decorator).
- A test asks for it by name: `def test_receipts_come_back_in_date_order(erp):`.
- pytest runs the fixture up to `yield` (9.8), hands the connection to the test, runs the test, then resumes after `yield` to clean up. The cleanup runs even if the test failed.
- Every test gets its **own** fresh database, so one test can't spoil another.

`tmp_path` is a fixture pytest already has. It gives each test a new empty folder, and pytest deletes old ones for you. Our tests use it for the "a file database keeps its data" test and for writing PDFs, so nothing lands in the real project folder.

#### 9.19 Testing data, not just code

Scenarios are test data: **if a label is wrong, every score built on it is wrong.** An agent that answers correctly gets marked down, and you'd "fix" the agent toward the wrong answer. So `tests/test_scenarios.py` checks the data itself:
- the counts, and that ids are unique;
- that arithmetic is correct everywhere except where `MATH_ERROR` is expected;
- that every scenario loads into a fresh ERP;
- a **label audit**: a second, independent, simple-minded implementation of each rule, run on every scenario, which must agree with the label.

Here's part of the duplicate audit:

```python
# from tests/test_scenarios.py
    duplicate = any(same_number(p.invoice_number, inv.invoice_number) for p in paid)
    possible = any(
        not same_number(p.invoice_number, inv.invoice_number)
        and p.total == inv.total
        and abs((p.invoice_date - inv.invoice_date).days) <= 7
        for p in paid
    )

    assert duplicate == (ReasonCode.DUPLICATE in s.expected.reasons)
    assert possible == (ReasonCode.POSSIBLE_DUPLICATE in s.expected.reasons)
```

- `any(... for p in paid)` is True if the condition holds for at least one paid invoice.
- Read the last two lines as: "there **is** a duplicate in the data exactly when the label **says** DUPLICATE". `==` between two True/False values checks they agree. That catches both directions: a missing label and a label with nothing behind it.

This audit is deliberately **dumb**: brute force, no cleverness. It's not the agent's code; it only has to be obviously right. When milestone 3 writes the real checks, both will have to agree on all 32 cases.

**The audit's first catch.** When I ran it against the old data, it failed on qty-03. That case was meant to test one thing: billing more pallets than were delivered. But it billed 30 pallets ($435.00) six days after a paid invoice for... $435.00. Same vendor, same amount, within 7 days, different number: that is *also* a possible duplicate, and the label didn't say so. The reviewer had spotted it by reading; the audit proved it. The case now bills 25 pallets ($362.50) so it tests one thing again.

#### 9.20 The dev/test split

Think of exam preparation. If you practise on the actual exam questions, your score says nothing about what you've learned. So:
- **dev** cases (21) are the practice questions. We look at them while improving the agent's prompts.
- **test** cases (11) are the real exam. We only *score* them, never study them.

If the agent does well on dev but badly on test, we've **overfitted**: tuned the agent to those particular cases instead of making it good in general.

The split is an explicit list (`TEST_IDS` in the builder), and a test checks that **every reason and every outcome appears in both halves**. Otherwise the exam could include a kind of question you never practised, or you'd practise something the exam never checks. (The first version simply held out the last case of each category. The reviewer showed that left the test half without any DUPLICATE or OVER_APPROVAL_LIMIT case.)

#### 9.21 The stale-file check

The JSON files are generated from `build_scenarios.py`. What if someone edits the script and forgets to rerun it? The files would quietly disagree with the code. This test catches that:

```python
# from tests/test_scenarios.py
def test_committed_files_match_the_builder():
    built = {s.id: s for s in build_all()}

    assert {s.id: s for s in SCENARIOS} == built
    assert sorted(p.stem for p in SCENARIO_DIR.glob("*.json")) == sorted(built)
```

It builds everything in memory and compares it with what's in the files. The second assert also catches a leftover file from a deleted scenario. (`p.stem` is a file name without its extension: `clean-01.json` → `clean-01`.) Files like these, which a test compares against, are often called **golden files**.

#### 9.22 Reading the PDF back

How do you test a PDF? You can't easily check how it looks, but you can check that its **text can be read back**, which is what the agent will need. The tests render a PDF, read it with **pypdf** (the same library the agent will use in milestone 4), and check that the vendor, invoice number, PO, every line, the subtotal, tax, and total are all there.

This found a real problem. In the classic layout, "INVOICE" (top right) and the vendor name (top left) were drawn at the same height. pypdf read them as one line and glued them together: `INVOICEIronleaf Industrial Supply Co.` An extractor might then think the vendor is called "INVOICEIronleaf". A test now checks the vendor name comes out on a line of its own. It still failed after moving "INVOICE" up 12 points, so I measured: pypdf needs about a 20-point gap for 22-point text. It's now 24 points.

#### 9.23 The review, and mutation testing (again)

As in milestone 1, a fresh reviewer (a subagent that hadn't seen the work) read everything. Besides qty-03 (9.19), it found:
- equal amounts could be stored as different text (9.13);
- negative totals were accepted;
- `frozen` was shallow (9.4);
- the test split lacked some reasons (9.20);
- `""` wasn't treated as "missing";
- a few smaller things: the month-end date bug (9.2), a trailing full stop after the bank account on one layout, and a quantity that could print as `1E+2`.

Each fix started with a test that failed on the old code (21 new failing checks, all failing for the reason they should), then the fix.

**Mutation testing** (Entry 8.5) again broke the code on purpose, one line at a time. This time there was a twist. Before, breaking the *builder* was always "caught", but only because the JSON files no longer matched it (9.21). That proves nothing about the label audits. So for each builder mutation the check now **rebuilds the data first**. Only the audits can catch it then. For example: change "30 days" to "8 days" in a possible-duplicate case and see whether anything notices.

The first run caught 54 of 59. Each miss taught something:
- **A test passing for the wrong reason.** The "negative price is rejected" test used a line with price -1 *and* line total -1. Once money couldn't be negative, the line total got rejected first, so the price rule could be deleted and the test still passed. Now the line total is a valid 1, so only the price can be the reason.
- **A test that can't see the difference.** The PDF test checked the subtotal was printed, but its example invoices had no tax, so subtotal and total were the same number. Swapping them on the page went unnoticed. The new test uses invoices that have tax.
- **Values too easy.** Storing PO prices as REAL (float) wasn't caught, because 12.50 and 1310.25 survive a trip through a float. A test with 17 significant digits doesn't.
- **A rule no data touches.** Changing the builder's half-up rounding (9.1) changed nothing, because no scenario hits an exact half cent. A direct test of the rounding helper now covers it.
- **A broken mutation.** One "break" edited a comment instead of the code, because the same text appeared in the comment first. That was my script's fault, not the tests'.

After fixing those: **59 of 59 caught**, 333 tests in total. The lesson from Entry 8 again, in a new form: **a passing test is only evidence if it could have failed for the reason you think.**

#### 9.24 Known limits (on purpose)

- **Credit notes** (negative invoices) aren't supported: money can't be negative.
- **PO numbers** must match exactly. `po-3901` wouldn't find `PO-3901`. Milestone 3 should tidy them (capitals, spaces) before searching.
- **Dates**: Pydantic accepts the number `0` as a date (1 January 1970). The agent will hand over dates as text, so this is noted rather than fixed.
- **Everything is USD.** The field exists, but no case uses another currency.

#### 9.25 Words to know

Decimal, float, quantize, banker's rounding, ISO date, timedelta, enum, StrEnum, tuple, shallow vs deep freeze, Pydantic model, validate / dump, `model_config`, `Annotated`, before / after / model validator, context manager (`with`), `yield`, database, table, row, column, SQL, `SELECT` / `INSERT` / `WHERE` / `ORDER BY`, primary key, foreign key, orphan, placeholder, SQL injection, transaction, commit, rollback, mock, schema, scenario, label, label audit, distractor, edge case, dev/test split, overfitting, golden file, stale file, fixture, `tmp_path`, regular expression.

#### 9.26 Check yourself

Try each one before opening the answer.

1. What does `print(Decimal("1.10") == Decimal("1.1"), str(Decimal("1.10")) == str(Decimal("1.1")))` print, and why does the second part matter for our database?
2. A model is `frozen=True` and has a field `tags: list[str]`. Can `record.tags.append("x")` succeed? What did we do about it?
3. Why does `get_purchase_order` return `None` instead of raising an error when the PO doesn't exist?
4. A colleague writes `conn.execute(f"SELECT * FROM vendors WHERE name = '{name}'")`. What's wrong, and what's the fix?
5. `seed()` inserts 40 rows and row 37 breaks a foreign key. How many rows are in the database afterwards, and which line of code makes that so?
6. Why are 11 scenarios marked `test`, and why must every reason appear in both halves?
7. The scenario builder changed, but nobody reran it. Which test fails?
8. Before milestone 2, a test only checked `inv.total = ...` was rejected. Why wasn't that enough?

<details><summary>Answers</summary>

1. `True False`. As numbers they're equal; as text they're not. The database stores money as text and compares text, so without one fixed spelling a search for `"1.10"` would miss `"1.1"`. `_to_cents` gives every amount exactly two decimals.
2. Yes: frozen only blocks `record.tags = ...`, not changes inside the list. We use tuples, which can't be changed at all.
3. Because "no such PO" is a normal, expected answer (invoices quoting wrong PO numbers are a test case), not a program failure. The caller checks for `None` and reports PO_NOT_FOUND.
4. Pasting text into SQL allows SQL injection: a name containing a quote mark can rewrite the query. Use a placeholder: `conn.execute("SELECT * FROM vendors WHERE name = ?", (name,))`.
5. Zero. `with conn:` wraps all the inserts in one transaction, which is rolled back when any of them fails.
6. They're the held-out exam: only scored, never used for tuning, so the score is honest. A reason missing from either half means either it's never tested on unseen cases, or never practised.
7. `test_committed_files_match_the_builder`: the files no longer equal what `build_all()` produces.
8. It only proved the model's own labels can't be reassigned. The lines list could still be changed with `append` (a shallow freeze). Now there's a test for that too.

</details>

**If something is still unclear, tell me its number (like "9.7" or "9.13") and I'll explain just that part a different way.**

---
