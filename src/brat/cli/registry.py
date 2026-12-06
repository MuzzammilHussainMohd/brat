"""CLI commands generated from the command registry.

SPEC-00 §5.1: Adding a command must not require editing cli/app.py.
All registered commands are automatically available via brat.api.run().
Typer commands here call through the registry for consistent behavior.
"""

from __future__ import annotations

import asyncio
import sys
from typing import TYPE_CHECKING, Annotated, Any

import typer

import brat.api as api
from brat.commands.base import EmptyRequest
from brat.core.context import RunContext
from brat.core.errors import ExitCode

from .app import state

if TYPE_CHECKING:
    from brat.model.envelope import Envelope

# Legacy commands that bypass RadioBackend and use bleak directly
# Note: scan moved to SPEC-01 and uses ScanEngine with RadioBackend
_LEGACY_HARDWARE_COMMANDS = frozenset(
    {"enum", "posture", "clone", "impersonate", "inject", "drive"}
)


def _check_legacy_backend(command_name: str) -> None:
    """Check if virtual backend is requested for a legacy command.

    Legacy commands use bleak directly and cannot use --backend virtual.
    Raises SystemExit(3) with BACKEND_UNSUPPORTED if virtual is requested.
    """
    if state.backend == "virtual" and command_name in _LEGACY_HARDWARE_COMMANDS:
        state.output.error(
            f"Command '{command_name}' doesn't support the virtual backend yet",
            hint="Legacy commands use bleak directly. Virtual backend works for rebuilt commands (adapter.*).",
        )
        sys.exit(ExitCode.ADAPTER)  # exit 3 = BACKEND_UNSUPPORTED


def _run_command(name: str, request: Any) -> Envelope[Any]:
    """Execute a command through the registry and return envelope."""
    ctx = RunContext(
        dry_run=state.dry_run,
        allow_modify=state.allow_modify,
        backend_type=state.backend or "bluez",
        adapter_id=state.adapter,
    )
    return asyncio.run(api.run(name, request, ctx))


def _redact_scan_result(data: Any) -> Any:
    """Redact sensitive data from ScanResult if --redact is set."""
    from .scan_table import redact_address, redact_name

    if not state.redact:
        return data
    if not hasattr(data, "devices"):
        return data

    new_devices = []
    for device in data.devices:
        updates: dict[str, Any] = {}
        if hasattr(device, "address") and hasattr(device.address, "value"):
            new_addr = device.address.model_copy(
                update={"value": redact_address(device.address.value)}
            )
            updates["address"] = new_addr
        if hasattr(device, "name") and device.name:
            updates["name"] = redact_name(device.name)
        if hasattr(device, "names") and device.names:
            updates["names"] = [redact_name(n) or n for n in device.names]
        new_devices.append(device.model_copy(update=updates))

    return data.model_copy(update={"devices": new_devices})


def _output_envelope(envelope: Envelope[Any], text_summary: str | None = None) -> None:
    """Output an envelope in the appropriate format."""
    if state.output.is_json:
        # Apply redaction to scan results
        if envelope.command == "scan" and envelope.data:
            # Set salt for address redaction (run_id makes hashes unlinkable)
            from .scan_table import set_redact_salt

            set_redact_salt(envelope.run_id)
            envelope = envelope.model_copy(update={"data": _redact_scan_result(envelope.data)})
        # Use direct print to bypass Rich
        json_str = envelope.model_dump_json(indent=2, by_alias=True)
        print(json_str)
    elif text_summary:
        state.output.info(text_summary)


def _run_scan_streaming(req: Any, no_live: bool = False) -> None:
    """Run scan in JSONL streaming mode per SPEC-01 §4.6.

    Emits events:
    - scan.started: when scan begins
    - device.new: when new device first seen
    - device.update: when existing device updates (throttled ≤1/s per device)
    - device.medical: when device tagged as medical
    - device.match: when profile matched
    - scan.stats: every 5s (on its own timer)
    - result: final envelope
    """
    asyncio.run(_run_scan_streaming_async(req, no_live=no_live))


def _run_scan_text(req: Any, no_live: bool = False) -> None:
    """Run scan in text mode with table rendering."""
    asyncio.run(_run_scan_text_async(req, no_live=no_live))


