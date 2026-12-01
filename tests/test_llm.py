"""Tests for ap_agent.llm.

The real OpenAICompatClient is tested against a *fake HTTP server*: httpx2.MockTransport
lets us decide what "the server" replies, without any network, GPU, or Ollama.
So these tests exercise our real parsing and error-handling code end to end.
"""

import json

import httpx2
import pytest

from ap_agent.config import Settings
from ap_agent.llm import LLMError, OpenAICompatClient, ToolCall, get_llm
from tests.fakes import FakeLLM, make_response

BASE_URL = "http://testserver/v1"
MODEL = "test-model"
USER_HI = [{"role": "user", "content": "hi"}]


def make_settings(**overrides) -> Settings:
    # max_retries=0 so error tests fail immediately instead of waiting and retrying.
    values = {"llm_base_url": BASE_URL, "llm_model": MODEL, "llm_max_retries": 0}
    return Settings(_env_file=None, **(values | overrides))


def make_client(handler, **overrides) -> OpenAICompatClient:
    """A real OpenAICompatClient whose HTTP requests are answered by `handler`."""
    http_client = httpx2.Client(transport=httpx2.MockTransport(handler))
    return OpenAICompatClient(make_settings(**overrides), http_client=http_client)


def completion_body(message: dict, **extra) -> dict:
    """The JSON an OpenAI-compatible server returns for /chat/completions."""
    return {
        "id": "chatcmpl-1",
        "object": "chat.completion",
        "created": 0,
        "model": MODEL,
        "choices": [{"index": 0, "finish_reason": "stop", "message": message}],
    } | extra


def text_body(content) -> dict:
    return completion_body({"role": "assistant", "content": content})


def tool_body(arguments) -> dict:
    """A reply that calls get_purchase_order with these raw arguments."""
    function = {"name": "get_purchase_order", "arguments": arguments}
    call = {"id": "call_1", "type": "function", "function": function}
    return completion_body({"role": "assistant", "content": None, "tool_calls": [call]})


def reply_with(body: dict, status: int = 200):
    """Make a handler that always replies with `body`."""

    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(status, json=body)

    return handler


def recording_handler(requests: list):
    """Make a handler that saves every request into `requests`, then replies "x"."""

    def handler(request: httpx2.Request) -> httpx2.Response:
        requests.append(request)
        return httpx2.Response(200, json=text_body("x"))

    return handler


# --- What we send ---------------------------------------------------------------------------


def test_request_uses_temperature_0_seed_and_model():
    requests = []
    make_client(recording_handler(requests), llm_seed=7).chat(USER_HI)

    body = json.loads(requests[0].content)
    assert str(requests[0].url) == f"{BASE_URL}/chat/completions"
    assert body["temperature"] == 0
    assert body["seed"] == 7
    assert body["model"] == MODEL
    assert body["messages"] == USER_HI
    assert "tools" not in body  # not sent when not given
    assert "response_format" not in body


def test_tools_and_response_format_are_sent_when_given():
    requests = []
    tools = [{"type": "function", "function": {"name": "f", "parameters": {}}}]
    fmt = {"type": "json_object"}

    make_client(recording_handler(requests)).chat(USER_HI, tools=tools, response_format=fmt)

    body = json.loads(requests[0].content)
    assert body["tools"] == tools
    assert body["response_format"] == fmt


def test_real_api_key_and_timeout_are_used():
    requests = []
    make_client(recording_handler(requests), llm_api_key="sk-1", llm_timeout_s=9).chat(USER_HI)

    assert requests[0].headers["authorization"] == "Bearer sk-1"
    assert requests[0].extensions["timeout"]["read"] == 9


def test_temporary_server_error_is_retried():
    replies = [
        httpx2.Response(500, headers={"retry-after-ms": "1"}),
        httpx2.Response(200, json=text_body("second try worked")),
    ]

    resp = make_client(lambda request: replies.pop(0), llm_max_retries=1).chat(USER_HI)

    assert resp.content == "second try worked"


# --- What we understand from good replies ---------------------------------------------------


def test_plain_reply_is_parsed():
    body = text_body("Hello!") | {"usage": {"prompt_tokens": 12, "completion_tokens": 3}}

    resp = make_client(reply_with(body)).chat(USER_HI)

    assert resp.content == "Hello!"
    assert resp.tool_calls == []
    assert resp.model == MODEL
    assert resp.finish_reason == "stop"
    assert (resp.input_tokens, resp.output_tokens) == (12, 3)
    assert resp.latency_ms > 0


def test_cut_off_reply_is_reported():
    body = text_body("half an ans")
    body["choices"][0]["finish_reason"] = "length"

    assert make_client(reply_with(body)).chat(USER_HI).finish_reason == "length"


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


