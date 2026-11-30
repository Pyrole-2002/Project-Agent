# Milestone 1: Setup + First Model Call — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A working Python project where `uv run ap hello` gets a reply from a local Ollama model through a swappable, tested LLM adapter, plus a bake-off script that compares 2–3 candidate models on chat, tool calling, and structured output.

**Architecture:** `config.py` loads settings from env / `.env` (pydantic-settings). `llm.py` is the only module that talks to a model: it wraps the `openai` client pointed at Ollama's OpenAI-compatible endpoint and returns our own small `LLMResponse` type, behind an `LLMClient` Protocol so tests inject a `FakeLLM`. `cli.py` (typer) exposes `ap hello`. `scripts/smoke_test.py` runs the bake-off.

**Tech Stack:** Python 3.13, uv, openai (v3.60, which uses httpx2), pydantic v2, pydantic-settings, typer, pytest, ruff, httpx2 (test transport), Ollama.

> **Build note (2026-11-30):** Tasks 1–4 built. Deviations: `httpx2` replaces `httpx` everywhere (the installed openai v3 uses it); `__version__` is read from package metadata; ruff excludes `docs/`; the code walkthrough became LEARNING Entry 6, so Task 6's entry is now Entry 7.

**Spec:** `docs/design/2026-11-30-ap-invoice-agent-design.md` (sections 3, 5.2, 5.3, 5.9, 6 row 1, 8)

## Global Constraints

- Python **3.13**, pinned in `.python-version`; `requires-python = ">=3.13"`; managed with **uv** (`uv add`, `uv run`, `uv.lock` committed).
- src layout: package at `src/ap_agent/`.
- `llm.py` is the **only** module that imports `openai`.
- Temperature **0** and a fixed seed (**42**) on every model call.
- Default base URL `http://localhost:11434/v1` (Ollama). Swapping providers = editing `.env` only.
- Secrets never committed: real `.env` is git-ignored; `.env.example` has fake/default values only. API key typed as `SecretStr`.
- Unit tests never need a GPU or network (FakeLLM / `httpx.MockTransport`).
- `ruff check .` and `ruff format --check .` clean before every commit.
- **Claude never runs git.** Every "Commit" step = Claude gives the owner the commands in chat.
- After each task: update `docs/PROJECT_LOG.md`; append to `docs/LEARNING.md` at the end of the milestone (Task 6).

## Review Focus

1. **Ollama not running / wrong base URL** → `ap hello` prints one friendly line ("Can't reach the model server at …. Is Ollama running?") and exits 1, no traceback. Test in Task 4.
2. **Model not pulled** (server returns 404) → friendly message naming the model and the fix (`ollama pull <model>`), exit 1. Test in Task 3 (error mapping) and Task 4.
3. **Model emits tool-call arguments that aren't valid JSON** (common with small models) → no crash; `ToolCall.arguments is None` and `raw_arguments` keeps the text so the caller (milestone 5) can re-ask. Test in Task 3.
4. **Thinking models put `<think>…</think>` in `content`** (Qwen3 can) → stripped from `LLMResponse.content`. Test in Task 3.
5. **Server omits `usage`** (some OpenAI-compatible servers do) → tokens recorded as 0, no crash. Test in Task 3.

---

### Task 1: Project scaffold and tooling

**Files:**
- Create: `pyproject.toml`, `.python-version`, `uv.lock` (generated), `src/ap_agent/__init__.py`, `tests/__init__.py`, `tests/test_package.py`

**Interfaces:**
- Produces: importable package `ap_agent` with `__version__: str`; console script `ap = "ap_agent.cli:app"` (target created in Task 4).

- [ ] **Step 1: Pin Python and create the package**

Run: `uv python install 3.13`, then `uv init --package --name ap-agent --python 3.13 .` (keep existing README/.gitignore; delete any `main`/hello stub uv generates). Ensure `.python-version` contains `3.13`.

- [ ] **Step 2: Add dependencies**

Run: `uv add openai pydantic pydantic-settings typer` and `uv add --dev pytest ruff httpx`.

- [ ] **Step 3: Configure tools in `pyproject.toml`**

```toml
[project.scripts]
ap = "ap_agent.cli:app"

[tool.ruff]
line-length = 100
target-version = "py313"

[tool.ruff.lint]
select = ["E", "F", "I", "UP", "B", "SIM"]

[tool.pytest.ini_options]
testpaths = ["tests"]
addopts = "-ra --strict-markers"
```

- [ ] **Step 4: Write the failing test** — `tests/test_package.py`