async def _run_scan_text_async(req: Any, no_live: bool = False) -> None:
    """Async implementation of text mode scan."""
    from ulid import ULID

    from ..commands.scan_cmd import ScanCommand
    from ..core.context import RunContext
    from ..core.profile import load_all_profiles
    from ..model.scan import ScanFilters
    from ..scan.engine import ScanEngine
    from .scan_table import ScanTableRenderer, set_redact_salt

    # Set redact salt (run_id makes address hashes unlinkable across runs)
    set_redact_salt(str(ULID()))

    # Build filters
    addresses: list[str] = []
    if req.addresses:
        addresses = req.addresses
    elif req.address:
        addresses = [req.address]

    filters = ScanFilters(
        name=req.name,
        name_re=req.name_re,
        addresses=addresses,
        min_rssi=req.min_rssi,
        service_uuids=req.service_uuids or [],
        medical=req.medical,
        matched=req.matched,
        profile=req.profile,
    )

    profiles = [] if req.no_profiles else load_all_profiles()

    # Get backend
    cmd = ScanCommand()
    ctx = RunContext(
        backend_type=state.backend or "bluez",
        adapter_id=state.adapter,
    )
    backend = await cmd._get_backend(req.adapter, ctx)

    engine = ScanEngine(
        backend=backend,
        filters=filters,
        profiles=profiles,
        duration=req.timeout,
        until_found=req.until_found,
        count=req.count,
    )
    engine._include_cached = req.include_cached

    # Create table renderer
    renderer = ScanTableRenderer(
        console=state.output.console,
        redact=state.redact,
        no_live=no_live,
        backend_type=state.backend or "bluez",
    )

    seen_devices: set[str] = set()

    def on_device(device: Any) -> None:
        addr = device.address.value
        is_new = addr not in seen_devices
        if is_new:
            seen_devices.add(addr)
        renderer.update(device, is_new=is_new)

    # Start live table
    renderer.start_live()

    try:
        result = await engine.run(active=True, on_device=on_device)
    finally:
        renderer.stop_live()
        await backend.close()

    # Print final results (table handles plain mode internally)
    renderer.print_final(result)


async def _run_scan_streaming_async(req: Any, no_live: bool = False) -> None:
    """Async implementation of streaming scan."""
    import time
    from datetime import UTC, datetime

    from ulid import ULID

    from ..commands.scan_cmd import ScanCommand
    from ..core.context import RunContext
    from ..core.profile import load_all_profiles
    from ..model.envelope import Envelope, Status, StreamEvent, make_tool_info
    from ..model.finding import Confidence, Finding, Severity
    from ..model.scan import ScanFilters
    from ..scan.engine import ScanEngine

    run_id = str(ULID())
    started_at = datetime.now(UTC)

    # Emit scan.started
    state.output.print_event(
        StreamEvent(
            run_id=run_id,
            type="scan.started",
            data={
                "mode": "active",
                "duration": req.timeout,
                "filters": {
                    "name": req.name,
                    "name_re": req.name_re,
                    "address": req.address,
                    "min_rssi": req.min_rssi,
                    "medical": req.medical,
                    "matched": req.matched,
                    "profile": req.profile,
                },
            },
        )
    )

    # Build filters
    addresses: list[str] = []
    if req.addresses:
        addresses = req.addresses
    elif req.address:
        addresses = [req.address]

    filters = ScanFilters(
        name=req.name,
        name_re=req.name_re,
        addresses=addresses,
        min_rssi=req.min_rssi,
        service_uuids=req.service_uuids or [],
        medical=req.medical,
        matched=req.matched,
        profile=req.profile,
    )

    profiles = [] if req.no_profiles else load_all_profiles()

    # Get backend using CLI state for backend type
    cmd = ScanCommand()
    ctx = RunContext(
        backend_type=state.backend or "bluez",
        adapter_id=state.adapter,
    )
    backend = await cmd._get_backend(req.adapter, ctx)

    engine = ScanEngine(
        backend=backend,
        filters=filters,
        profiles=profiles,
        duration=req.timeout,
        until_found=req.until_found,
        count=req.count,
    )
    engine._include_cached = req.include_cached

    # Track devices and throttle state
    seen_devices: set[str] = set()
    last_update_time: dict[str, float] = {}
    devices_found = 0
    medical_found = 0
    matched_found = 0
    scan_running = True
    scan_start_time = time.monotonic()

    def on_device(device: Any) -> None:
        nonlocal devices_found, medical_found, matched_found
        addr = device.address.value
        now = time.monotonic()

        # Check if new device
        if addr not in seen_devices:
            seen_devices.add(addr)
            devices_found += 1

            # Emit device.new
            state.output.print_event(
                StreamEvent(
                    run_id=run_id,
                    type="device.new",
                    data={
                        "address": addr,
                        "address_type": device.address.type.value
                        if hasattr(device.address.type, "value")
                        else str(device.address.type),
                        "name": device.name,
                        "rssi": device.rssi.last if device.rssi else None,
                    },
                )
            )

            # Check if medical
            if device.medical and device.medical.confidence == "high":
                medical_found += 1
                state.output.print_event(
                    StreamEvent(
                        run_id=run_id,
                        type="device.medical",
                        data={
                            "address": addr,
                            "confidence": device.medical.confidence,
                            "reasons": [r.detail for r in device.medical.reasons],
                        },
                    )
                )

            # Check if profile matched
            if device.matches:
                matched_found += 1
                for match in device.matches:
                    state.output.print_event(
                        StreamEvent(
                            run_id=run_id,
                            type="device.match",
                            data={
                                "address": addr,
                                "profile": match.profile,
                                "score": match.score,
                                "reasons": match.reasons,
                            },
                        )
                    )
        else:
            # Throttle updates to ≤1/s per device
            last_time = last_update_time.get(addr, 0)
            if now - last_time >= 1.0:
                last_update_time[addr] = now
                state.output.print_event(
                    StreamEvent(
                        run_id=run_id,
                        type="device.update",
                        data={
                            "address": addr,
                            "rssi": device.rssi.last if device.rssi else None,
                            "updates": device.updates,
                        },
                    )
                )

    async def stats_timer() -> None:
        """Background task to emit scan.stats every 5s."""
        nonlocal scan_running
        while scan_running:
            await asyncio.sleep(5.0)
            if not scan_running:
                break
            now = time.monotonic()
            state.output.print_event(
                StreamEvent(
                    run_id=run_id,
                    type="scan.stats",
                    data={
                        "elapsed_s": round(now - scan_start_time, 2),
                        "devices": devices_found,
                        "medical": medical_found,
                        "matched": matched_found,
                    },
                )
            )

    # Start stats timer as background task
    stats_task = asyncio.create_task(stats_timer())

    # Run the scan
    try:
        result = await engine.run(active=True, on_device=on_device)
    finally:
        scan_running = False
        stats_task.cancel()
        try:
            await stats_task
        except asyncio.CancelledError:
            pass
        await backend.close()

    # Build findings
    findings: list[Finding] = []
    for device in result.devices:
        if device.medical and device.medical.confidence == "high":
            findings.append(
                Finding(
                    id="BRAT-SCAN-MEDICAL",
                    title=f"Medical device detected: {device.name or device.address.value}",
                    severity=Severity.INFO,
                    confidence=Confidence.INFERRED,
                    target=device.address.value,
                    detail=f"Device tagged as medical with {device.medical.confidence} confidence.",
                )
            )

    # Build final envelope
    envelope = Envelope(
        command="scan",
        run_id=run_id,
        started_at=started_at,
        finished_at=datetime.now(UTC),
        status=Status.OK,
        adapter=req.adapter,
        data=result,
        findings=findings,
        tool=make_tool_info(),
    )

    # Emit result event (final)
    state.output.print_event(
        StreamEvent(
            run_id=run_id,
            type="result",
            data=envelope.model_dump(by_alias=True),
        )
    )


