"""Main Typer CLI application.

Entry point for the BRAT command-line interface.
Provides global flags and middleware for all commands.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Annotated, Any, Optional

import typer
from rich.console import Console

from ..core import BratConfig, BratError, ExitCode, create_context
from ..core.safety import RESPONSIBLE_USE_NOTICE, accept_first_use_notice, check_first_use_notice
from .banner import banner_text
from .output import Output, OutputFormat

app = typer.Typer(
    name="brat",
    help="BLE Recon & Attack Toolkit",
    no_args_is_help=True,
    pretty_exceptions_enable=False,
)

# Global state passed to commands via context
class State:
    """Global CLI state."""

    def __init__(self) -> None:
        self.output: Output = Output()
        self.config: BratConfig = BratConfig()
        self.verbose: bool = False
        self.debug: bool = False
        self.dry_run: bool = False
        self.adapter: str | None = None
        self.backend: str = "bluez"
        self.replay: Path | None = None
        self.allow_modify: bool = False


state = State()


def version_callback(value: bool) -> None:
    """Print version and exit."""
    if value:
        from .. import __version__

        console = Console()
        console.print(banner_text(__version__))
        raise typer.Exit()


def _get_format(format_str: str | None) -> OutputFormat:
    """Convert format string to OutputFormat enum."""
    if format_str is None:
        return OutputFormat.TEXT
    try:
        return OutputFormat(format_str.lower())
    except ValueError:
        return OutputFormat.TEXT


@app.callback()
def main(
    ctx: typer.Context,
    version: Annotated[
        bool,
        typer.Option(
            "--version",
            "-V",
            callback=version_callback,
            is_eager=True,
            help="Show version and exit",
        ),
    ] = False,
    format: Annotated[
        Optional[str],
        typer.Option(
            "--format",
            "-f",
            help="Output format: text, json, jsonl",
            envvar="BRAT_FORMAT",
        ),
    ] = None,
    plain: Annotated[
        bool,
        typer.Option(
            "--plain",
            help="Plain output: no colors, no banner, no attitude",
            envvar="BRAT_PLAIN",
        ),
    ] = False,
    verbose: Annotated[
        bool,
        typer.Option(
            "--verbose",
            "-v",
            help="Verbose output",
        ),
    ] = False,
    debug: Annotated[
        bool,
        typer.Option(
            "--debug",
            help="Debug output (very verbose)",
        ),
    ] = False,
    adapter: Annotated[
        Optional[str],
        typer.Option(
            "--adapter",
            "-a",
            help="BLE adapter (hci0, stable_id, or alias)",
        ),
    ] = None,
    backend: Annotated[
        str,
        typer.Option(
            "--backend",
            "-b",
            help="Backend: bluez, replay, virtual",
        ),
    ] = "bluez",
    replay: Annotated[
        Optional[Path],
        typer.Option(
            "--replay",
            help="Replay session file (sets backend to replay)",
        ),
    ] = None,
    dry_run: Annotated[
        bool,
        typer.Option(
            "--dry-run",
            "-n",
            help="Show what would be done without doing it",
        ),
    ] = False,
    allow_modify: Annotated[
        bool,
        typer.Option(
            "--allow-modify",
            help="Allow MODIFY-level actions (impersonate, inject)",
        ),
    ] = False,
    config_file: Annotated[
        Optional[Path],
        typer.Option(
            "--config",
            "-c",
            help="Config file path",
        ),
    ] = None,
) -> None:
    """BLE Recon & Attack Toolkit.

    BRAT helps you understand and test BLE devices. It can scan for devices,
    enumerate their services, and assess their security posture.

    Some commands require --allow-modify and targets in your scope.
    Configure scope in ~/.config/brat/config.toml.
    """
    # Load config
    state.config = BratConfig.load(config_file)

    # Apply config defaults, then CLI overrides
    output_format = _get_format(format or state.config.output.default_format)
    is_plain = plain or state.config.output.plain

    # Setup output
    state.output = Output(format=output_format, plain=is_plain)
    state.verbose = verbose
    state.debug = debug
    state.dry_run = dry_run
    state.adapter = adapter
    state.allow_modify = allow_modify

    # Handle replay shortcut
    if replay:
        state.backend = "replay"
        state.replay = replay
    else:
        state.backend = backend

    # Store state in context for commands
    ctx.obj = state


def get_state() -> State:
    """Get the global CLI state."""
    return state


def handle_error(err: BratError) -> None:
    """Handle a BratError and exit with appropriate code."""
    state.output.error(err.message, err.hint)
    sys.exit(err.exit_code.value)


def require_notice_accepted() -> None:
    """Ensure the responsible use notice has been accepted."""
    if not check_first_use_notice():
        console = Console()
        console.print("\n[yellow]First-time setup required.[/]\n")
        console.print(RESPONSIBLE_USE_NOTICE)
        console.print()

        if typer.confirm("Do you accept these terms?"):
            accept_first_use_notice()
            console.print("[green]Notice accepted.[/]\n")
        else:
            console.print("[red]Notice declined. BRAT cannot run without acceptance.[/]")
            raise typer.Exit(1)


# Import command groups to register them
def register_commands() -> None:
    """Register all command groups with the app."""
    # This will be called after all command modules are defined
    # to avoid circular imports
    pass


# CLI entry point
def cli() -> None:
    """Main CLI entry point."""
    try:
        app()
    except BratError as e:
        handle_error(e)
    except KeyboardInterrupt:
        state.output.info("\nInterrupted.")
        sys.exit(130)
