"""The ONLY module that talks to a language model.

Everything else in the app uses the small `LLMClient` interface defined here, never the
`openai` package directly. That gives us two things:
  1. Swapping providers (Ollama -> a hosted API) is a settings change, not a code change.
  2. Tests can pass in a FakeLLM instead of a real model.
"""

import json
import time
from dataclasses import dataclass
from typing import Protocol

import httpx2
import openai
from pydantic import BaseModel, Field, ValidationError

from ap_agent.config import Settings, get_settings

# --- Our own types: the only ones the rest of the app sees ----------------------------------


@dataclass(frozen=True)
class ToolCall:
    """The model asking us to run one of our tools."""

    id: str  # the server's id for this call; we send it back along with the tool's result
    name: str  # which tool, e.g. "get_purchase_order"
    arguments: dict | None  # the arguments, or None if the model wrote unusable JSON
    raw_arguments: str  # exactly what the model wrote, kept for debugging and re-asking


@dataclass(frozen=True)
class LLMResponse:
    """One reply from the model."""

    content: str | None  # the text of the reply; None when the model only called tools
    tool_calls: list[ToolCall]
    model: str
    finish_reason: str | None  # "stop" = finished; "length" = cut off; "tool_calls" = wants tools
    input_tokens: int  # tokens we sent
    output_tokens: int  # tokens the model generated
    latency_ms: float  # how long we waited, including any retries


class LLMError(Exception):
    """Something went wrong talking to the model. The message is safe to show a user."""


class LLMClient(Protocol):
    """Anything with this chat() method can be used as the app's LLM (a real one or a fake)."""

    def chat(
        self,
        messages: list[dict],
        *,
        tools: list[dict] | None = None,
        response_format: dict | None = None,
    ) -> LLMResponse: ...


# --- The shape a server's reply must have ---------------------------------------------------
# A server can send anything, so we check every reply against these classes before using it.


class _Function(BaseModel):
    name: str
    arguments: str | None = None


class _ToolCall(BaseModel):
    id: str
    function: _Function


class _Message(BaseModel):
    content: str | None = None
    tool_calls: list[_ToolCall] | None = None


class _Choice(BaseModel):
    message: _Message
    finish_reason: str | None = None


class _Usage(BaseModel):
    prompt_tokens: int | None = None
    completion_tokens: int | None = None


class _Reply(BaseModel):
    choices: list[_Choice] = Field(min_length=1)
    model: str | None = None
    usage: _Usage | None = None


# --- The real client ------------------------------------------------------------------------


class OpenAICompatClient:
    """An LLMClient for any server that speaks the OpenAI chat format (Ollama does)."""

    def __init__(self, settings: Settings, *, http_client: httpx2.Client | None = None):
        self._settings = settings
        self._client = openai.OpenAI(
            base_url=settings.llm_base_url,
            api_key=settings.llm_api_key.get_secret_value(),
            timeout=settings.llm_timeout_s,
            max_retries=settings.llm_max_retries,  # the library retries for us, with pauses
            http_client=http_client,  # tests pass a fake here; None means the real network
        )

    def chat(
        self,
        messages: list[dict],
        *,
        tools: list[dict] | None = None,
        response_format: dict | None = None,
    ) -> LLMResponse:
        start = time.perf_counter()
        raw_reply = self._send(messages, tools, response_format)
        latency_ms = (time.perf_counter() - start) * 1000
        return self._to_response(raw_reply, latency_ms)

    def _send(self, messages, tools, response_format) -> bytes:
        """Send the request and return the server's reply, unread. Any failure is an LLMError."""
        model, url = self._settings.llm_model, self._settings.llm_base_url

        optional = {}  # only send these when given: some servers reject "tools": null
        if tools is not None:
            optional["tools"] = tools
        if response_format is not None:
            optional["response_format"] = response_format

        try:
            reply = self._client.chat.completions.with_raw_response.create(
                model=model,
                messages=messages,
                temperature=0,  # always pick the most likely next token
                seed=self._settings.llm_seed,
                **optional,
            )
        # The order matters: the most specific error first, the most general last.
        except openai.APITimeoutError as e:
            seconds = self._settings.llm_timeout_s
            raise LLMError(f"The model server didn't answer within {seconds:g} seconds.") from e
        except openai.APIConnectionError as e:
            raise LLMError(f"Can't reach the model server at {url}. Is Ollama running?") from e
        except openai.NotFoundError as e:
            raise LLMError(
                f"The server at {url} answered 'not found' for model '{model}'. "
                f"If the model isn't downloaded, run: ollama pull {model}. "
                f"Otherwise check the URL (it usually ends in /v1). Server said: {e.message}"
            ) from e
        except openai.OpenAIError as e:
            raise LLMError(f"Model server error: {e}") from e
        return reply.content

    def _to_response(self, raw_reply: bytes, latency_ms: float) -> LLMResponse:
        """Check the server's reply and convert it into our own LLMResponse."""
        try:
            reply = _Reply.model_validate_json(raw_reply)
        except ValidationError as e:
            start_of_reply = raw_reply[:200].decode("utf-8", errors="replace")
            raise LLMError(
                f"The server's reply couldn't be understood. It starts with: {start_of_reply!r}"
            ) from e

        choice = reply.choices[0]
        usage = reply.usage or _Usage()
        return LLMResponse(
            content=_without_thinking(choice.message.content),
            tool_calls=[_to_tool_call(tc) for tc in choice.message.tool_calls or []],
            model=reply.model or self._settings.llm_model,
            finish_reason=choice.finish_reason,
            input_tokens=usage.prompt_tokens or 0,
            output_tokens=usage.completion_tokens or 0,
            latency_ms=latency_ms,
        )


# --- Small helpers --------------------------------------------------------------------------


def _without_thinking(content: str | None) -> str | None:
    """Some models write their reasoning first, as <think>...</think>. Keep only the answer."""
    if content is None:
        return None
    if "</think>" in content:
        answer = content.split("</think>")[-1]  # the part after the last closing tag
        return answer.lstrip()
    if content.lstrip().startswith("<think>"):
        return ""  # it never finished thinking, so there is no answer
    return content


def _to_tool_call(tc: _ToolCall) -> ToolCall:
    raw = tc.function.arguments or ""
    return ToolCall(
        id=tc.id,
        name=tc.function.name,
        arguments=_parse_arguments(raw),
        raw_arguments=raw,
    )


def _parse_arguments(raw: str) -> dict | None:
    """Turn the model's JSON text into a dict, or None if it can't be used."""
    try:
        parsed = json.loads(raw, parse_constant=_reject_constant)
    except (ValueError, RecursionError):  # broken JSON, a silly number, or endless nesting
        return None
    if isinstance(parsed, dict):
        return parsed
    return None  # valid JSON such as [1, 2], but not named arguments


def _reject_constant(name: str):
    """json.loads calls this when it meets NaN or Infinity. They have no place in money code."""
    raise ValueError(f"{name} is not allowed")


# --- How the rest of the app gets an LLM ----------------------------------------------------


def get_llm() -> LLMClient:
    """The app's single way to get an LLM. Tests replace this to use a FakeLLM."""
    try:
        settings = get_settings()
    except ValidationError as e:
        problems = [f"AP_{p['loc'][0]}".upper() + f": {p['msg']}" for p in e.errors()]
        raise LLMError("Invalid settings. " + "; ".join(problems)) from None
    return OpenAICompatClient(settings)