# =============================================================================
# Top-level commands
# =============================================================================


def doctor_cmd() -> None:
    """Check environment, adapters, tier, and command readiness.

    Outputs per SPEC-00 §7.4:
    - Environment: kernel, BlueZ, Python, bleak/bumble/bless versions
    - Adapters: list with relay capability checks
    - Problems: §7.2 codes + hints
    - Tier: 0/1/2 based on hardware
    - Ready-for: commands with blocked items showing uv sync hint
    - Per-adapter relay checks with sources
    """
    from datetime import UTC, datetime
    from uuid import uuid4

    from ..commands.doctor import run_checks
    from ..hw import assess_tier, discover_adapters
    from .voice import (
        ACCENT,
        DIM,
        DOCTOR_ALL_GOOD,
        DOCTOR_NO_ADAPTERS,
        DOCTOR_PROBLEMS,
        ERROR,
        SUCCESS,
        WARNING,
        banner_text,
        should_show_attitude,
        should_show_banner,
    )

    started = datetime.now(UTC)

    # Run the full doctor checks
    checks, dbus_adapters = asyncio.run(run_checks())

    # Also get our adapter info and tier
    adapters = asyncio.run(discover_adapters())
    tier_info = assess_tier(adapters)

    # Build environment info
    import platform
    import sys as _sys

    from .. import __version__

    env_info = {
        "kernel": f"{platform.system()} {platform.release()}",
        "python": _sys.version.split()[0],
    }

    # Get library versions
    try:
        from importlib.metadata import version

        env_info["bleak"] = version("bleak")
    except Exception:
        env_info["bleak"] = "not installed"

    try:
        from importlib.metadata import version

        env_info["bumble"] = version("bumble")
    except Exception:
        env_info["bumble"] = "not installed"

    try:
        from importlib.metadata import version

        env_info["bless"] = version("bless")
    except Exception:
        env_info["bless"] = "not installed"

    # Get BlueZ version
    for c in checks:
        if c.name == "bluez" and c.ok:
            env_info["bluez"] = c.detail

    # Map check names to §7.2 problem codes
    CODE_MAP = {
        "adapter": "NO_ADAPTER",
        "bluetoothd": "BLUETOOTHD_DOWN",
        "rfkill": "ADAPTER_BLOCKED",
        "adapter-address": "ZERO_PUBLIC_ADDRESS",
        "bless": "BLESS_UNAVAILABLE",
    }

    # Build problems list per §7.2
    problems = []
    seen_codes: set[str] = set()
    for c in checks:
        if not c.ok and not c.warn:
            code = CODE_MAP.get(c.name, c.name.upper().replace("-", "_"))
            # Skip "privileges" - not being root is not a problem
            if c.name == "privileges":
                continue
            # Skip duplicate adapter when bluetoothd is down
            if code == "NO_ADAPTER" and "BLUETOOTHD_DOWN" in seen_codes:
                continue
            seen_codes.add(code)
            problems.append({"code": code, "message": c.detail, "hint": c.fix})

    # Build ready-for list from tier assessment
    ready_for = []
    for cmd_ready in tier_info.ready_for:
        ready_for.append(
            {
                "command": cmd_ready.command,
                "ready": cmd_ready.ready,
                "blocked_by": cmd_ready.blocked_by,
            }
        )

    # Build relay checks for JSON output
    relay_checks_data: list[dict[str, str | int | bool | None]] = []
    for rc in tier_info.relay_checks:
        relay_checks_data.append(
            {
                "name": rc.name,
                "value": rc.value,
                "source": rc.source,
                "supports_relay": rc.supports_relay,
            }
        )

    finished = datetime.now(UTC)

    # Build data payload as dict for JSON serialization
    data_dict = {
        "environment": env_info,
        "adapters": [a.model_dump() for a in adapters],
        "problems": problems,
        "tier": tier_info.tier.value,
        "ready_for": ready_for,
        "relay_checks": relay_checks_data,
        "single_adapter_relay": tier_info.single_adapter_relay,
    }

    # JSON output - use Envelope structure
    if state.output.is_json:
        import json

        envelope_dict: dict[str, Any] = {
            "schema": "brat.result/1",
            "tool": {"name": "brat", "version": __version__},
            "command": "doctor",
            "run_id": str(uuid4()),
            "started_at": started.isoformat(),
            "finished_at": finished.isoformat(),
            "status": "ok" if not problems else "partial",
            "adapter": None,
            "data": data_dict,
            "findings": [],
            "warnings": [],
            "errors": [],
        }
        state.output.console.print(json.dumps(envelope_dict, indent=2, default=str))
        return

    # Text output
    console = state.output.console
    plain = state.output.plain

    # Banner (only on TTY for doctor)
    if should_show_banner():
        from .. import __version__

        console.print(banner_text(__version__))
        console.print()

    # Environment section
    console.print(f"[{ACCENT}]ENVIRONMENT[/{ACCENT}]" if not plain else "ENVIRONMENT")
    console.print(f"  Kernel:  {env_info['kernel']}")
    console.print(f"  Python:  {env_info['python']}")
    console.print(f"  BlueZ:   {env_info.get('bluez', 'unknown')}")
    console.print(f"  bleak:   {env_info['bleak']}")
    console.print(f"  bumble:  {env_info['bumble']}")
    bless_status = env_info["bless"]
    if bless_status == "not installed":
        console.print(
            f"  bless:   [{DIM}]{bless_status}[/{DIM}]"
            if not plain
            else f"  bless:   {bless_status} (info: run uv sync --extra peripheral)"
        )
    else:
        console.print(f"  bless:   {bless_status}")
    console.print()

    # Adapters section
    console.print(f"[{ACCENT}]ADAPTERS[/{ACCENT}]" if not plain else "ADAPTERS")
    if not adapters:
        attitude = f" [{DIM}]{DOCTOR_NO_ADAPTERS}[/{DIM}]" if should_show_attitude() else ""
        console.print(
            f"  [{WARNING}]No adapters found[/{WARNING}]{attitude}"
            if not plain
            else "  No adapters found. Plug in a BLE adapter, then run: brat adapter list"
        )
    else:
        for a in adapters:
            addr = a.address.value if a.address else "none"
            powered = f"[{SUCCESS}]on[/{SUCCESS}]" if a.powered else f"[{DIM}]off[/{DIM}]"
            if plain:
                powered = "on" if a.powered else "off"
            console.print(
                f"  {a.index}: {addr} ({a.bus}) powered={powered} stable_id={a.stable_id}"
            )
    console.print()

    # Problems section
    console.print(f"[{ACCENT}]PROBLEMS[/{ACCENT}]" if not plain else "PROBLEMS")
    if not problems:
        console.print(f"  [{SUCCESS}]None[/{SUCCESS}]" if not plain else "  None")
    else:
        for p in problems:
            console.print(
                f"  [{ERROR}]{p['code']}[/{ERROR}]: {p['message']}"
                if not plain
                else f"  {p['code']}: {p['message']}"
            )
            if p["hint"]:
                console.print(
                    f"    [{DIM}]hint:[/{DIM}] {p['hint']}"
                    if not plain
                    else f"    hint: {p['hint']}"
                )
    console.print()

    # Tier section
    tier_val = tier_info.tier.value
    console.print(f"[{ACCENT}]TIER[/{ACCENT}]" if not plain else "TIER")
    tier_color = SUCCESS if tier_val >= 1 else WARNING
    console.print(
        f"  [{tier_color}]Tier {tier_val}[/{tier_color}]" if not plain else f"  Tier {tier_val}"
    )
    if tier_info.issues:
        for issue in tier_info.issues:
            console.print(f"    [{DIM}]{issue}[/{DIM}]" if not plain else f"    {issue}")
    console.print()

    # Ready-for section
    console.print(f"[{ACCENT}]READY FOR[/{ACCENT}]" if not plain else "READY FOR")
    for rf in ready_for:
        if rf["ready"]:
            console.print(
                f"  [{SUCCESS}]ready[/{SUCCESS}]   {rf['command']}"
                if not plain
                else f"  ready   {rf['command']}"
            )
        else:
            blocked = rf["blocked_by"] or "unknown"
            console.print(
                f"  [{WARNING}]blocked[/{WARNING}] {rf['command']} [{DIM}]({blocked})[/{DIM}]"
                if not plain
                else f"  blocked {rf['command']} ({blocked})"
            )
    console.print()

    # Relay checks section
    console.print(f"[{ACCENT}]RELAY CHECKS[/{ACCENT}]" if not plain else "RELAY CHECKS")
    console.print(f"  Single-adapter relay: {tier_info.single_adapter_relay}")
    if tier_info.relay_reason:
        console.print(
            f"    [{DIM}]{tier_info.relay_reason}[/{DIM}]"
            if not plain
            else f"    {tier_info.relay_reason}"
        )
    for rcheck in relay_checks_data[:4]:  # Show first 4 checks
        val_str = str(rcheck["value"]) if rcheck["value"] is not None else "unknown"
        console.print(f"    {rcheck['name']}: {val_str}")
        console.print(
            f"      [{DIM}]source: {rcheck['source']}[/{DIM}]"
            if not plain
            else f"      source: {rcheck['source']}"
        )
    console.print()

    # Summary with attitude
    all_good = not problems and tier_val >= 1
    if should_show_attitude():
        if all_good:
            console.print(f"[{SUCCESS}]{DOCTOR_ALL_GOOD}[/{SUCCESS}]")
        else:
            console.print(f"[{WARNING}]{DOCTOR_PROBLEMS}[/{WARNING}]")


