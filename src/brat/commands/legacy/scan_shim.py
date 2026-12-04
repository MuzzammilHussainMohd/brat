"""Shim for legacy scan command.

Wraps the existing scan.py with the new Typer CLI interface.
This allows the scan command to work with both the old argparse
and new Typer entry points during migration.
"""

from __future__ import annotations

from typing import Annotated, Optional

import typer

from ...cli.app import app, get_state


# Create scan command for Typer CLI
@app.command("scan")
def scan_cli(
    ctx: typer.Context,
    timeout: Annotated[
        float,
        typer.Option(
            "--timeout",
            "-t",
            help="Scan duration in seconds",
        ),
    ] = 10.0,
    name: Annotated[
        Optional[str],
        typer.Option(
            "--name",
            "-n",
            help="Filter by device name (substring match)",
        ),
    ] = None,
    address: Annotated[
        Optional[str],
        typer.Option(
            "--address",
            help="Filter by exact address",
        ),
    ] = None,
    no_profiles: Annotated[
        bool,
        typer.Option(
            "--no-profiles",
            help="Skip profile matching",
        ),
    ] = False,
) -> None:
    """Scan for BLE devices.

    Passively listens for BLE advertisements and identifies devices
    using profile matching. This is a shim for the legacy scan command.
    """
    state = get_state()

    # Build args namespace for legacy command
    class Args:
        pass

    args = Args()
    args.timeout = timeout
    args.name = name
    args.address = address
    args.no_profiles = no_profiles
    args.adapter = state.adapter
    args.output = "json" if state.output.is_json else "text"

    # For now, show a message that the legacy command should be used
    if state.output.is_json:
        import json

        state.output.console.print(
            json.dumps(
                {
                    "status": "not_migrated",
                    "message": "scan command not yet fully migrated",
                    "hint": "Use 'python -m brat scan' for the legacy command",
                }
            )
        )
    else:
        state.output.info(
            "The scan command is not yet fully migrated to the new CLI.\n"
            "Use 'python -m brat scan' for the legacy command."
        )

    # TODO: Integrate with legacy scan.execute() once async context is set up
    # from ..scan import execute
    # run_async(execute(args, console))
