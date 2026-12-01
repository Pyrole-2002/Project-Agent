"""Application settings, loaded from environment variables and an optional `.env` file.

Every value has a safe default that points at a local Ollama server, so the app runs
with no configuration. To use another provider, change `.env` only; no code changes.
"""

from functools import lru_cache
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """All settings in one object. `llm_model` is read from `AP_LLM_MODEL`, and so on."""

    model_config = SettingsConfigDict(
        env_prefix="AP_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",  # other keys in .env are not an error
        hide_input_in_errors=True,  # an error must never print the value: it may be a secret
    )

    llm_base_url: str = Field(
        default="http://localhost:11434/v1",
        description="OpenAI-compatible endpoint. Ollama's is http://localhost:11434/v1.",
    )
    llm_model: str = Field(
        default="gpt-oss:20b",
        min_length=1,
        description="Model name as the server knows it (for Ollama: the tag you pulled).",
    )
    llm_api_key: SecretStr = Field(
        default=SecretStr("ollama"),
        min_length=1,
        description="Ollama ignores it, but the openai client requires a non-empty key.",
    )
    llm_timeout_s: float = Field(default=120.0, gt=0, description="Seconds to wait per attempt.")
    llm_max_retries: int = Field(default=2, ge=0, description="Extra attempts after a failure.")
    llm_seed: int = Field(default=42, description="Fixed seed for repeatable outputs.")

    @field_validator("llm_base_url")
    @classmethod
    def check_url(cls, value: str) -> str:
        parts = urlsplit(value)  # splits a URL into its pieces: scheme, hostname, port, ...
        if parts.scheme not in ("http", "https") or not parts.hostname:
            raise ValueError("must look like http://host/v1 or https://host/v1")
        if parts.username or parts.password:
            raise ValueError("must not contain a password; use AP_LLM_API_KEY instead")
        _ = parts.port  # reading the port raises ValueError if it isn't a valid number
        return value

    @field_validator("llm_api_key")
    @classmethod
    def check_key(cls, value: SecretStr) -> SecretStr:
        if not value.get_secret_value().isascii():
            raise ValueError("contains unusual characters (a curly quote from copy-paste?)")
        return value


@lru_cache
def get_settings() -> Settings:
    """Load settings once and reuse them (reading .env on every call would be wasteful)."""
    return Settings()
