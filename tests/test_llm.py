"""Tests for ap_agent.llm.

The real OpenAICompatClient is tested against a *fake HTTP server*: httpx2.MockTransport
lets us decide what "the server" replies, without any network, GPU, or Ollama.
So these tests exercise our real parsing and error-handling code end to end.
"""

import json

import httpx2
import pytest

from ap_agent.config import Settings
from ap_agent.llm import LLMError, OpenAICompatClient, ToolCall
from tests.fakes import FakeLLM, make_response

BASE_URL = "http://testserver/v1"
MODEL = "test-model"


def make_settings() -> Settings:
    # max_retries=0 so error tests fail immediately instead of waiting on backoff.
    return Settings(_env_file=None, llm_base_url=BASE_URL, llm_model=MODEL, llm_max_retries=0)


def make_client(handler) -> OpenAICompatClient:
    """A real OpenAICompatClient whose HTTP requests are answered by `handler`."""
    http_client = httpx2.Client(transport=httpx2.MockTransport(handler))
    return OpenAICompatClient(make_settings(), http_client=http_client)


def completion_body(message: dict, usage: dict | None = None) -> dict:
    """The JSON an OpenAI-compatible server returns for /chat/completions."""
    body = {
        "id": "chatcmpl-1",
        "object": "chat.completion",
        "created": 0,
        "model": MODEL,
        "choices": [{"index": 0, "finish_reason": "stop", "message": message}],
    }
    if usage is not None:
        body["usage"] = usage
    return body


def reply_with(body: dict, status: int = 200):
    """Make a handler that always replies with `body`."""

    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(status, json=body)

    return handler


USER_HI = [{"role": "user", "content": "hi"}]


def test_plain_reply_is_parsed():
    body = completion_body(
        {"role": "assistant", "content": "Hello!"},
        usage={"prompt_tokens": 12, "completion_tokens": 3, "total_tokens": 15},
    )
    llm = make_client(reply_with(body))

    resp = llm.chat(USER_HI)

    assert resp.content == "Hello!"
    assert resp.tool_calls == []
    assert resp.model == MODEL
    assert (resp.input_tokens, resp.output_tokens) == (12, 3)
    assert resp.latency_ms >= 0


def test_request_uses_temperature_0_seed_and_model():
    captured = {}

    def handler(request: httpx2.Request) -> httpx2.Response:
        captured["url"] = str(request.url)
        captured["body"] = json.loads(request.content)
        return httpx2.Response(200, json=completion_body({"role": "assistant", "content": "x"}))

    make_client(handler).chat(USER_HI)

    assert captured["url"] == f"{BASE_URL}/chat/completions"
    assert captured["body"]["temperature"] == 0
    assert captured["body"]["seed"] == 42
    assert captured["body"]["model"] == MODEL
    assert captured["body"]["messages"] == USER_HI
    assert "tools" not in captured["body"]  # not sent when not given


def test_tool_call_arguments_are_parsed():
    body = completion_body(
        {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {
                    "id": "call_1",
                    "type": "function",
                    "function": {
                        "name": "get_purchase_order",
                        "arguments": '{"po_number": "PO-1001"}',
                    },
                }
            ],
        }
    )

    resp = make_client(reply_with(body)).chat(USER_HI)

    assert resp.content is None
    assert resp.tool_calls == [
        ToolCall(
            id="call_1",
            name="get_purchase_order",
            arguments={"po_number": "PO-1001"},
            raw_arguments='{"po_number": "PO-1001"}',
        )
    ]


def test_bad_tool_json_does_not_crash():
    broken = '{"po_number": PO-1001'  # missing quotes and closing brace
    body = completion_body(
        {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {
                    "id": "call_1",
                    "type": "function",
                    "function": {"name": "get_purchase_order", "arguments": broken},
                }
            ],
        }
    )

    resp = make_client(reply_with(body)).chat(USER_HI)

    assert resp.tool_calls[0].arguments is None
    assert resp.tool_calls[0].raw_arguments == broken


def test_think_block_is_stripped():
    body = completion_body({"role": "assistant", "content": "<think>hmm, ok</think>\n\nHello"})

    resp = make_client(reply_with(body)).chat(USER_HI)

    assert resp.content == "Hello"


def test_missing_usage_gives_zero_tokens():
    body = completion_body({"role": "assistant", "content": "hi"}, usage=None)

    resp = make_client(reply_with(body)).chat(USER_HI)

    assert (resp.input_tokens, resp.output_tokens) == (0, 0)


def test_connection_error_becomes_friendly_llm_error():
    def handler(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError("connection refused", request=request)

    with pytest.raises(LLMError) as excinfo:
        make_client(handler).chat(USER_HI)

    assert BASE_URL in str(excinfo.value)
    assert "Is Ollama running?" in str(excinfo.value)


def test_model_not_found_becomes_friendly_llm_error():
    body = {"error": {"message": f"model '{MODEL}' not found", "type": "not_found_error"}}

    with pytest.raises(LLMError) as excinfo:
        make_client(reply_with(body, status=404)).chat(USER_HI)

    assert f"ollama pull {MODEL}" in str(excinfo.value)


def test_fake_llm_returns_scripted_responses_in_order():
    first, second = make_response("one"), make_response("two")
    fake = FakeLLM([first, second])

    assert fake.chat(USER_HI) is first
    assert fake.chat(USER_HI, tools=[{"x": 1}]) is second
    assert fake.calls[1]["tools"] == [{"x": 1}]
    with pytest.raises(AssertionError, match="ran out"):
        fake.chat(USER_HI)
