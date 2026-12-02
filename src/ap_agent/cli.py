"""The `ap` command-line app. Run `uv run ap --help` to see the commands."""

import sys
from enum import StrEnum
from typing import Annotated

import typer

from ap_agent.llm import LLMError, get_llm
from ap_agent.scenarios import load_scenarios


class Split(StrEnum):
    ALL = "all"
    DEV = "dev"
    TEST = "test"


app = typer.Typer(no_args_is_help=True, help="AP Invoice Agent.")


@app.callback()
def main() -> None:
    """AP Invoice Agent: process vendor invoices with an AI agent."""
    # This runs before every command. Having it also keeps `hello` a named subcommand
    # (`ap hello`), so `ap process`, `ap review`, ... can be added later.
    use_utf8_output()


def use_utf8_output() -> None:
    """Models write emoji and special dashes. Windows pipes can't, unless we ask for UTF-8."""
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")


@app.command()
def hello(
    prompt: Annotated[str, typer.Option(help="What to ask the model.")] = (
        "Say hello in one short sentence."
    ),
) -> None:
    """Send one message to the configured model and print its reply. A setup check."""
    try:
        llm = get_llm()
        resp = llm.chat([{"role": "user", "content": prompt}])
    except LLMError as e:
        typer.echo(f"Error: {e}", err=True)  # err=True prints to stderr, the channel for errors
        raise typer.Exit(code=1) from None  # exit code 1 means "failed"

    typer.echo(resp.content or "(no text in reply)")
    stats = (
        f"model={resp.model} tokens={resp.input_tokens}/{resp.output_tokens} "
        f"latency={resp.latency_ms:.0f}ms"
    )
    typer.secho(stats, dim=True)


@app.command()
def scenarios(
    split: Annotated[Split, typer.Option(help="Which scenarios to show.")] = Split.ALL,
) -> None:
    """List the test scenarios and the outcome a correct system should reach for each."""
    rows = [s for s in load_scenarios() if split in (Split.ALL, s.split)]
    typer.echo(f"{'ID':<19} {'SPLIT':<5} {'EXPECTED':<13} REASONS")
    for s in rows:
        reasons = ", ".join(s.expected.reasons) or "-"
        typer.echo(f"{s.id:<19} {s.split:<5} {s.expected.outcome:<13} {reasons}")
    typer.secho(f"\n{len(rows)} scenarios. Details: data/scenarios/<ID>.json", dim=True)
