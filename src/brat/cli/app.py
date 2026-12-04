"""Main Typer CLI application.

Entry point for the BRAT command-line interface.
Provides global flags and middleware for all commands.
"""

from __future__ import annotations

import sys
from datetime import UTC
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console

from ..core import BratConfig, BratError, create_context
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
        str | None,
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
        str | None,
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
        Path | None,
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
        Path | None,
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
    sys.exit(err.exit_code)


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


def _build_cli_commands() -> None:
    """Build Typer commands from the command registry.

    This is the bridge between the command layer (no typer imports)
    and the CLI layer (typer-based).
    """
    from datetime import datetime

    from ..commands.base import run_async
    from ..model.envelope import Envelope, Status, ToolInfo

    def _get_version() -> str:
        try:
            from .. import __version__

            return __version__
        except ImportError:
            return "0.0.0"

    # Create adapter subcommand group
    adapter_app = typer.Typer(name="adapter", help="Manage BLE adapters", no_args_is_help=True)
    app.add_typer(adapter_app)

    # Build adapter.list command
    @adapter_app.command("list")
    def adapter_list_cli() -> None:
        """List available BLE adapters."""
        from ..commands.adapter import AdapterListCommand
        from ..commands.base import EmptyRequest

        cmd = AdapterListCommand()

        with state.output.status("Discovering adapters..."):
            ctx = create_context(
                adapter=state.adapter,
                backend=state.backend,
                replay=state.replay,
                dry_run=state.dry_run,
                allow_modify=state.allow_modify,
                store=False,
            )
            started = datetime.now(UTC)
            outcome = run_async(cmd.run(EmptyRequest(), ctx))
            finished = datetime.now(UTC)

        envelope = Envelope(
            tool=ToolInfo(name="brat", version=_get_version()),
            command=cmd.name,
            run_id=ctx.run_id,
            status=Status(outcome.status),
            data=outcome.data,
            findings=outcome.findings,
            started_at=started,
            finished_at=finished,
        )

        if state.output.is_json:
            state.output.print_envelope(envelope)
            return

        result = outcome.data
        if result is None or result.count == 0:
            state.output.warning("No BLE adapters found")
            state.output.info("Plug in a USB BLE adapter or enable built-in Bluetooth")
            return

        from rich.table import Table

        table = Table(title="BLE Adapters")
        table.add_column("Index", style="cyan")
        table.add_column("Address")
        table.add_column("Bus")
        table.add_column("Stable ID", style="dim")

        for adapter in result.adapters:
            address = adapter.get("address", {})
            addr_str = address.get("value", "-") if address else "-"
            table.add_row(
                adapter.get("index", "-"),
                addr_str,
                adapter.get("bus", "unknown"),
                adapter.get("stable_id", "-"),
            )

        state.output.console.print(table)
        state.output.info(f"\n{result.count} adapter(s) found")

    # Build adapter.show command
    @adapter_app.command("show")
    def adapter_show_cli(
        adapter_id: Annotated[str, typer.Argument(help="Adapter index (hci0) or stable_id")],
    ) -> None:
        """Show details for a specific adapter."""
        from ..commands.adapter import AdapterShowCommand, AdapterShowRequest

        cmd = AdapterShowCommand()

        with state.output.status("Getting adapter info..."):
            ctx = create_context(
                adapter=state.adapter,
                backend=state.backend,
                replay=state.replay,
                dry_run=state.dry_run,
                allow_modify=state.allow_modify,
                store=False,
            )
            outcome = run_async(cmd.run(AdapterShowRequest(adapter_id=adapter_id), ctx))

        if outcome.status == "error":
            state.output.error(f"Adapter not found: {adapter_id}")
            raise typer.Exit(1)

        result = outcome.data
        if result is None or not result.found:
            state.output.error(f"Adapter not found: {adapter_id}")
            raise typer.Exit(1)

        if state.output.is_json:
            state.output.print_json(result.adapter)
            return

        from rich.table import Table

        adapter = result.adapter
        table = Table(title=f"Adapter: {adapter.get('index', '?')}")
        table.add_column("Property", style="cyan")
        table.add_column("Value")

        table.add_row("Index", adapter.get("index", "-"))
        table.add_row("Stable ID", adapter.get("stable_id", "-"))
        addr = adapter.get("address", {})
        table.add_row("Address", addr.get("value", "-") if addr else "-")
        table.add_row("Address Type", addr.get("type", "-") if addr else "-")
        table.add_row("Bus", adapter.get("bus", "unknown"))
        if adapter.get("name"):
            table.add_row("Name", adapter.get("name"))
        if adapter.get("manufacturer"):
            table.add_row("Manufacturer", adapter.get("manufacturer"))

        state.output.console.print(table)

    # Build schema command
    @app.command("schema")
    def schema_cli(
        name: Annotated[
            str | None,
            typer.Argument(help="Schema name (or omit to list available)"),
        ] = None,
    ) -> None:
        """Output JSON schema for a BRAT type."""
        from ..commands.schema import SchemaCommand, SchemaRequest, list_schemas

        if name is None:
            schemas = list_schemas()
            if state.output.is_json:
                state.output.print_json({"schemas": schemas})
            else:
                state.output.info("Available schemas:")
                for s in schemas:
                    state.output.console.print(f"  {s}")
            return

        cmd = SchemaCommand()
        ctx = create_context(
            adapter=state.adapter,
            backend=state.backend,
            replay=state.replay,
            dry_run=state.dry_run,
            allow_modify=state.allow_modify,
            store=False,
        )
        outcome = run_async(cmd.run(SchemaRequest(name=name), ctx))

        if outcome.status == "error":
            state.output.error(outcome.errors[0]["message"])
            if outcome.errors[0].get("hint"):
                state.output.info(outcome.errors[0]["hint"])
            raise typer.Exit(1)

        result = outcome.data
        if result is None:
            state.output.error("No schema returned")
            raise typer.Exit(1)

        import json

        state.output.console.print(json.dumps(result.json_schema, indent=2))


# CLI entry point
def cli() -> None:
    """Main CLI entry point."""
    # Build CLI commands from registry
    _build_cli_commands()

    try:
        app()
    except BratError as e:
        handle_error(e)
    except KeyboardInterrupt:
        state.output.info("\nInterrupted.")
        sys.exit(130)