def scan_cmd(
    duration: Annotated[
        float, typer.Option("-d", "--duration", help="Scan duration in seconds")
    ] = 10.0,
    timeout: Annotated[
        float | None, typer.Option("-t", hidden=True, help="(alias for --duration)")
    ] = None,
    name: Annotated[str | None, typer.Option("--name", help="Filter by name")] = None,
    name_re: Annotated[str | None, typer.Option("--name-re", help="Filter by name regex")] = None,
    address: Annotated[str | None, typer.Option("--address", help="Filter by address")] = None,
    min_rssi: Annotated[int | None, typer.Option("--min-rssi", help="Min RSSI")] = None,
    medical: Annotated[bool, typer.Option("--medical", help="Only medical devices")] = False,
    matched: Annotated[bool, typer.Option("--matched", help="Only profile-matched")] = False,
    profile: Annotated[str | None, typer.Option("--profile", help="Filter to profile")] = None,
    no_profiles: Annotated[bool, typer.Option("--no-profiles", help="Skip fingerprinting")] = False,
    until_found: Annotated[
        str | None, typer.Option("--until-found", help="Stop on address")
    ] = None,
    count: Annotated[int | None, typer.Option("--count", help="Stop after N devices")] = None,
    include_cached: Annotated[bool, typer.Option("--include-cached", help="Show cached")] = False,
    no_live: Annotated[bool, typer.Option("--no-live", help="Disable live table updates")] = False,
    # Global options also accepted after command for convenience
    format_opt: Annotated[
        str | None,
        typer.Option("--format", "-f", help="Output format: text, json, jsonl"),
    ] = None,
    backend: Annotated[
        str | None,
        typer.Option("--backend", "-b", help="Backend: bluez, replay, virtual"),
    ] = None,
    plain: Annotated[
        bool,
        typer.Option("--plain", help="Plain output: no colors, no attitude"),
    ] = False,
    adapter: Annotated[
        str | None,
        typer.Option("--adapter", "-a", help="BLE adapter (hci0, stable_id, or alias)"),
    ] = None,
    verbose: Annotated[
        bool,
        typer.Option("--verbose", "-v", help="Verbose output"),
    ] = False,
    quiet: Annotated[
        bool,
        typer.Option("--quiet", "-q", help="Quiet output"),
    ] = False,
    output_file: Annotated[
        str | None,
        typer.Option("--output", "-o", help="Write output to file"),
    ] = None,
    redact: Annotated[
        bool,
        typer.Option("--redact", help="Redact sensitive data"),
    ] = False,
) -> None:
    """Passive discovery with profile fingerprinting (SPEC-01)."""
    from pathlib import Path

    from brat.commands.scan_cmd import ScanRequest

    from .output import Output, OutputFormat
    from .voice import set_plain_mode

    # Apply local overrides to global state (global options after command)
    if backend:
        state.backend = backend
    if adapter:
        state.adapter = adapter
    if plain:
        state.output = Output(format=state.output.format, plain=True)
        set_plain_mode(True)
    if redact:
        state.redact = True
    if verbose:
        state.verbose = 1
    if quiet:
        state.verbose = -1
    if output_file:
        state.output_file = Path(output_file)
    if format_opt:
        try:
            fmt = OutputFormat(format_opt.lower())
            state.output = Output(format=fmt, plain=state.output.plain)
        except ValueError:
            pass

    # -t is hidden alias for -d/--duration
    scan_duration = timeout if timeout is not None else duration

    req = ScanRequest(
        timeout=scan_duration,
        name=name,
        name_re=name_re,
        address=address,
        min_rssi=min_rssi,
        medical=medical,
        matched=matched,
        profile=profile,
        no_profiles=no_profiles,
        until_found=until_found,
        count=count,
        include_cached=include_cached,
        adapter=state.adapter,
    )

    # JSONL streaming mode per SPEC-01 §4.6
    if state.output.is_streaming:
        _run_scan_streaming(req, no_live=no_live)
    elif state.output.is_json:
        # JSON mode - run command and output envelope
        envelope = _run_command("scan", req)
        _output_envelope(envelope, None)
    else:
        # Text mode - use table rendering
        _run_scan_text(req, no_live=no_live)


