"""Test doubles: stand-ins for real components so tests run fast, offline, and repeatably."""

from ap_agent.llm import LLMResponse


class FakeLLM:
    """A scripted LLM. Each call to chat() returns the next response from the list,
    and remembers what it was asked, so tests can check what the code sent to the model.

    It satisfies the LLMClient Protocol just by having a matching chat() method.
    """

    def __init__(self, responses: list[LLMResponse]):
        self._responses = list(responses)  # copy, so we don't mutate the caller's list
        self.calls: list[dict] = []

    def chat(
        self,
        messages: list[dict],
        *,
        tools: list[dict] | None = None,
        response_format: dict | None = None,
    ) -> LLMResponse:
        self.calls.append(
            {"messages": messages, "tools": tools, "response_format": response_format}
        )
        if not self._responses:
            raise AssertionError("FakeLLM ran out of responses")
        return self._responses.pop(0)


def make_response(content: str | None = "ok", **overrides) -> LLMResponse:
    """Build an LLMResponse with sensible defaults; override only the fields a test cares about."""
    fields = {
        "content": content,
        "tool_calls": [],
        "model": "fake-model",
        "input_tokens": 0,
        "output_tokens": 0,
        "latency_ms": 0.0,
    }
    fields.update(overrides)
    return LLMResponse(**fields)
