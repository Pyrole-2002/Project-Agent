# Project Log (Claude's working doc)

Purpose: keep track of where the project is, what was decided, and why, so any future session can pick up without re-deriving context. This doc can be edited and restructured. The learning doc (`docs/LEARNING.md`) is the append-only one.

## Context

- **Owner's goal:** practice for a **solo** 6-hour hackathon run by **Zamp** (zamp.ai), where they have to build an AI agent. Secondary goals: learn agent-building end to end, and end up with a resume-worthy project.
- **Owner's background:** Python. **Zero AI/ML background**, so explain everything from scratch. Wants industry best practices used *and named/explained*.
- **Hackathon facts known:** solo; ~$2.5k of model API credits provided (provider and access method unknown); AI coding tools allowed. Unknown: judging criteria, exact problem statement.
- **Zamp, as researched 2026-11-29:** AI agents ("digital employees") for enterprise finance and ops: order-to-cash, procure-to-pay, accounting/reporting, banking ops (chargebacks). Runs on Amazon Bedrock. (A different company, zamp.com, does sales tax; assumed not ours.)
- **Machine:** Windows 11, Python 3.14.0, uv 0.12.1, git 2.55, Node 24.11. **GPU: NVIDIA RTX 5070 Ti, 16 GB VRAM; 31 GB RAM; Ryzen 7 7700.** Ollama not installed yet.
- **How we work:** after every step, update this log and append a new entry to `docs/LEARNING.md`. **Never run git**: give the owner the commands (see CLAUDE.md).
- **Repo:** the owner is creating an empty GitHub repo and doing the first push themselves. `.gitignore` and `README.md` were added for it.

## Current status

**Phase:** Milestone 1 planned. Design approved by owner 2026-11-30. M1 implementation plan: `docs/plans/2026-11-30-m1-setup-first-model-call.md` (6 tasks). Waiting on owner to review the plan, pick an execution method, and OK the model downloads.

Ollama v0.40.19 is installed (2026-11-30), with no models pulled yet. Its folder isn't on PATH in Claude's shell yet; use `$env:LOCALAPPDATA\Programs\Ollama\ollama.exe` or a new terminal.

## Milestones

| # | Milestone | Status | Date |
|---|-----------|--------|------|
| 0 | Kickoff: research Zamp, set up the two docs, start brainstorming | done | 2026-11-29 |
| 0.5 | Decide what the agent does, the stack, the scope; write the design | done, approved by owner | 2026-11-30 |
| 1 | Setup + first model call + model bake-off | planned | 2026-11-30 |
| 2 | Domain models + mock ERP + synthetic invoices | not started | |
| 3 | Deterministic checks + tool registry | not started | |
| 4 | Extraction (PDF → validated Invoice) | not started | |
| 5 | Hand-written agent loop + CLI | not started | |
| 6 | Policy gate + human review + audit trail | not started | |
| 7 | Evals (false-approval rate, baseline, model comparison) | not started | |
| 8 | Streamlit demo UI | not started | |
| 9 | Port to LangGraph + compare | not started | |
| 10 | Polish + hackathon playbook | not started | |

## Decisions

| Date | Decision | Why | Who decided |
|------|----------|-----|-------------|
| 2026-11-29 | Keep both docs as local Markdown under `docs/` | Versionable with the code, readable by future sessions, shows up on GitHub | Claude's call |
| 2026-11-29 | Domain: a finance-ops agent like Zamp's (option A) | Most direct hackathon practice; strong resume story | Owner |
| 2026-11-29 | Language: Python | Owner's preference; also the most common language for agent work | Owner |
| 2026-11-29 | Agent: AP invoice agent (extract → 3-way match tools → approve / flag / human review, audit trail, evals) | Mirrors Zamp's procure-to-pay product | Proposed by Claude, accepted by owner |
| 2026-11-29 | Build approach: hand-written loop first, port to LangGraph later | Learn the fundamentals, then the framework | Owner |
| 2026-11-29 | Models: free open-weight models (from Hugging Face) run locally via **Ollama**, called through the **OpenAI-compatible API** (`openai` Python client + `base_url`) | Owner wants zero cost. HF's hosted free credits are ~$0.10/month or removed, so not viable. The 16 GB GPU runs ~8–14B models well. The OpenAI-compatible format is the de-facto standard (Ollama, vLLM, Groq, HF, OpenAI, Bedrock's OpenAI-compatible endpoint), so the hackathon's provider is a config swap | Owner asked for free; Claude picked local + OpenAI-compatible |
| 2026-11-29 | Design for small models: deterministic code does checks; LLM extracts and decides; strict schemas + validation + retries | Small open models are weaker at multi-step tool use than frontier models | Claude's call |

## Open questions

- Which provider the hackathon credits are for (ask organizers; check the invite email).
- Judging criteria (demo? code quality? business impact?).

## Next steps

1. Owner reviews the M1 plan, picks an execution method (native vs subagent-driven), and OKs the model downloads (~28 GB total from the Ollama registry).
2. Build M1 Tasks 1–4 (no downloads needed), then Task 5 (bake-off) and Task 6 (docs).
3. Model candidates for the bake-off: Qwen3 14B, Qwen3.5 9B, gpt-oss 20B (confirm Ollama tags at setup). Owner sets `OLLAMA_CONTEXT_LENGTH=16384` (a user env var, so the owner runs it).

Plan-level calls I made (owner can override): default retries come from the openai client's built-in `max_retries` rather than a hand-written loop; `FakeLLM` lives in `tests/fakes.py`; settings use the `AP_` env prefix; the bake-off is a script (`scripts/smoke_test.py`), not a CLI command.
