"""Tests for the `ap` command-line app. CliRunner runs commands in-process and captures output."""

from typer.testing import CliRunner

from ap_agent.cli import app
from ap_agent.llm import LLMError
from tests.fakes import FakeLLM, make_response

runner = CliRunner()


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
    assert "Is Ollama running?" in result.output
    assert "Traceback" not in result.output
    assert result.exception is None or isinstance(result.exception, SystemExit)
