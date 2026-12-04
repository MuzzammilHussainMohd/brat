"""BRAT error hierarchy with stable codes and exit codes.

Every user-facing error has:
- A stable string code (e.g., 'ADAPTER_NOT_FOUND')
- An exit code (3=adapter, 4=permission, 5=target, 6=safety)
- A message describing what went wrong
- An optional hint with the next command to run
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum


class ExitCode(IntEnum):
    """Standard exit codes per §5.5."""

    OK = 0
    INTERNAL = 1  # Unexpected error (bug)
    USAGE = 2  # Bad flags/args
    ADAPTER = 3  # Adapter/hardware problem
    PERMISSION = 4  # D-Bus policy, capabilities, USB access
    TARGET = 5  # Device not found, connection failed, timeout
    SAFETY = 6  # Safety gate refused the action
    PARTIAL = 7  # Some work succeeded
    INTERRUPTED = 130  # Ctrl-C


@dataclass
class BratError(Exception):
    """Base exception for all BRAT errors.

    Subclasses set the default exit_code; individual instances can override.
    """

    code: str  # Stable string code, e.g., 'ADAPTER_NOT_FOUND'
    message: str
    hint: str | None = None
    exit_code: int = ExitCode.INTERNAL

    def __str__(self) -> str:
        return f"[{self.code}] {self.message}"

    def with_hint(self, hint: str) -> "BratError":
        """Return a copy with an added hint."""
        return BratError(
            code=self.code,
            message=self.message,
            hint=hint,
            exit_code=self.exit_code,
        )


class UsageError(BratError):
    """Invalid command-line arguments or options."""

    def __init__(
        self,
        code: str,
        message: str,
        hint: str | None = None,
    ) -> None:
        super().__init__(code=code, message=message, hint=hint, exit_code=ExitCode.USAGE)


class AdapterError(BratError):
    """Adapter/hardware problems."""

    def __init__(
        self,
        code: str,
        message: str,
        hint: str | None = None,
    ) -> None:
        super().__init__(code=code, message=message, hint=hint, exit_code=ExitCode.ADAPTER)


class PermissionError(BratError):
    """Permission problems (D-Bus policy, capabilities, USB access)."""

    def __init__(
        self,
        code: str,
        message: str,
        hint: str | None = None,
    ) -> None:
        super().__init__(code=code, message=message, hint=hint, exit_code=ExitCode.PERMISSION)


class TargetError(BratError):
    """Target device problems (not found, connection failed, timeout)."""

    def __init__(
        self,
        code: str,
        message: str,
        hint: str | None = None,
    ) -> None:
        super().__init__(code=code, message=message, hint=hint, exit_code=ExitCode.TARGET)


class SafetyError(BratError):
    """Safety gate refused the action."""

    def __init__(
        self,
        code: str,
        message: str,
        hint: str | None = None,
    ) -> None:
        super().__init__(code=code, message=message, hint=hint, exit_code=ExitCode.SAFETY)


class ProtocolError(BratError):
    """Malformed protocol definition or frame."""

    def __init__(
        self,
        code: str,
        message: str,
        hint: str | None = None,
    ) -> None:
        super().__init__(code=code, message=message, hint=hint, exit_code=ExitCode.USAGE)


# Predefined error codes
NO_ADAPTER = AdapterError(
    "NO_ADAPTER",
    "No Bluetooth adapter found",
    hint="Plug in a Bluetooth adapter, then run: brat adapter list",
)

BLUETOOTHD_DOWN = AdapterError(
    "BLUETOOTHD_DOWN",
    "BlueZ (bluetoothd) is not running",
    hint="sudo systemctl start bluetooth",
)

ADAPTER_BLOCKED = AdapterError(
    "ADAPTER_BLOCKED",
    "Adapter is blocked by rfkill",
    hint="rfkill unblock bluetooth",
)

ADAPTER_POWERED_OFF = AdapterError(
    "ADAPTER_POWERED_OFF",
    "Adapter is not powered on",
    hint="brat adapter setup <id>",
)

ZERO_PUBLIC_ADDRESS = AdapterError(
    "ZERO_PUBLIC_ADDRESS",
    "Adapter has a zero/missing public address (Zephyr hci_usb)",
    hint="brat adapter setup <id>",
)

ADAPTER_NOT_FOUND = AdapterError(
    "ADAPTER_NOT_FOUND",
    "Specified adapter not found",
    hint="brat adapter list",
)

MISSING_CAPABILITY = AdapterError(
    "MISSING_CAPABILITY",
    "Adapter lacks a required capability",
)

NO_PERMISSION = PermissionError(
    "NO_PERMISSION",
    "Permission denied accessing Bluetooth",
    hint="Add your user to the 'bluetooth' group, or check D-Bus policy",
)

TARGET_NOT_FOUND = TargetError(
    "TARGET_NOT_FOUND",
    "Target device not found",
    hint="Run: brat scan",
)

CONNECTION_FAILED = TargetError(
    "CONNECTION_FAILED",
    "Failed to connect to target device",
)

CONNECTION_TIMEOUT = TargetError(
    "CONNECTION_TIMEOUT",
    "Connection to target device timed out",
)

SAFETY_REFUSED = SafetyError(
    "SAFETY_REFUSED",
    "Action refused by safety gate",
    hint="Add target to scope in config, then use --allow-modify",
)

OUT_OF_SCOPE = SafetyError(
    "OUT_OF_SCOPE",
    "Target is not in configured scope",
    hint="Add target address/name/profile to [scope] in config.toml",
)

REPLAY_DIVERGED = BratError(
    code="REPLAY_DIVERGED",
    message="Replay diverged from recorded session",
    exit_code=ExitCode.INTERNAL,
)

INTERNAL_ERROR = BratError(
    code="INTERNAL_ERROR",
    message="An internal error occurred",
    exit_code=ExitCode.INTERNAL,
)