```python
import ap_agent

def test_package_has_version():
    assert isinstance(ap_agent.__version__, str)
    assert ap_agent.__version__ == "0.1.0"
```

- [ ] **Step 5: Run it** — `uv run pytest -v` → FAIL (`__version__` missing) unless uv's stub already defines it.

- [ ] **Step 6: Set `__version__ = "0.1.0"` in `src/ap_agent/__init__.py`** (package docstring: one line on what the project is).

- [ ] **Step 7: Verify** — `uv run pytest -v` PASS; `uv run ruff check .` and `uv run ruff format --check .` clean.

- [ ] **Step 8: Commit (owner)** — `git add .` / `git commit -m "build: scaffold uv project with ruff and pytest"`.

---

### Task 2: Settings (`config.py`)

**Files:**
- Create: `src/ap_agent/config.py`, `.env.example`, `tests/test_config.py`

**Interfaces:**
- Produces: `class Settings(BaseSettings)` with `env_prefix="AP_"`, `env_file=".env"`, `extra="ignore"`, fields:
  - `llm_base_url: str = "http://localhost:11434/v1"`
  - `llm_model: str = "qwen3:14b"`
  - `llm_api_key: SecretStr = SecretStr("ollama")` (Ollama ignores it, but the openai client requires a non-empty key)
  - `llm_timeout_s: float = 120.0`
  - `llm_max_retries: int = 2` (≥0)
  - `llm_seed: int = 42`
- Produces: `get_settings() -> Settings` (cached with `functools.lru_cache`).

- [ ] **Step 1: Write failing tests** — `tests/test_config.py`

```python
from ap_agent.config import Settings

def test_defaults_point_at_local_ollama(monkeypatch):
    for k in ["AP_LLM_BASE_URL", "AP_LLM_MODEL", "AP_LLM_API_KEY"]:
        monkeypatch.delenv(k, raising=False)
    s = Settings(_env_file=None)
    assert s.llm_base_url == "http://localhost:11434/v1"
    assert s.llm_api_key.get_secret_value() == "ollama"
    assert s.llm_seed == 42

def test_env_vars_override(monkeypatch):
    monkeypatch.setenv("AP_LLM_MODEL", "gpt-oss:20b")
    monkeypatch.setenv("AP_LLM_TIMEOUT_S", "5")
    s = Settings(_env_file=None)
    assert s.llm_model == "gpt-oss:20b"
    assert s.llm_timeout_s == 5.0

def test_api_key_is_hidden_in_repr():
    s = Settings(_env_file=None, llm_api_key="sk-real-secret")
    assert "sk-real-secret" not in repr(s)

def test_env_example_parses():
    s = Settings(_env_file=".env.example")
    assert s.llm_base_url.startswith("http")
```

- [ ] **Step 2: Run** — `uv run pytest tests/test_config.py -v` → FAIL (module missing).
- [ ] **Step 3: Implement `config.py`** per the Interfaces block; write `.env.example` with all six `AP_LLM_*` keys set to the defaults, each with a one-line comment.
- [ ] **Step 4: Run** — PASS; ruff clean.
- [ ] **Step 5: Commit (owner)** — `feat: add settings loaded from env`.

---

### Task 3: LLM adapter (`llm.py`) and FakeLLM

**Files:**
- Create: `src/ap_agent/llm.py`, `tests/fakes.py`, `tests/test_llm.py`

**Interfaces:**
- Consumes: `Settings` (Task 2).
- Produces (all in `ap_agent.llm`):
  - `@dataclass(frozen=True) ToolCall(id: str, name: str, arguments: dict | None, raw_arguments: str)`
  - `@dataclass(frozen=True) LLMResponse(content: str | None, tool_calls: list[ToolCall], model: str, input_tokens: int, output_tokens: int, latency_ms: float)`
  - `class LLMError(Exception)` — message is safe to show a user.
  - `class LLMClient(Protocol)`: `def chat(self, messages: list[dict], *, tools: list[dict] | None = None, response_format: dict | None = None) -> LLMResponse`
  - `class OpenAICompatClient` implementing `LLMClient`: `__init__(self, settings: Settings, *, http_client: httpx.Client | None = None)`
  - `def get_llm(settings: Settings | None = None) -> LLMClient` (returns `OpenAICompatClient(settings or get_settings())`)
- Produces (in `tests/fakes.py`): `class FakeLLM` with `__init__(self, responses: list[LLMResponse])`, `chat(...)` returns the next scripted response and appends the call's kwargs to `self.calls: list[dict]`; raises `AssertionError("FakeLLM ran out of responses")` when empty.

