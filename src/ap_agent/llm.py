"""The ONLY module that talks to a language model.

Everything else in the app depends on the small `LLMClient` interface defined here, never on
the `openai` package directly. That gives us two things:
  1. Swapping providers (Ollama -> a hosted API) is a config change, not a code change.
  2. Tests can pass in a FakeLLM instead of a real model (dependency injection).
"""

import json
import re
import time
from dataclasses import dataclass
from typing import Protocol

import httpx2
import openai

from ap_agent.config import Settings, get_settings


@dataclass(frozen=True)
class ToolCall:
    """The model asking us to run one of our tools."""

    id: str  # the server's id for this call; we echo it back with the tool's result
    name: str  # which tool, e.g. "get_purchase_order"
    arguments: dict | None  # parsed JSON arguments, or None if the model wrote invalid JSON
    raw_arguments: str  # exactly what the model wrote, kept for debugging and re-asking


@dataclass(frozen=True)
class LLMResponse:
    """One model reply, in our own format (so the rest of the app never sees openai types)."""

    content: str | None  # the text reply; None when the model only called tools
    tool_calls: list[ToolCall]
    model: str
    input_tokens: int  # tokens we sent (the prompt)
    output_tokens: int  # tokens the model generated
    latency_ms: float  # wall-clock time for the call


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


# Some "thinking" models put their reasoning before the answer as <think>...</think>.
_THINK_BLOCK = re.compile(r"^\s*<think>.*?</think>\s*", flags=re.DOTALL)


class OpenAICompatClient:
    """An LLMClient for any server that speaks the OpenAI chat-completions format (Ollama does)."""

    def __init__(self, settings: Settings, *, http_client: httpx2.Client | None = None):
        self._settings = settings
        # The openai client handles retries with exponential backoff for network errors,
        # timeouts, 429 (rate limited) and 5xx (server errors): max_retries controls how many.
        self._client = openai.OpenAI(
            base_url=settings.llm_base_url,
            api_key=settings.llm_api_key.get_secret_value(),
            timeout=settings.llm_timeout_s,
            max_retries=settings.llm_max_retries,
            http_client=http_client,  # tests pass a fake transport here; None = real network
        )

    def chat(
        self,
        messages: list[dict],
        *,
        tools: list[dict] | None = None,
        response_format: dict | None = None,
    ) -> LLMResponse:
        s = self._settings
        # Only send optional fields when given: some servers reject e.g. "tools": null.
        optional: dict = {}
        if tools is not None:
            optional["tools"] = tools
        if response_format is not None:
            optional["response_format"] = response_format

        start = time.perf_counter()
        try:
            completion = self._client.chat.completions.create(
                model=s.llm_model,
                messages=messages,
                temperature=0,  # always pick the most likely token: repeatable, no creativity
                seed=s.llm_seed,
                **optional,
            )
        except (openai.APIConnectionError, openai.APITimeoutError) as e:
            # (APITimeoutError is a subclass of APIConnectionError; listed for readability.)
            raise LLMError(
                f"Can't reach the model server at {s.llm_base_url}. Is Ollama running?"
            ) from e
        except openai.NotFoundError as e:
            raise LLMError(
                f"Model '{s.llm_model}' not found on the server. Try: ollama pull {s.llm_model}"
            ) from e
        except openai.APIError as e:
            raise LLMError(f"Model server error: {e}") from e
        latency_ms = (time.perf_counter() - start) * 1000

        message = completion.choices[0].message
        usage = completion.usage  # some servers omit usage, so it may be None
        return LLMResponse(
            content=_clean_content(message.content),
            tool_calls=[_to_tool_call(tc) for tc in (message.tool_calls or [])],
            model=completion.model,
            input_tokens=usage.prompt_tokens if usage else 0,
            output_tokens=usage.completion_tokens if usage else 0,
            latency_ms=latency_ms,
        )


def _clean_content(content: str | None) -> str | None:
    if content is None:
        return None
    return _THINK_BLOCK.sub("", content)


def _to_tool_call(tc) -> ToolCall:
    raw = tc.function.arguments or ""
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        parsed = None
    if not isinstance(parsed, dict):  # e.g. the model wrote "[1, 2]" or "5": not usable args
        parsed = None
    return ToolCall(id=tc.id, name=tc.function.name, arguments=parsed, raw_arguments=raw)


def get_llm(settings: Settings | None = None) -> LLMClient:
    """The app's single way to get an LLM. Tests replace this to inject a FakeLLM."""
    return OpenAICompatClient(settings or get_settings())
