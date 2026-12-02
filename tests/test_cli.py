"""Tests for the `ap` command-line app. CliRunner runs commands in-process and captures output."""

import os
import subprocess
import sys
from pathlib import Path

from typer.testing import CliRunner

from ap_agent.cli import app
from ap_agent.llm import LLMError
from tests.fakes import FakeLLM, make_response

runner = CliRunner()
ROOT = Path(__file__).parent.parent


def use_fake_llm(monkeypatch, llm) -> None:
    """Make the CLI use `llm` instead of creating a real client."""
    monkeypatch.setattr("ap_agent.cli.get_llm", lambda *args, **kwargs: llm)


def test_hello_prints_reply_and_stats(monkeypatch):
    fake = FakeLLM(
        [make_response("Hi there!", model="m", input_tokens=10, output_tokens=4, latency_ms=50.0)]
    )
    use_fake_llm(monkeypatch, fake)

    result = runner.invoke(app, ["hello"])

    assert result.exit_code == 0
    assert "Hi there!" in result.output
    assert "model=m" in result.output
    assert "tokens=10/4" in result.output


def test_hello_sends_default_prompt_as_user_message(monkeypatch):
    fake = FakeLLM([make_response("hi")])
    use_fake_llm(monkeypatch, fake)

    runner.invoke(app, ["hello"])

    assert fake.calls[0]["messages"][-1] == {
        "role": "user",
        "content": "Say hello in one short sentence.",
    }


def test_hello_accepts_custom_prompt(monkeypatch):
    fake = FakeLLM([make_response("4")])
    use_fake_llm(monkeypatch, fake)

    runner.invoke(app, ["hello", "--prompt", "What is 2+2?"])

    assert fake.calls[0]["messages"][-1]["content"] == "What is 2+2?"


class BrokenLLM:
    """An LLM whose server is down: every call raises LLMError."""

    def chat(self, messages, **kwargs):
        raise LLMError("Can't reach the model server at http://x/v1. Is Ollama running?")


def test_hello_server_down_exits_1_with_friendly_message(monkeypatch):
    use_fake_llm(monkeypatch, BrokenLLM())

    result = runner.invoke(app, ["hello"])

    assert result.exit_code == 1
    assert "Is Ollama running?" in result.stderr  # errors go to stderr...
    assert result.stdout == ""  # ...and not to stdout
    assert "Traceback" not in result.output
    assert result.exception is None or isinstance(result.exception, SystemExit)


def test_hello_bad_settings_exit_1_with_friendly_message(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)  # a folder with no .env
    monkeypatch.setenv("AP_LLM_TIMEOUT_S", "abc")

    result = runner.invoke(app, ["hello"])

    assert result.exit_code == 1
    assert "AP_LLM_TIMEOUT_S" in result.stderr
    assert "Traceback" not in result.output


def test_hello_can_print_emoji_to_a_windows_pipe():
    # A real subprocess, because the problem only exists with a real (non-UTF-8) output pipe.
    code = (
        "import ap_agent.cli as cli\n"
        "from tests.fakes import FakeLLM, make_response\n"
        "cli.get_llm = lambda: FakeLLM([make_response('hi \\U0001F600')])\n"
        "cli.app(['hello'])\n"
    )
    env = os.environ | {"PYTHONIOENCODING": "cp1252", "PYTHONUTF8": "0"}

    done = subprocess.run([sys.executable, "-c", code], capture_output=True, env=env, cwd=ROOT)

    assert done.returncode == 0, done.stderr
    assert "\U0001f600".encode() in done.stdout


def test_scenarios_lists_all_32_with_their_expected_outcome():
    result = runner.invoke(app, ["scenarios"])

    assert result.exit_code == 0
    rows = [line for line in result.stdout.splitlines() if line[:1].isalpha()]
    assert len(rows) == 32 + 1  # 32 scenarios plus the header row
    assert any(r.startswith("clean-01") and "APPROVED" in r for r in rows)
    assert any(r.startswith("qty-01") and "QTY_EXCEEDS_RECEIVED" in r for r in rows)


def test_scenarios_can_show_only_held_out_cases():
    result = runner.invoke(app, ["scenarios", "--split", "test"])

    rows = [line for line in result.stdout.splitlines() if line[:1].isalpha()]
    assert len(rows) == 11 + 1
    assert all(" test " in r for r in rows[1:])


def test_scenarios_rejects_a_misspelled_split():
    result = runner.invoke(app, ["scenarios", "--split", "tset"])

    assert result.exit_code != 0
    assert "tset" in result.output
