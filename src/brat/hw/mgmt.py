"""BlueZ management interface via btmgmt.

This is the ONLY module that spawns subprocesses for Bluetooth management.
All subprocess calls use shell=False and validate arguments.
BRAT never calls sudo - on permission failure, exit 4 with exact command.
"""

from __future__ import annotations

import re
import shlex
import shutil
import subprocess
from dataclasses import dataclass
from typing import TYPE_CHECKING

from ..core.errors import AdapterError, PermissionError

if TYPE_CHECKING:
    pass

# Valid btmgmt commands we support
_BTMGMT_COMMANDS = frozenset(
    {
        "info",
        "power",
        "static-addr",
        "public-addr",
        "connectable",
        "discov",
        "bondable",
        "le",
        "bredr",
        "name",
    }
)

# Pattern for valid HCI index (hci0, hci1, etc.)
_HCI_PATTERN = re.compile(r"^hci\d+$")

# Pattern for valid BD_ADDR
_BDADDR_PATTERN = re.compile(r"^([0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}$")


@dataclass
class MgmtResult:
    """Result of a btmgmt command."""

    success: bool
    stdout: str
    stderr: str
    returncode: int
    command: list[str]


def _validate_hci_index(index: str) -> None:
    """Validate HCI index format."""
    if not _HCI_PATTERN.match(index):
        raise ValueError(f"Invalid HCI index: {index!r} (expected hciN)")


def _validate_bdaddr(addr: str) -> None:
    """Validate BD_ADDR format."""
    if not _BDADDR_PATTERN.match(addr):
        raise ValueError(f"Invalid BD_ADDR: {addr!r} (expected XX:XX:XX:XX:XX:XX)")


def _validate_btmgmt_command(cmd: str) -> None:
    """Validate btmgmt command is in allowlist."""
    if cmd not in _BTMGMT_COMMANDS:
        raise ValueError(f"Unsupported btmgmt command: {cmd!r}")


def _find_btmgmt() -> str | None:
    """Find btmgmt binary path."""
    return shutil.which("btmgmt")


def _run_btmgmt(
    args: list[str],
    *,
    timeout: float = 10.0,
    check_permission: bool = True,
) -> MgmtResult:
    """Run btmgmt with arguments.

    Args:
        args: Command arguments (without 'btmgmt' prefix)
        timeout: Command timeout in seconds
        check_permission: If True, raise PermissionError on EPERM

    Returns:
        MgmtResult with command output

    Raises:
        AdapterError: If btmgmt is not found
        PermissionError: On permission denied (exit 4)
        ValueError: On invalid arguments
    """
    btmgmt = _find_btmgmt()
    if not btmgmt:
        raise AdapterError(
            code="BTMGMT_NOT_FOUND",
            message="btmgmt not found",
            hint="Install BlueZ: sudo apt install bluez",
        )

    # Build command - shell=False always
    cmd = [btmgmt, *args]

    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            shell=False,  # Explicit: never use shell
        )

        mgmt_result = MgmtResult(
            success=result.returncode == 0,
            stdout=result.stdout,
            stderr=result.stderr,
            returncode=result.returncode,
            command=cmd,
        )

        # Check for permission errors
        if check_permission and not mgmt_result.success:
            stderr_lower = mgmt_result.stderr.lower()
            if "permission denied" in stderr_lower or "operation not permitted" in stderr_lower:
                sudo_cmd = "sudo " + shlex.join(cmd)
                raise PermissionError(
                    code="PERMISSION_DENIED",
                    message=f"Permission denied running: {shlex.join(cmd)}",
                    hint=f"Run with elevated privileges: {sudo_cmd}",
                )

        return mgmt_result

    except subprocess.TimeoutExpired:
        return MgmtResult(
            success=False,
            stdout="",
            stderr=f"Command timed out after {timeout}s",
            returncode=-1,
            command=cmd,
        )


def btmgmt_info(index: str | None = None) -> MgmtResult:
    """Get adapter info via btmgmt info.

    Args:
        index: HCI index (e.g., 'hci0') or None for default

    Returns:
        MgmtResult with adapter info
    """
    args = ["info"]
    if index:
        _validate_hci_index(index)
        args = ["--index", index, "info"]

    return _run_btmgmt(args)