- [ ] **Step 1: Write failing tests** — `tests/test_llm.py`. Build the client with `httpx.Client(transport=httpx.MockTransport(handler))` where `handler` returns a canned `/v1/chat/completions` JSON body. Tests:

```python
def test_plain_reply_parsed():            # content "Hello!", usage 12/3 → LLMResponse fields match, latency_ms >= 0
def test_request_has_temperature_0_and_seed():  # handler captures JSON body: body["temperature"] == 0, body["seed"] == 42, body["model"] == settings.llm_model
def test_tool_call_arguments_parsed():    # tool_calls[0].function.arguments '{"po_number": "PO-1001"}' → ToolCall(name="get_purchase_order", arguments={"po_number": "PO-1001"})
def test_bad_tool_json_does_not_crash():  # arguments '{"po_number": PO-1001' → arguments is None, raw_arguments == that string
def test_think_block_stripped():          # content "<think>hmm</think>\n\nHello" → content == "Hello"
def test_missing_usage_gives_zero_tokens():  # no "usage" key → input_tokens == output_tokens == 0
def test_connection_error_becomes_llm_error():  # handler raises httpx.ConnectError → raises LLMError, message contains settings.llm_base_url and "Is Ollama running?"
def test_model_not_found_becomes_llm_error():   # handler returns 404 {"error": {"message": "model 'x' not found"}} → LLMError mentioning "ollama pull" and the model name
def test_fake_llm_returns_scripted_responses(): # FakeLLM([r1, r2]) returns r1 then r2, records calls, third call raises AssertionError
```

Use `llm_max_retries=0` in test settings so error tests don't wait on backoff.

- [ ] **Step 2: Run** — `uv run pytest tests/test_llm.py -v` → FAIL.
- [ ] **Step 3: Implement `llm.py`.**
  - Build `openai.OpenAI(base_url=..., api_key=..., timeout=..., max_retries=..., http_client=http_client)`. Retries/backoff come from the openai client's built-in `max_retries` (retries connection errors, 408/409/429/5xx); don't hand-roll a retry loop.
  - Pass `temperature=0`, `seed=settings.llm_seed`; include `tools` / `response_format` only when not None.
  - Time the call with `time.perf_counter()`.
  - Map `openai.APIConnectionError` and `openai.APITimeoutError` → `LLMError(f"Can't reach the model server at {base_url}. Is Ollama running?")`; `openai.NotFoundError` → `LLMError(f"Model '{model}' not found on the server. Try: ollama pull {model}")`; other `openai.APIError` → `LLMError(f"Model server error: {e}")`. Chain with `from e`.
  - Strip a leading `<think>…</think>` block with `re.sub(r"^\s*<think>.*?</think>\s*", "", content, flags=re.DOTALL)`.
- [ ] **Step 4: Implement `tests/fakes.py`** per the Interfaces block.
- [ ] **Step 5: Run** — all tests PASS; ruff clean.
- [ ] **Step 6: Commit (owner)** — `feat: add OpenAI-compatible LLM adapter with fake for tests`.

---

### Task 4: CLI `ap hello`

**Files:**
- Create: `src/ap_agent/cli.py`, `tests/test_cli.py`

**Interfaces:**
- Consumes: `get_llm`, `LLMError`, `LLMResponse` (Task 3); `get_settings` (Task 2); `FakeLLM` (tests).
- Produces: `app = typer.Typer(no_args_is_help=True)`; command `hello(prompt: str = "Say hello in one short sentence.")`. Prints the reply, then a dim line `model=<m> tokens=<in>/<out> latency=<ms>ms`. On `LLMError`: prints the message to stderr, `raise typer.Exit(1)`. CLI gets its client via module-level `get_llm` so tests can monkeypatch `ap_agent.cli.get_llm`.

- [ ] **Step 1: Write failing tests** — `tests/test_cli.py` using `typer.testing.CliRunner`:

```python
def test_hello_prints_reply_and_stats(monkeypatch):
    fake = FakeLLM([LLMResponse(content="Hi there!", tool_calls=[], model="m", input_tokens=10, output_tokens=4, latency_ms=50.0)])
    monkeypatch.setattr("ap_agent.cli.get_llm", lambda *a, **k: fake)
    result = CliRunner().invoke(app, ["hello"])
    assert result.exit_code == 0
    assert "Hi there!" in result.output
    assert "tokens=10/4" in result.output

def test_hello_sends_user_message(monkeypatch):  # fake.calls[0]["messages"][-1] == {"role": "user", "content": "Say hello in one short sentence."}

def test_hello_server_down_exits_1_without_traceback(monkeypatch):
    # get_llm returns an object whose chat() raises LLMError("Can't reach the model server at http://x. Is Ollama running?")
    # → exit_code == 1, "Is Ollama running?" in output, "Traceback" not in output
```

