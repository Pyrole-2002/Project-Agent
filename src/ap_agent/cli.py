"""The `ap` command-line app. Run `uv run ap --help` to see the commands."""

import typer

from ap_agent.llm import LLMError, get_llm

app = typer.Typer(no_args_is_help=True, help="AP Invoice Agent.")


@app.callback()
def main() -> None:
    """AP Invoice Agent: process vendor invoices with an AI agent."""
    # Having a callback keeps `hello` a named subcommand (`ap hello`), so more commands
    # (`ap process`, `ap review`, ...) can be added later without changing how it's called.


@app.command()
def hello(
    prompt: str = typer.Option("Say hello in one short sentence.", help="What to ask the model."),
) -> None:
    """Send one message to the configured model and print its reply. A setup check."""
    llm = get_llm()
    try:
        resp = llm.chat([{"role": "user", "content": prompt}])
    except LLMError as e:
        typer.echo(f"Error: {e}", err=True)  # err=True: print to stderr, the channel for errors
        raise typer.Exit(code=1) from None  # exit code 1 = failure; `from None` hides the chain

    typer.echo(resp.content or "(no text in reply)")
    stats = (
        f"model={resp.model} tokens={resp.input_tokens}/{resp.output_tokens} "
        f"latency={resp.latency_ms:.0f}ms"
    )
    typer.secho(stats, dim=True)