def btmgmt_power(index: str, on: bool) -> MgmtResult:
    """Power adapter on or off.

    Args:
        index: HCI index (e.g., 'hci0')
        on: True to power on, False to power off

    Returns:
        MgmtResult
    """
    _validate_hci_index(index)
    _validate_btmgmt_command("power")

    args = ["--index", index, "power", "on" if on else "off"]
    return _run_btmgmt(args)


def btmgmt_static_addr(index: str, addr: str) -> MgmtResult:
    """Set static random address for adapter.

    This is used for relay mode where we need to avoid address conflicts.
    Uses static-addr command, NOT raw HCI.

    Args:
        index: HCI index (e.g., 'hci0')
        addr: BD_ADDR in XX:XX:XX:XX:XX:XX format

    Returns:
        MgmtResult
    """
    _validate_hci_index(index)
    _validate_bdaddr(addr)
    _validate_btmgmt_command("static-addr")

    args = ["--index", index, "static-addr", addr]
    return _run_btmgmt(args)


def btmgmt_le(index: str, on: bool) -> MgmtResult:
    """Enable or disable LE mode.

    Args:
        index: HCI index (e.g., 'hci0')
        on: True to enable LE, False to disable

    Returns:
        MgmtResult
    """
    _validate_hci_index(index)
    _validate_btmgmt_command("le")

    args = ["--index", index, "le", "on" if on else "off"]
    return _run_btmgmt(args)


def btmgmt_connectable(index: str, on: bool) -> MgmtResult:
    """Enable or disable connectable mode.

    Args:
        index: HCI index (e.g., 'hci0')
        on: True to enable, False to disable

    Returns:
        MgmtResult
    """
    _validate_hci_index(index)
    _validate_btmgmt_command("connectable")

    args = ["--index", index, "connectable", "on" if on else "off"]
    return _run_btmgmt(args)


def btmgmt_name(index: str, name: str) -> MgmtResult:
    """Set adapter name.

    Args:
        index: HCI index (e.g., 'hci0')
        name: Adapter name (max 248 bytes UTF-8)

    Returns:
        MgmtResult

    Raises:
        ValueError: If name is too long
    """
    _validate_hci_index(index)
    _validate_btmgmt_command("name")

    # Bluetooth name limit is 248 bytes
    if len(name.encode("utf-8")) > 248:
        raise ValueError(f"Name too long: {len(name.encode('utf-8'))} bytes (max 248)")

    args = ["--index", index, "name", name]
    return _run_btmgmt(args)


def is_btmgmt_available() -> bool:
    """Check if btmgmt is available."""
    return _find_btmgmt() is not None


def parse_btmgmt_info(output: str) -> dict[str, str | int | list[str]]:
    """Parse btmgmt info output into structured data.

    Returns dict with keys:
        - index: str (e.g., 'hci0')
        - addr: str (BD_ADDR)
        - version: int
        - manufacturer: int
        - supported_settings: list[str]
        - current_settings: list[str]
        - name: str
        - short_name: str
    """
    result: dict[str, str | int | list[str]] = {}

    # Parse index line: "hci0:   Primary controller"
    index_match = re.search(r"^(hci\d+):", output, re.MULTILINE)
    if index_match:
        result["index"] = index_match.group(1)

    # Parse addr line: "        addr XX:XX:XX:XX:XX:XX version N manufacturer NNNN"
    addr_match = re.search(
        r"addr\s+([0-9A-Fa-f:]{17})\s+version\s+(\d+)\s+manufacturer\s+(\d+)",
        output,
    )
    if addr_match:
        result["addr"] = addr_match.group(1).upper()
        result["version"] = int(addr_match.group(2))
        result["manufacturer"] = int(addr_match.group(3))

    # Parse supported settings
    supported_match = re.search(r"supported settings:\s*(.+)", output, re.IGNORECASE)
    if supported_match:
        result["supported_settings"] = supported_match.group(1).strip().split()

    # Parse current settings
    current_match = re.search(r"current settings:\s*(.+)", output, re.IGNORECASE)
    if current_match:
        result["current_settings"] = current_match.group(1).strip().split()

    # Parse name
    name_match = re.search(r"^\s*name\s+(.+)$", output, re.MULTILINE)
    if name_match:
        result["name"] = name_match.group(1).strip()

    # Parse short name
    short_name_match = re.search(r"^\s*short name\s+(.+)$", output, re.MULTILINE)
    if short_name_match:
        result["short_name"] = short_name_match.group(1).strip()

    return result
