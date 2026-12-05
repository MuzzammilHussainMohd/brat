"""Legacy CLI commands wired from the registry.

Creates Typer commands that call the registered commands via brat.api.
"""

from __future__ import annotations

import asyncio
from typing import Annotated

import typer

import brat.api as api
from brat.commands.base import EmptyRequest
from brat.core.context import RunContext

from .app import state

# Legacy commands app
legacy_app = typer.Typer(no_args_is_help=True)


@legacy_app.command("doctor")
def doctor_cmd() -> None:
    """Check adapter, BlueZ, and peripheral-mode readiness."""
    ctx = RunContext(dry_run=state.dry_run)
    envelope = asyncio.run(api.run("doctor", EmptyRequest(), ctx))

    if state.output.is_json:
        state.output.print_envelope(envelope)
    else:
        data = envelope.data
        if data:
            state.output.info(f"Verdict: {data.verdict}")
            for check in data.checks:
                status = "OK" if check.get("ok") else "FAIL"
                state.output.console.print(f"  [{status}] {check.get('name')}")


@legacy_app.command("scan")
def scan_cmd(
    timeout: Annotated[float, typer.Option("-t", "--timeout", help="Scan duration")] = 8.0,
    name: Annotated[str | None, typer.Option("--name", help="Filter by name")] = None,
    address: Annotated[str | None, typer.Option("--address", help="Filter by address")] = None,
    min_rssi: Annotated[int | None, typer.Option("--min-rssi", help="Min RSSI")] = None,
    no_profiles: Annotated[bool, typer.Option("--no-profiles", help="Skip fingerprinting")] = False,
) -> None:
    """Passive discovery with profile fingerprinting."""
    from brat.commands.legacy.scan import ScanRequest

    ctx = RunContext(dry_run=state.dry_run)
    req = ScanRequest(
        timeout=timeout,
        name=name,
        address=address,
        min_rssi=min_rssi,
        no_profiles=no_profiles,
        adapter=state.adapter,
    )
    envelope = asyncio.run(api.run("scan", req, ctx))

    if state.output.is_json:
        state.output.print_envelope(envelope)
    else:
        data = envelope.data
        if data:
            state.output.info(f"Found {data.count} device(s)")


@legacy_app.command("profiles-list")
def profiles_list_cmd() -> None:
    """List discoverable profiles."""
    ctx = RunContext()
    envelope = asyncio.run(api.run("profiles.list", EmptyRequest(), ctx))

    if state.output.is_json:
        state.output.print_envelope(envelope)
    else:
        data = envelope.data
        if data:
            state.output.info(f"Found {data.count} profile(s)")
            for p in data.profiles:
                state.output.console.print(f"  {p.get('name', '?')}")


@legacy_app.command("profiles-validate")
def profiles_validate_cmd(
    name: Annotated[str | None, typer.Argument(help="Profile (default: all)")] = None,
) -> None:
    """Check profiles are well formed."""
    from brat.commands.legacy.profiles import ProfilesValidateRequest

    ctx = RunContext()
    req = ProfilesValidateRequest(name=name)
    envelope = asyncio.run(api.run("profiles.validate", req, ctx))

    if state.output.is_json:
        state.output.print_envelope(envelope)
    else:
        data = envelope.data
        if data:
            state.output.info(f"Valid: {len(data.valid)}, Invalid: {len(data.invalid)}")


# Profiles subgroup
profiles_app = typer.Typer(name="profiles", help="Profile management")
profiles_app.command("list")(profiles_list_cmd)
profiles_app.command("validate")(profiles_validate_cmd)


def register_legacy_commands(main_app: typer.Typer) -> None:
    """Register legacy commands with the main app."""
    # Add individual commands from legacy_app
    for cmd in legacy_app.registered_commands:
        main_app.registered_commands.append(cmd)

    # Add profiles subgroup
    main_app.add_typer(profiles_app)
