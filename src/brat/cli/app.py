"""Main Typer CLI application.

Entry point for the BRAT command-line interface.
Provides global flags and middleware for all commands.
"""

from __future__ import annotations

import os
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any, NoReturn

import typer
from rich.console import Console

from ..core import BratConfig, BratError, create_context
from ..core.errors import ExitCode, UsageError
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
        self.verbose: int = 0  # 0=normal, 1=verbose, -1=quiet
        self.debug: bool = False
        self.dry_run: bool = False
        self.adapter: str | None = None
        self.backend: str = "bluez"
        self.replay: Path | None = None
        self.record: Path | None = None
        self.allow_modify: bool = False
        self.output_file: Path | None = None
        self.redact: bool = False  # Redact sensitive data (addresses, names)


state = State()


def version_callback(value: bool) -> None:
    """Print version and exit."""
    if value:
        from .. import __version__

        console = Console()
        console.print(banner_text(__version__))
        raise typer.Exit()


def _detect_format() -> OutputFormat:
    """Auto-detect output format based on TTY."""
    if sys.stdout.isatty():
        return OutputFormat.TEXT
    return OutputFormat.JSON


def _is_plain_requested() -> bool:
    """Check if plain output is requested via NO_COLOR or BRAT_PLAIN."""
    return os.environ.get("NO_COLOR", "") != "" or os.environ.get("BRAT_PLAIN", "") != ""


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
    format_opt: Annotated[
        str | None,
        typer.Option(
            "--format",
            "-f",
            help="Output format: text, json, jsonl (default: text on TTY, json otherwise)",
            envvar="BRAT_FORMAT",
        ),
    ] = None,
    output_file: Annotated[
        Path | None,
        typer.Option(
            "--output",
            "-o",
            help="Write output to file instead of stdout",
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
    redact: Annotated[
        bool,
        typer.Option(
            "--redact",
            help="Redact sensitive data (addresses, device names)",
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
    quiet: Annotated[
        bool,
        typer.Option(
            "--quiet",
            "-q",
            help="Quiet output (errors only)",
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
    record: Annotated[
        Path | None,
        typer.Option(
            "--record",
            help="Record session to file",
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

    # Determine format: explicit > config > auto-detect
    if format_opt:
        try:
            output_format = OutputFormat(format_opt.lower())
        except ValueError:
            raise UsageError(
                code="INVALID_FORMAT",
                message=f"Invalid format: {format_opt}",
                hint="Valid formats: text, json, jsonl",
            ) from None
    elif state.config.output.default_format:
        output_format = OutputFormat(state.config.output.default_format)
    else:
        output_format = _detect_format()

    # Plain mode: CLI flag, env var, or config
    is_plain = plain or _is_plain_requested() or state.config.output.plain

    # Set plain mode in voice module for --plain flag support
    from .voice import set_plain_mode

    set_plain_mode(is_plain)

    # Setup output file if specified
    output_handle: Any = None
    if output_file:
        output_handle = output_file.open("w")
        state.output_file = output_file

    # Setup output
    state.output = Output(format=output_format, plain=is_plain, file=output_handle)

    # Verbosity: -v increases, -q decreases
    if verbose:
        state.verbose = 1
    elif quiet:
        state.verbose = -1
    else:
        state.verbose = 0

    state.debug = debug
    state.dry_run = dry_run
    state.adapter = adapter
    state.allow_modify = allow_modify
    state.record = record
    state.redact = redact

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


def handle_error(err: BratError) -> NoReturn:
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
            sys.exit(ExitCode.USAGE)


def _get_version() -> str:
    """Get BRAT version string."""
    try:
        from .. import __version__

        return __version__
    except ImportError:
        return "0.0.0"


def _build_cli_commands() -> None:
    """Build Typer commands from the command registry.

    This is the bridge between the command layer (no typer imports)
    and the CLI layer (typer-based).
    """
    from ..commands.base import run_async
    from ..model.envelope import Envelope, Status, ToolInfo

    # Create adapter subcommand group
    adapter_app = typer.Typer(name="adapter", help="Manage BLE adapters", no_args_is_help=True)
    app.add_typer(adapter_app)

    # Create runs subcommand group
    runs_app = typer.Typer(name="runs", help="Manage run evidence", no_args_is_help=True)
    app.add_typer(runs_app)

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
        from ..core.errors import TargetError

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

        if outcome.status == "error" or outcome.data is None or not outcome.data.found:
            raise TargetError(
                code="ADAPTER_NOT_FOUND",
                message=f"Adapter not found: {adapter_id}",
                hint="Run: brat adapter list",
            )

        result = outcome.data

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

    # Build adapter.setup command
    @adapter_app.command("setup")
    def adapter_setup_cli(
        adapter_id: Annotated[
            str | None,
            typer.Argument(help="Adapter index (hci0) or stable_id, or omit for all"),
        ] = None,
        force: Annotated[
            bool,
            typer.Option("--force", "-f", help="Force reconfiguration even if already configured"),
        ] = False,
        address: Annotated[
            str | None,
            typer.Option(
                "--address",
                help="Static address to use (XX:XX:XX:XX:XX:XX). Overrides auto-generation.",
            ),
        ] = None,
    ) -> None:
        """Setup adapter(s) for BRAT use.

        Configures adapters that need setup (e.g., Zephyr dongles with zero address).
        This command is idempotent - running it twice produces no changes.

        Uses btmgmt static-addr for address assignment (not raw HCI).
        Default address is deterministic SHA-256 from stable_id. Override with
        --address or config [adapters.<alias>].address.
        """
        from ..hw import discover_adapters, setup_adapter, validate_static_addr
        from ..hw.setup import check_setup_needed

        # Validate --address if provided
        if address:
            valid, err = validate_static_addr(address)
            if not valid:
                state.output.error(f"Invalid address: {err}")
                sys.exit(ExitCode.USAGE)

        with state.output.status("Discovering adapters..."):
            adapters = run_async(discover_adapters())

        if not adapters:
            state.output.error("No adapters found", hint="Plug in a USB BLE adapter")
            sys.exit(ExitCode.ADAPTER)

        # Filter to specific adapter if requested
        if adapter_id:
            adapters = [a for a in adapters if a.index == adapter_id or a.stable_id == adapter_id]
            if not adapters:
                state.output.error(
                    f"Adapter not found: {adapter_id}", hint="Run: brat adapter list"
                )
                sys.exit(ExitCode.TARGET)

        # Check which need setup
        to_setup = []
        for adapter in adapters:
            needs, reason = check_setup_needed(adapter)
            if needs or force:
                to_setup.append((adapter, reason))

        if not to_setup:
            state.output.info("All adapters already configured correctly")
            return

        # Setup each adapter
        results = []
        for adapter, reason in to_setup:
            if not force:
                state.output.info(f"{adapter.index}: {reason}")
            with state.output.status(f"Setting up {adapter.index}..."):
                # Check config for adapter-specific address
                # Config format: [adapters.<stable_id>].address or [adapters.<alias>].address
                cfg_addr = None
                if state.config and hasattr(state.config, "adapters"):
                    adapter_cfg = getattr(state.config.adapters, adapter.stable_id, None)
                    if adapter_cfg and hasattr(adapter_cfg, "address"):
                        cfg_addr = adapter_cfg.address
                # CLI --address overrides config
                static_addr = address or cfg_addr
                result = setup_adapter(adapter, force=force, static_addr=static_addr)
            results.append(result)

            if result.success:
                if result.changed:
                    state.output.info(f"  {result.message}")
                else:
                    state.output.info(f"  {result.message}")
            else:
                state.output.error(f"  Failed: {result.message}")
                for err in result.errors:
                    state.output.error(f"    {err}")

        # Summary
        changed = sum(1 for r in results if r.changed)
        failed = sum(1 for r in results if not r.success)

        if failed:
            state.output.error(f"Setup failed for {failed} adapter(s)")
            sys.exit(ExitCode.ADAPTER)
        elif changed:
            state.output.info(f"Setup complete: {changed} adapter(s) configured")
        else:
            state.output.info("No changes needed")

    # Build schema command
    @app.command("schema")
    def schema_cli(
        name: Annotated[
            str | None,
            typer.Argument(help="Command name for schema (omit to list available)"),
        ] = None,
        models: Annotated[
            bool,
            typer.Option(
                "--models",
                "-m",
                help="Show data model schema instead of command schema",
            ),
        ] = False,
    ) -> None:
        """Output JSON schema for a command or data model.

        Without arguments, lists available commands and models.
        With a command name, outputs Envelope[ResultModel] schema.
        With --models and a model name, outputs the model schema.
        """
        import json

        from ..commands.schema import (
            get_command_schema,
            get_model_schema,
            list_command_schemas,
            list_model_schemas,
        )

        # List mode
        if name is None:
            commands = list_command_schemas()
            model_list = list_model_schemas()
            if state.output.is_json:
                state.output.print_json({"commands": commands, "models": model_list})
            else:
                state.output.info("Commands (use: brat schema <name>):")
                for c in commands:
                    state.output.console.print(f"  {c}")
                state.output.info("\nModels (use: brat schema --models <name>):")
                for m in model_list:
                    state.output.console.print(f"  {m}")
            return

        # Model schema mode
        if models:
            schema = get_model_schema(name)
            if schema is None:
                available = ", ".join(list_model_schemas())
                raise UsageError(
                    code="UNKNOWN_MODEL",
                    message=f"Unknown model: {name}",
                    hint=f"Available models: {available}",
                )
            state.output.console.print(json.dumps(schema, indent=2))
            return

        # Command schema mode (default)
        schema = get_command_schema(name)
        if schema is None:
            available = ", ".join(list_command_schemas())
            raise UsageError(
                code="UNKNOWN_COMMAND",
                message=f"Unknown command: {name}",
                hint=f"Available commands: {available}",
            )
        state.output.console.print(json.dumps(schema, indent=2))

    # Build runs.list command
    @runs_app.command("list")
    def runs_list_cli(
        limit: Annotated[
            int,
            typer.Option("--limit", "-n", help="Maximum runs to show"),
        ] = 20,
    ) -> None:
        """List recent runs."""
        from ..core.evidence import list_runs

        runs = list_runs(limit=limit)

        if state.output.is_json:
            state.output.print_json({"runs": [r.model_dump() for r in runs]})
            return

        if not runs:
            state.output.info("No runs found")
            return

        from rich.table import Table

        table = Table(title="Recent Runs")
        table.add_column("Run ID", style="cyan")
        table.add_column("Command")
        table.add_column("Status")
        table.add_column("Started")

        for run in runs:
            table.add_row(
                run.run_id[:12],
                run.command or "-",
                run.status or "-",
                run.started_at.isoformat() if run.started_at else "-",
            )

        state.output.console.print(table)

    # Build runs.show command
    @runs_app.command("show")
    def runs_show_cli(
        run_id: Annotated[str, typer.Argument(help="Run ID (prefix match allowed)")],
    ) -> None:
        """Show details for a specific run."""
        from ..core.evidence import get_run

        run = get_run(run_id)

        if run is None:
            raise UsageError(
                code="RUN_NOT_FOUND",
                message=f"Run not found: {run_id}",
                hint="Run: brat runs list",
            )

        if state.output.is_json:
            state.output.print_json(run.model_dump())
            return

        state.output.info(f"Run: {run.run_id}")
        state.output.console.print(f"  Command: {run.command or '-'}")
        state.output.console.print(f"  Status: {run.status or '-'}")
        state.output.console.print(
            f"  Started: {run.started_at.isoformat() if run.started_at else '-'}"
        )
        state.output.console.print(f"  Dir: {run.path}")


# CLI entry point
def cli() -> None:
    """Main CLI entry point."""
    # Build CLI commands from registry
    _build_cli_commands()

    # Register all commands from the registry
    from .registry import register_commands

    register_commands(app)

    try:
        app()
    except BratError as e:
        handle_error(e)
    except KeyboardInterrupt:
        state.output.info("\nInterrupted.")
        sys.exit(ExitCode.INTERRUPTED)
