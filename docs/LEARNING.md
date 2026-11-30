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
