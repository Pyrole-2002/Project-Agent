"""AP Invoice Agent: an AI agent that processes vendor invoices like an accounts-payable team."""

from importlib.metadata import version

# Single source of truth: the version lives only in pyproject.toml.
__version__ = version("ap-agent")