def enum_cmd(
    address: Annotated[str, typer.Argument(help="Device address")],
    timeout: Annotated[float, typer.Option("-t", "--timeout", help="Connection timeout")] = 20.0,
    read_values: Annotated[
        bool, typer.Option("--read-values", help="Read characteristic values")
    ] = False,
) -> None:
    """Enumerate services and characteristics of a device."""
    _check_legacy_backend("enum")
    from brat.commands.legacy.enumerate import EnumRequest

    req = EnumRequest(
        address=address, timeout=timeout, read_values=read_values, adapter=state.adapter
    )
    envelope = _run_command("enum", req)
    _output_envelope(envelope)


def posture_cmd(
    address: Annotated[str, typer.Argument(help="Device address")],
    timeout: Annotated[float, typer.Option("-t", "--timeout", help="Timeout")] = 20.0,
    profile: Annotated[str | None, typer.Option("-p", "--profile", help="Profile to use")] = None,
    probe_writes: Annotated[
        bool, typer.Option("--probe-writes", help="Test write behavior")
    ] = False,
) -> None:
    """Assess security posture of a device."""
    _check_legacy_backend("posture")
    from brat.commands.legacy.posture import PostureRequest

    req = PostureRequest(
        address=address,
        timeout=timeout,
        profile=profile,
        probe_writes=probe_writes,
        adapter=state.adapter,
    )
    envelope = _run_command("posture", req)
    _output_envelope(envelope)


