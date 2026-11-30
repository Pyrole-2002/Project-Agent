"""Application settings, loaded from environment variables and an optional `.env` file.

Every value has a safe default that points at a local Ollama server, so the app runs
with no configuration. To use another provider, change `.env` only; no code changes.
"""

from functools import lru_cache

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """All configuration in one typed object. Env var names are the field names, upper-cased,
    with the `AP_` prefix: `llm_model` is read from `AP_LLM_MODEL`."""

    model_config = SettingsConfigDict(
        env_prefix="AP_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",  # unrelated keys in .env are not an error
    )

    llm_base_url: str = Field(
        default="http://localhost:11434/v1",
        description="OpenAI-compatible endpoint. Ollama's is http://localhost:11434/v1.",
    )
    llm_model: str = Field(
        default="qwen3:14b",
        description="Model name as the server knows it (for Ollama: the tag you pulled).",
    )
    llm_api_key: SecretStr = Field(
        default=SecretStr("ollama"),
        description="Ollama ignores it, but the openai client requires a non-empty key.",
    )
    llm_timeout_s: float = Field(default=120.0, gt=0, description="Seconds before giving up.")
    llm_max_retries: int = Field(default=2, ge=0, description="Retries on network errors.")
    llm_seed: int = Field(default=42, description="Fixed seed for repeatable outputs.")


@lru_cache
def get_settings() -> Settings:
    """Load settings once and reuse them (reading .env on every call would be wasteful)."""
    return Settings()
