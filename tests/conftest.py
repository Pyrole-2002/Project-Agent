"""Shared test setup. pytest loads this file automatically before running the tests."""

import os

import pytest

from ap_agent.config import get_settings


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch):
    """Runs before every test: hide this computer's own settings, so results don't depend on them.

    autouse=True means tests get this without asking for it.
    """
    for key in list(os.environ):
        if key.upper().startswith(("AP_", "OPENAI_")):
            monkeypatch.delenv(key)
    get_settings.cache_clear()  # forget settings remembered from an earlier test