def clone_cmd(
    address: Annotated[str, typer.Argument(help="Device address")],
    timeout: Annotated[float, typer.Option("-t", "--timeout", help="Timeout")] = 20.0,
    output_file: Annotated[str | None, typer.Option("-o", "--output", help="Output file")] = None,
    slug: Annotated[str | None, typer.Option("--slug", help="Profile slug")] = None,
    name: Annotated[str | None, typer.Option("-n", "--name", help="Device name")] = None,
) -> None:
    """Clone a device's GATT profile."""
    _check_legacy_backend("clone")
    from brat.commands.legacy.clone import CloneRequest

    req = CloneRequest(
        address=address,
        timeout=timeout,
        output_file=output_file,
        slug=slug,
        name=name,
        adapter=state.adapter,
    )
    envelope = _run_command("clone", req)
    _output_envelope(envelope, "Clone complete" if envelope.status.value == "ok" else None)


def impersonate_cmd(
    profile: Annotated[str, typer.Argument(help="Profile to impersonate")],
    name: Annotated[str | None, typer.Option("-n", "--name", help="Advertised name")] = None,
    duration: Annotated[float | None, typer.Option("-d", "--duration", help="Duration")] = None,
) -> None:
    """Impersonate a device (requires --allow-modify)."""
    _check_legacy_backend("impersonate")
    from brat.commands.legacy.impersonate import ImpersonateRequest

    req = ImpersonateRequest(profile=profile, name=name, duration=duration, adapter=state.adapter)
    envelope = _run_command("impersonate", req)
    _output_envelope(envelope)


