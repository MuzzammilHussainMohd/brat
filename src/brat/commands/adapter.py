"""Adapter management commands.

Commands for listing, configuring, and managing BLE adapters.
"""

from __future__ import annotations

from typing import Annotated, Optional

import typer
from pydantic import BaseModel
from rich.table import Table

from ..cli.app import app, get_state
from ..core import ActionLevel, RunContext, create_context
from ..hw import discover_adapters
from ..model.adapter import AdapterInfo
from .base import command, run_async


class AdapterListResult(BaseModel):
    """Result of adapter list command."""

    adapters: list[dict]
    count: int


@command("adapter list", ActionLevel.OBSERVE)
async def adapter_list_command(ctx: RunContext) -> AdapterListResult:
    """List available BLE adapters."""
    adapters = await discover_adapters()

    return AdapterListResult(
        adapters=[a.model_dump() for a in adapters],
        count=len(adapters),
    )


# Create adapter subcommand group
adapter_app = typer.Typer(
    name="adapter",
    help="Manage BLE adapters",
    no_args_is_help=True,
)
app.add_typer(adapter_app)


@adapter_app.command("list")
def adapter_list_cli(
    ctx: typer.Context,
) -> None:
    """List available BLE adapters.

    Shows all BLE adapters discovered on the system, including
    their stable IDs for configuration.
    """
    state = get_state()

    with state.output.status("Discovering adapters..."):
        run_ctx = create_context(
            adapter=state.adapter,
            backend=state.backend,
            replay=state.replay,
            dry_run=state.dry_run,
            allow_modify=state.allow_modify,
            store=False,
        )
        envelope = run_async(adapter_list_command(run_ctx))

    if state.output.is_json:
        state.output.print_envelope(envelope)
        return

    # Text output
    if envelope.status == "error":
        state.output.error(envelope.error.get("message", "Unknown error"))
        raise typer.Exit(1)

    result = envelope.data
    if result is None:
        state.output.error("No adapter data")
        raise typer.Exit(1)

    if result.count == 0:
        state.output.warning("No BLE adapters found")
        state.output.info("Plug in a USB BLE adapter or enable built-in Bluetooth")
        return

    # Build table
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


@adapter_app.command("show")
def adapter_show_cli(
    ctx: typer.Context,
    adapter_id: Annotated[
        str,
        typer.Argument(help="Adapter index (hci0) or stable_id"),
    ],
) -> None:
    """Show details for a specific adapter."""
    state = get_state()

    with state.output.status("Getting adapter info..."):
        adapters = run_async(discover_adapters())

    # Find matching adapter
    adapter = None
    for a in adapters:
        if a.index == adapter_id or a.stable_id == adapter_id:
            adapter = a
            break

    if adapter is None:
        state.output.error(f"Adapter not found: {adapter_id}")
        raise typer.Exit(1)

    if state.output.is_json:
        state.output.print_json(adapter)
        return

    # Text output
    table = Table(title=f"Adapter: {adapter.index}")
    table.add_column("Property", style="cyan")
    table.add_column("Value")

    table.add_row("Index", adapter.index)
    table.add_row("Stable ID", adapter.stable_id)
    table.add_row("Address", adapter.address.value if adapter.address else "-")
    table.add_row("Address Type", adapter.address.type.value if adapter.address else "-")
    table.add_row("Bus", adapter.bus)
    if adapter.name:
        table.add_row("Name", adapter.name)
    if adapter.manufacturer:
        table.add_row("Manufacturer", adapter.manufacturer)

    state.output.console.print(table)
