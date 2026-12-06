"""Adapter diagnostics and health checks.

The 'doctor' command uses this to verify that adapters are
properly configured and have the required permissions.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from ..model.adapter import AdapterInfo
from .adapters import discover_adapters


class CheckStatus(Enum):
    """Status of a diagnostic check."""

    PASS = "pass"
    WARN = "warn"
    FAIL = "fail"
    SKIP = "skip"


@dataclass
class CheckResult:
    """Result of a single diagnostic check."""

    name: str
    status: CheckStatus
    message: str
    hint: str | None = None
    details: dict[str, Any] = field(default_factory=dict)


@dataclass
class DiagnosticsReport:
    """Complete diagnostics report."""

    checks: list[CheckResult] = field(default_factory=list)
    adapters: list[AdapterInfo] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        """True if no checks failed."""
        return not any(c.status == CheckStatus.FAIL for c in self.checks)

    @property
    def has_warnings(self) -> bool:
        """True if any checks have warnings."""
        return any(c.status == CheckStatus.WARN for c in self.checks)

    def add(self, check: CheckResult) -> None:
        """Add a check result."""
        self.checks.append(check)


async def run_diagnostics() -> DiagnosticsReport:
    """Run all diagnostic checks."""
    report = DiagnosticsReport()

    # Discover adapters first
    report.adapters = await discover_adapters()

    # Run checks
    report.add(await _check_bluez_installed())
    report.add(await _check_bluetooth_service())
    report.add(await _check_adapters(report.adapters))
    report.add(await _check_permissions())
    report.add(await _check_rfkill())
    report.add(await _check_bleak())
    report.add(await _check_bumble())

    return report


async def _check_bluez_installed() -> CheckResult:
    """Check if BlueZ is installed."""
    if shutil.which("bluetoothctl"):
        # Get version
        try:
            result = subprocess.run(
                ["bluetoothctl", "--version"],
                capture_output=True,
                text=True,
                timeout=5,
            )
            version = result.stdout.strip()
            return CheckResult(
                name="BlueZ installed",
                status=CheckStatus.PASS,
                message=f"bluetoothctl {version}",
            )
        except Exception:
            return CheckResult(
                name="BlueZ installed",
                status=CheckStatus.PASS,
                message="bluetoothctl found",
            )

    return CheckResult(
        name="BlueZ installed",
        status=CheckStatus.FAIL,
        message="BlueZ not found",
        hint="Install with: sudo apt install bluez",
    )


async def _check_bluetooth_service() -> CheckResult:
    """Check if Bluetooth service is running."""
    try:
        result = subprocess.run(
            ["systemctl", "is-active", "bluetooth"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        if result.returncode == 0:
            return CheckResult(
                name="Bluetooth service",
                status=CheckStatus.PASS,
                message="bluetooth.service is active",
            )
        return CheckResult(
            name="Bluetooth service",
            status=CheckStatus.FAIL,
            message="bluetooth.service is not running",
            hint="Start with: sudo systemctl start bluetooth",
        )
    except FileNotFoundError:
        return CheckResult(
            name="Bluetooth service",
            status=CheckStatus.SKIP,
            message="systemctl not available (not using systemd)",
        )
    except Exception as e:
        return CheckResult(
            name="Bluetooth service",
            status=CheckStatus.WARN,
            message=f"Could not check: {e}",
        )


async def _check_adapters(adapters: list[AdapterInfo]) -> CheckResult:
    """Check if any BLE adapters are available."""
    if not adapters:
        return CheckResult(
            name="BLE adapters",
            status=CheckStatus.FAIL,
            message="No BLE adapters found",
            hint="Plug in a USB BLE adapter or enable built-in Bluetooth",
        )

    adapter_info = []
    for adapter in adapters:
        info = f"{adapter.index}"
        if adapter.chipset_guess:
            info += f" ({adapter.chipset_guess})"
        if adapter.address:
            info += f" [{adapter.address.value}]"
        adapter_info.append(info)

    return CheckResult(
        name="BLE adapters",
        status=CheckStatus.PASS,
        message=f"Found {len(adapters)} adapter(s): {', '.join(adapter_info)}",
        details={"adapters": [a.model_dump() for a in adapters]},
    )


async def _check_permissions() -> CheckResult:
    """Check BLE permissions."""
    # Check if user is in bluetooth group
    try:
        groups = os.getgroups()
        import grp

        bluetooth_gid = None
        try:
            bluetooth_gid = grp.getgrnam("bluetooth").gr_gid
        except KeyError:
            pass

        if bluetooth_gid and bluetooth_gid in groups:
            return CheckResult(
                name="Bluetooth permissions",
                status=CheckStatus.PASS,
                message="User is in bluetooth group",
            )

        # Check for CAP_NET_ADMIN or root
        if os.geteuid() == 0:
            return CheckResult(
                name="Bluetooth permissions",
                status=CheckStatus.PASS,
                message="Running as root",
            )

        # Check capabilities
        try:
            result = subprocess.run(
                ["capsh", "--print"],
                capture_output=True,
                text=True,
                timeout=5,
            )
            if "cap_net_admin" in result.stdout.lower():
                return CheckResult(
                    name="Bluetooth permissions",
                    status=CheckStatus.PASS,
                    message="Has CAP_NET_ADMIN capability",
                )
        except (FileNotFoundError, subprocess.TimeoutExpired):
            pass

        return CheckResult(
            name="Bluetooth permissions",
            status=CheckStatus.WARN,
            message="User not in bluetooth group",
            hint="Add with: sudo usermod -aG bluetooth $USER (then logout/login)",
        )

    except Exception as e:
        return CheckResult(
            name="Bluetooth permissions",
            status=CheckStatus.WARN,
            message=f"Could not check permissions: {e}",
        )


async def _check_rfkill() -> CheckResult:
    """Check if Bluetooth is blocked by rfkill."""
    if not shutil.which("rfkill"):
        return CheckResult(
            name="RF kill switch",
            status=CheckStatus.SKIP,
            message="rfkill not available",
        )

    try:
        result = subprocess.run(
            ["rfkill", "--json"],
            capture_output=True,
            text=True,
            timeout=5,
        )

        if result.returncode == 0:
            import json

            data = json.loads(result.stdout)
            for device in data.get("rfkilldevices", []):
                if device.get("type") == "bluetooth":
                    soft = device.get("soft") == "blocked"
                    hard = device.get("hard") == "blocked"

                    if hard:
                        return CheckResult(
                            name="RF kill switch",
                            status=CheckStatus.FAIL,
                            message="Bluetooth hardware blocked",
                            hint="Check physical Bluetooth switch on your device",
                        )
                    if soft:
                        return CheckResult(
                            name="RF kill switch",
                            status=CheckStatus.FAIL,
                            message="Bluetooth soft blocked",
                            hint="Unblock with: sudo rfkill unblock bluetooth",
                        )

            return CheckResult(
                name="RF kill switch",
                status=CheckStatus.PASS,
                message="Bluetooth not blocked",
            )
    except Exception as e:
        return CheckResult(
            name="RF kill switch",
            status=CheckStatus.WARN,
            message=f"Could not check: {e}",
        )

    return CheckResult(
        name="RF kill switch",
        status=CheckStatus.SKIP,
        message="No Bluetooth rfkill device found",
    )


async def _check_bleak() -> CheckResult:
    """Check if bleak is available and working."""
    try:
        import bleak

        version = getattr(bleak, "__version__", "installed")
        return CheckResult(
            name="Bleak library",
            status=CheckStatus.PASS,
            message=f"bleak {version}",
        )
    except ImportError:
        return CheckResult(
            name="Bleak library",
            status=CheckStatus.FAIL,
            message="bleak not installed",
            hint="Install with: pip install bleak",
        )


async def _check_bumble() -> CheckResult:
    """Check if bumble is available for virtual testing."""
    try:
        import bumble

        version = getattr(bumble, "__version__", "installed")
        return CheckResult(
            name="Bumble library",
            status=CheckStatus.PASS,
            message=f"bumble {version}",
        )
    except ImportError:
        return CheckResult(
            name="Bumble library",
            status=CheckStatus.SKIP,
            message="bumble not installed (optional, for virtual testing)",
            hint="Install with: pip install bumble",
        )
