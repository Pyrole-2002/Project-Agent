"""Tests for ap_agent.config: where settings come from and how secrets are protected."""

from ap_agent.config import Settings


def test_defaults_point_at_local_ollama(monkeypatch):
    # Make sure no real environment variables leak into this test.
    for key in ["AP_LLM_BASE_URL", "AP_LLM_MODEL", "AP_LLM_API_KEY", "AP_LLM_SEED"]:
        monkeypatch.delenv(key, raising=False)

    s = Settings(_env_file=None)  # _env_file=None: ignore any .env file on disk

    assert s.llm_base_url == "http://localhost:11434/v1"
    assert s.llm_api_key.get_secret_value() == "ollama"
    assert s.llm_seed == 42


def test_env_vars_override_defaults(monkeypatch):
    monkeypatch.setenv("AP_LLM_MODEL", "gpt-oss:20b")
    monkeypatch.setenv("AP_LLM_TIMEOUT_S", "5")

    s = Settings(_env_file=None)

    assert s.llm_model == "gpt-oss:20b"
    assert s.llm_timeout_s == 5.0  # the string "5" was converted to a float


def test_api_key_is_hidden_when_printed():
    s = Settings(_env_file=None, llm_api_key="sk-real-secret")

    assert "sk-real-secret" not in repr(s)
    assert "sk-real-secret" not in str(s)


def test_env_example_file_is_valid():
    # .env.example is what new users copy; if it can't be loaded, the quickstart is broken.
    s = Settings(_env_file=".env.example")

    assert s.llm_base_url.startswith("http")
    assert s.llm_max_retries >= 0
