"""Tests for ap_agent.config: where settings come from and how bad values are handled."""

from pathlib import Path

import pytest
from pydantic import ValidationError

from ap_agent.config import Settings, get_settings

ENV_EXAMPLE = Path(__file__).parent.parent / ".env.example"


def test_defaults_point_at_local_ollama():
    s = Settings(_env_file=None)  # _env_file=None: ignore any .env file on disk

    assert s.llm_base_url == "http://localhost:11434/v1"
    assert s.llm_model == "gpt-oss:20b"
    assert s.llm_api_key.get_secret_value() == "ollama"
    assert s.llm_timeout_s == 120.0
    assert s.llm_max_retries == 2
    assert s.llm_seed == 42


def test_env_vars_override_defaults(monkeypatch):
    monkeypatch.setenv("AP_LLM_MODEL", "some-model")
    monkeypatch.setenv("AP_LLM_TIMEOUT_S", "5")

    s = Settings(_env_file=None)

    assert s.llm_model == "some-model"
    assert s.llm_timeout_s == 5.0  # the string "5" was converted to a float


def test_dotenv_file_is_read(monkeypatch, tmp_path):
    (tmp_path / ".env").write_text("AP_LLM_MODEL=from-dotenv\n")
    monkeypatch.chdir(tmp_path)

    assert get_settings().llm_model == "from-dotenv"


def test_env_var_wins_over_dotenv_file(monkeypatch, tmp_path):
    (tmp_path / ".env").write_text("AP_LLM_MODEL=from-dotenv\n")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("AP_LLM_MODEL", "from-env-var")

    assert get_settings().llm_model == "from-env-var"


def test_api_key_is_hidden_when_printed():
    s = Settings(_env_file=None, llm_api_key="sk-real-secret")

    assert "sk-real-secret" not in repr(s)
    assert "sk-real-secret" not in str(s)


@pytest.mark.parametrize(
    ("field", "bad_value"),
    [
        ("llm_timeout_s", "abc"),
        ("llm_timeout_s", "0"),
        ("llm_max_retries", "-1"),
        ("llm_model", ""),
        ("llm_api_key", ""),
        ("llm_api_key", "key-with-“curly-quote"),
        ("llm_base_url", "localhost:11434/v1"),  # no http://
        ("llm_base_url", "http://"),  # no host
        ("llm_base_url", "http://localhost:abc/v1"),  # port isn't a number
        ("llm_base_url", "http://bob:hunter2@host/v1"),  # password in the URL
    ],
)
def test_bad_values_are_rejected_without_being_shown(field, bad_value):
    with pytest.raises(ValidationError) as excinfo:
        Settings(_env_file=None, **{field: bad_value})

    assert "hunter2" not in str(excinfo.value)
    assert "curly-quote" not in str(excinfo.value)


def test_env_example_lists_every_setting_with_its_default():
    text = ENV_EXAMPLE.read_text(encoding="utf-8")

    for field in Settings.model_fields:
        assert f"AP_{field.upper()}=" in text
    assert Settings(_env_file=ENV_EXAMPLE) == Settings(_env_file=None)