(If typer's runner separates stderr, construct `CliRunner(mix_stderr=False)` or check `result.stderr`, whichever the installed version supports.)

- [ ] **Step 2: Run** → FAIL. **Step 3: Implement `cli.py`.** **Step 4: Run** → PASS; ruff clean.
- [ ] **Step 5: Manual check (needs Ollama running, model pulled — after Task 5 Step 2):** `uv run ap hello` prints a real reply. With Ollama quit: prints the friendly line, exit 1.
- [ ] **Step 6: Commit (owner)** — `feat: add ap hello command`.

---

### Task 5: Ollama setup and model bake-off

**Files:**
- Create: `scripts/smoke_test.py`
- Modify: `docs/PROJECT_LOG.md` (results table)

**Interfaces:**
- Consumes: `Settings`, `OpenAICompatClient`, `LLMResponse`, `LLMError`.
- Produces: `uv run python scripts/smoke_test.py MODEL [MODEL ...] [--runs 3]` prints a Markdown table: model, chat ok, tool-call ok, structured-output ok (json_schema via `response_format`), avg latency, avg output tokens, and the loaded context length.

- [ ] **Step 1 (owner, system setting):** set `OLLAMA_CONTEXT_LENGTH=16384` as a user env var, then quit and restart Ollama from the tray. Claude gives the command; owner runs it.
- [ ] **Step 2 (owner approves downloads):** `ollama pull` the candidates. Confirm exact tags first with `ollama show` / ollama.com library: `qwen3:14b` (~9 GB), `qwen3.5:9b` (~6–7 GB, if the tag exists), `gpt-oss:20b` (~13–14 GB).
- [ ] **Step 3: Write `scripts/smoke_test.py`.** For each model, `--runs` times (default 3):
  - **chat:** "Reply with exactly the word: pong" → pass if `content.strip().lower().rstrip(".") == "pong"`.
  - **tool call:** one tool `get_purchase_order(po_number: string)`, user "Look up purchase order PO-1001." → pass if exactly one tool call, `name == "get_purchase_order"`, `arguments == {"po_number": "PO-1001"}`.
  - **structured output:** `response_format={"type": "json_schema", "json_schema": {"name": "invoice_summary", "strict": True, "schema": <InvoiceSummary.model_json_schema()>}}` where `InvoiceSummary(vendor: str, total: float)`, input "Invoice from Acme Supplies Ltd. Total due: $1,250.00" → pass if `InvoiceSummary.model_validate_json(content)` succeeds with `vendor` containing "Acme" and `total == 1250.0`.
  - Context length: GET `http://localhost:11434/api/ps` (derive host from `llm_base_url`), read the loaded model's `context_length` if present, else "n/a".
  - Pass counts shown as `k/N`. An `LLMError` counts as a fail and is printed; the script keeps going.
- [ ] **Step 4: Run it** on all pulled models; paste the table into PROJECT_LOG under a "Bake-off (M1)" heading with the date. Pick the default model (best tool-call + structured-output passes, then latency) and set it in `.env.example` and the `Settings` default; note in Decisions. If structured output fails across models, record it: milestone 4 then uses Ollama's native `format` parameter (spec §8).
- [ ] **Step 5: Run `uv run ap hello`** against the chosen model (closes Task 4 Step 5).
- [ ] **Step 6: Commit (owner)** — `feat: add model bake-off smoke test` (+ results in docs).

---

### Task 6: Docs for the milestone

**Files:**
- Modify: `README.md` (Quickstart: install uv + Ollama, set context length, `ollama pull`, `cp .env.example .env`, `uv sync`, `uv run ap hello`, `uv run pytest`), `docs/PROJECT_LOG.md` (M1 done, status, next steps → M2), `docs/LEARNING.md` (append Entry 7: tokens, chat messages/roles, API call anatomy, temperature/seed, local inference and VRAM, uv/lockfiles, src layout, pydantic-settings, Protocols & DI, mocking HTTP, CLI design and exit codes, bake-off results and how to read them; vocabulary; check-yourself questions).

- [ ] **Step 1:** Write the docs. **Step 2:** `uv run pytest` and ruff one last time. **Step 3: Commit (owner)** — `docs: milestone 1 quickstart, log, and learning entry 7`.