@pytest.mark.parametrize(
    "broken",
    [
        '{"po_number": PO-1001',  # not JSON
        "",
        "[1, 2]",  # JSON, but not named arguments
        '{"amount": NaN}',  # not a number: dangerous in money code
        '{"amount": ' + "1" * 5000 + "}",  # absurdly long number
        "[" * 200_000,  # absurdly deep nesting
    ],
    ids=["not-json", "empty", "list", "nan", "huge-number", "deep-nesting"],
)
def test_bad_tool_json_does_not_crash(broken):
    resp = make_client(reply_with(tool_body(broken))).chat(USER_HI)

    assert resp.tool_calls[0].arguments is None
    assert resp.tool_calls[0].raw_arguments == broken


@pytest.mark.parametrize(
    ("content", "expected"),
    [
        ("<think>hmm, ok</think>\n\nHello", "Hello"),
        ("<think>line 1\nline 2</think>Hello", "Hello"),
        ("<think>a</think><think>b</think>Hello", "Hello"),
        ("hmm, ok</think>\nHello", "Hello"),  # opening tag missing
        ("<think>hmm, I never finish", ""),  # closing tag missing: there is no answer
        ("No thinking here", "No thinking here"),
    ],
)
def test_thinking_is_removed_from_the_answer(content, expected):
    assert make_client(reply_with(text_body(content))).chat(USER_HI).content == expected


@pytest.mark.parametrize("usage", [None, {}, {"prompt_tokens": None, "completion_tokens": None}])
def test_missing_token_counts_become_zero(usage):
    resp = make_client(reply_with(text_body("hi") | {"usage": usage})).chat(USER_HI)

    assert (resp.input_tokens, resp.output_tokens) == (0, 0)


def test_missing_model_name_falls_back_to_the_one_we_asked_for():
    resp = make_client(reply_with(text_body("hi") | {"model": None})).chat(USER_HI)

    assert resp.model == MODEL


# --- What happens when things go wrong ------------------------------------------------------


def error_from(handler, **overrides) -> str:
    """Call chat(), require an LLMError, and return its message."""
    with pytest.raises(LLMError) as excinfo:
        make_client(handler, **overrides).chat(USER_HI)
    return str(excinfo.value)


def test_connection_error_becomes_friendly_llm_error():
    def handler(request):
        raise httpx2.ConnectError("connection refused", request=request)

    message = error_from(handler)

    assert BASE_URL in message
    assert "Is Ollama running?" in message


def test_timeout_says_how_long_we_waited():
    def handler(request):
        raise httpx2.ReadTimeout("too slow", request=request)

    assert "9" in error_from(handler, llm_timeout_s=9)


def test_not_found_suggests_both_likely_causes():
    body = {"error": {"message": f"model '{MODEL}' not found"}}

    message = error_from(reply_with(body, status=404))

    assert f"ollama pull {MODEL}" in message
    assert "/v1" in message


def test_other_server_errors_become_llm_error():
    body = {"error": {"message": "bad key"}}

    assert "bad key" in error_from(reply_with(body, status=401))


@pytest.mark.parametrize(
    "raw_body",
    [
        "",
        "<html>login page</html>",
        "oops",
        "[]",
        '{"error": "overloaded"}',
        '{"choices": null}',
        '{"choices": []}',
        '{"choices": [{"message": null}]}',
        '{"choices": [{"message": {"content": ["a", "list"]}}]}',
        '{"choices": [{"message": {"tool_calls": [null]}}]}',
        '{"choices": [{"message": {"tool_calls": [{"id": "1", "function": null}]}}]}',
        '{"choices": [{"message": {"tool_calls": [{"id": "1", "type": "custom"}]}}]}',
        b"\xff\xfe not text",
    ],
)
def test_unexpected_reply_becomes_llm_error(raw_body):
    def handler(request):
        headers = {"content-type": "application/json"}
        return httpx2.Response(200, content=raw_body, headers=headers)

    assert "couldn't be understood" in error_from(handler)


# --- get_llm and the fake -------------------------------------------------------------------


def test_get_llm_turns_bad_settings_into_llm_error(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("AP_LLM_TIMEOUT_S", "abc")

    with pytest.raises(LLMError, match="AP_LLM_TIMEOUT_S"):
        get_llm()


def test_fake_llm_returns_scripted_responses_in_order():
    first, second = make_response("one"), make_response("two")
    fake = FakeLLM([first, second])

    assert fake.chat(USER_HI) is first
    assert fake.chat(USER_HI, tools=[{"x": 1}]) is second
    assert fake.calls[1]["tools"] == [{"x": 1}]
    with pytest.raises(AssertionError, match="ran out"):
        fake.chat(USER_HI)


def test_fake_llm_remembers_messages_as_they_were():
    fake = FakeLLM([make_response()])
    messages = [{"role": "user", "content": "first"}]

    fake.chat(messages)
    messages.append({"role": "user", "content": "added later"})

    assert len(fake.calls[0]["messages"]) == 1