def inject_cmd(
    profile: Annotated[str, typer.Argument(help="Profile to use")],
    name: Annotated[str | None, typer.Option("-n", "--name", help="Advertised name")] = None,
    on_cmd: Annotated[str | None, typer.Option("--on-cmd", help="Trigger on command")] = None,
    inject: Annotated[str | None, typer.Option("--inject", help="Inject payload (hex)")] = None,
    duration: Annotated[float | None, typer.Option("-d", "--duration", help="Duration")] = None,
) -> None:
    """Inject data into a device (requires --allow-modify)."""
    _check_legacy_backend("inject")
    from brat.commands.legacy.inject import InjectRequest

    req = InjectRequest(
        profile=profile,
        name=name,
        on_cmd=on_cmd,
        inject=inject,
        duration=duration,
        adapter=state.adapter,
    )
    envelope = _run_command("inject", req)
    _output_envelope(envelope)


def drive_cmd(
    profile: Annotated[str, typer.Argument(help="Profile to use")],
    address: Annotated[str, typer.Argument(help="Device address")],
    cmd: Annotated[str | None, typer.Option("-c", "--cmd", help="Command to send")] = None,
    timeout: Annotated[float, typer.Option("-t", "--timeout", help="Timeout")] = 20.0,
) -> None:
    """Drive a device using a profile (requires --allow-modify)."""
    _check_legacy_backend("drive")
    from brat.commands.legacy.drive import DriveRequest

    req = DriveRequest(
        profile=profile, address=address, cmd=cmd, timeout=timeout, adapter=state.adapter
    )
    envelope = _run_command("drive", req)
    _output_envelope(envelope)


def score_cmd(
    inferred: Annotated[str, typer.Argument(help="Inferred profile")],
    truth: Annotated[str, typer.Argument(help="Ground truth profile")],
    trace: Annotated[str | None, typer.Option("--trace", help="Traffic trace file")] = None,
) -> None:
    """Score an inferred profile against ground truth."""
    from brat.commands.legacy.score import ScoreRequest

    req = ScoreRequest(inferred=inferred, truth=truth, trace=trace)
    envelope = _run_command("score", req)
    if envelope.data:
        _output_envelope(envelope, f"Summary: {envelope.data.summary}")


# =============================================================================
# Protocol subcommand group
# =============================================================================

protocol_app = typer.Typer(name="protocol", help="Protocol analysis commands")


@protocol_app.command("infer")
def protocol_infer_cmd(
    session_log: Annotated[str, typer.Argument(help="Session log file")],
    name: Annotated[str, typer.Option("-n", "--name", help="Protocol name")] = "inferred",
    min_frames: Annotated[int, typer.Option("--min-frames", help="Minimum frames")] = 3,
    include_tx: Annotated[bool, typer.Option("--include-tx", help="Include TX frames")] = False,
) -> None:
    """Infer frame layout from a session log."""
    from brat.commands.legacy.protocol import ProtocolInferRequest

    req = ProtocolInferRequest(
        session_log=session_log, name=name, min_frames=min_frames, include_tx=include_tx
    )
    envelope = _run_command("protocol.infer", req)
    _output_envelope(envelope, "Protocol inferred" if envelope.data else None)


@protocol_app.command("decode")
def protocol_decode_cmd(
    profile: Annotated[str, typer.Argument(help="Profile with protocol spec")],
    session_log: Annotated[str | None, typer.Option("--session", help="Session log")] = None,
    hex_frames: Annotated[
        str | None, typer.Option("--hex", help="Comma-separated hex frames")
    ] = None,
    include_tx: Annotated[bool, typer.Option("--include-tx", help="Include TX frames")] = False,
) -> None:
    """Decode frames using a profile's protocol spec."""
    from brat.commands.legacy.protocol import ProtocolDecodeRequest

    frames = hex_frames.split(",") if hex_frames else None
    req = ProtocolDecodeRequest(
        profile=profile, session_log=session_log, hex_frames=frames, include_tx=include_tx
    )
    envelope = _run_command("protocol.decode", req)
    if envelope.data:
        _output_envelope(envelope, f"Decoded {len(envelope.data.frames)} frame(s)")


@protocol_app.command("synth")
def protocol_synth_cmd(
    profile: Annotated[str, typer.Argument(help="Profile to synthesize from")],
    sessions: Annotated[int, typer.Option("--sessions", help="Number of sessions")] = 3,
    steps: Annotated[int, typer.Option("--steps", help="Steps per session")] = 12,
    seed: Annotated[int, typer.Option("--seed", help="Random seed")] = 0,
    out_dir: Annotated[str | None, typer.Option("-o", "--out-dir", help="Output dir")] = None,
    variant: Annotated[
        list[str] | None, typer.Option("--variant", help="Variant names to apply")
    ] = None,
) -> None:
    """Synthesize traffic from a profile."""
    from brat.commands.legacy.protocol import ProtocolSynthRequest

    req = ProtocolSynthRequest(
        profile=profile,
        sessions=sessions,
        steps=steps,
        seed=seed,
        out_dir=out_dir,
        variant=variant,
    )
    envelope = _run_command("protocol.synth", req)
    _output_envelope(envelope, "Traffic synthesized" if envelope.data else None)


# =============================================================================
# Profiles subcommand group
# =============================================================================

profiles_app = typer.Typer(name="profiles", help="Profile management commands")


@profiles_app.command("list")
def profiles_list_cmd() -> None:
    """List discoverable profiles."""
    envelope = _run_command("profiles.list", EmptyRequest())
    if state.output.is_json:
        state.output.print_envelope(envelope)
    else:
        data = envelope.data
        if data:
            state.output.info(f"Found {data.count} profile(s)")
            for p in data.profiles:
                state.output.console.print(f"  {p.get('name', '?')}")


@profiles_app.command("show")
def profiles_show_cmd(
    name: Annotated[str, typer.Argument(help="Profile name")],
) -> None:
    """Show a profile in full."""
    from brat.commands.legacy.profiles import ProfilesShowRequest

    req = ProfilesShowRequest(name=name)
    envelope = _run_command("profiles.show", req)
    _output_envelope(envelope)


@profiles_app.command("validate")
def profiles_validate_cmd(
    name: Annotated[str | None, typer.Argument(help="Profile (default: all)")] = None,
) -> None:
    """Check profiles are well formed."""
    from brat.commands.legacy.profiles import ProfilesValidateRequest

    req = ProfilesValidateRequest(name=name)
    envelope = _run_command("profiles.validate", req)
    if state.output.is_json:
        state.output.print_envelope(envelope)
    else:
        data = envelope.data
        if data:
            state.output.info(f"Valid: {len(data.valid)}, Invalid: {len(data.invalid)}")


# =============================================================================
# Learn subcommand group
# =============================================================================

learn_app = typer.Typer(name="learn", help="Protocol learning commands")


@learn_app.command("evidence")
def learn_evidence_cmd(
    apk: Annotated[str, typer.Argument(help="APK file to analyze")],
    out_dir: Annotated[str, typer.Argument(help="Output directory")],
    jadx: Annotated[str | None, typer.Option("--jadx", help="JADX binary path")] = None,
    max_chars: Annotated[int, typer.Option("--max-chars", help="Max chars per file")] = 40_000,
) -> None:
    """Extract evidence from a companion app APK."""
    from brat.commands.legacy.learn import LearnEvidenceRequest

    req = LearnEvidenceRequest(apk=apk, out_dir=out_dir, jadx=jadx, max_chars=max_chars)
    envelope = _run_command("learn.evidence", req)
    _output_envelope(envelope)


@learn_app.command("score-evidence")
def learn_score_evidence_cmd(
    evidence_dir: Annotated[str, typer.Argument(help="Evidence directory")],
    truth: Annotated[str, typer.Argument(help="Ground truth profile")],
    mapping: Annotated[str | None, typer.Option("--mapping", help="UUID mapping file")] = None,
) -> None:
    """Score extracted evidence against ground truth."""
    from brat.commands.legacy.learn import LearnScoreEvidenceRequest

    req = LearnScoreEvidenceRequest(evidence_dir=evidence_dir, truth=truth, mapping=mapping)
    envelope = _run_command("learn.score-evidence", req)
    _output_envelope(envelope)


@learn_app.command("run")
def learn_run_cmd(
    slug: Annotated[str, typer.Argument(help="Run slug/identifier")],
    out_dir: Annotated[str, typer.Option("-o", "--out-dir", help="Output directory")] = "runs",
    evidence: Annotated[str | None, typer.Option("--evidence", help="Evidence directory")] = None,
    trace: Annotated[str | None, typer.Option("--trace", help="Traffic trace file")] = None,
    profile: Annotated[str | None, typer.Option("-p", "--profile", help="Starting profile")] = None,
    llm: Annotated[str | None, typer.Option("--llm", help="LLM backend config")] = None,
) -> None:
    """Run the full learning pipeline."""
    from brat.commands.legacy.learn import LearnRunRequest

    req = LearnRunRequest(
        slug=slug, out_dir=out_dir, evidence=evidence, trace=trace, profile=profile, llm=llm
    )
    envelope = _run_command("learn.run", req)
    _output_envelope(envelope)


# =============================================================================
# Registration
# =============================================================================


def register_commands(main_app: typer.Typer) -> None:
    """Register all commands with the main app.

    This is called by cli() in app.py. Commands go through the registry
    via brat.api.run(), ensuring consistent behavior.
    """
    # Import legacy commands to register them
    from brat.commands import legacy  # noqa: F401

    # Top-level commands
    main_app.command("doctor")(doctor_cmd)
    main_app.command("scan")(scan_cmd)
    main_app.command("enum")(enum_cmd)
    main_app.command("posture")(posture_cmd)
    main_app.command("clone")(clone_cmd)
    main_app.command("impersonate")(impersonate_cmd)
    main_app.command("inject")(inject_cmd)
    main_app.command("drive")(drive_cmd)
    main_app.command("score")(score_cmd)

    # Subcommand groups
    main_app.add_typer(protocol_app)
    main_app.add_typer(profiles_app)
    main_app.add_typer(learn_app)
