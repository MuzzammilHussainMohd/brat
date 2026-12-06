"""Scan table rendering for text UI.

SPEC-01 §8: Live table (TTY only, ≤4 Hz), final table, summary line.
Theme: hot pink #ff2e88 for brand/headers/MED badge, cyan for addresses/profiles/values.
"""

from __future__ import annotations

import hashlib
from typing import TYPE_CHECKING

from rich.console import Console
from rich.live import Live
from rich.table import Table

from .voice import (
    ACCENT_STYLE,
    BRAND,
    BRAND_STYLE,
    SCAN_MED_BADGE,
    is_plain_mode,
    is_tty,
    scan_complete_voice,
    scan_started_voice,
    should_show_attitude,
)

if TYPE_CHECKING:
    from ..model.scan import ScanDevice, ScanResult


def redact_address(address: str) -> str:
    """Redact a BLE address to XX:XX:XX:XX:XX:XX."""
    return "XX:XX:XX:XX:XX:XX"


def redact_name(name: str | None) -> str | None:
    """Redact a device name to [redacted-XXXX]."""
    if name is None:
        return None
    h = hashlib.md5(name.encode()).hexdigest()[:4]
    return f"[redacted-{h}]"


class ScanTableRenderer:
    """Renders scan results as a Rich table with optional live updates."""

    def __init__(
        self,
        console: Console,
        redact: bool = False,
        no_live: bool = False,
    ) -> None:
        self.console = console
        self.redact = redact
        self.no_live = no_live
        self._live: Live | None = None
        self._devices: list[ScanDevice] = []
        self._medical_count = 0
        self._matched_count = 0

    def _format_address(self, address: str) -> str:
        """Format address with redaction and styling."""
        if self.redact:
            address = redact_address(address)
        if is_plain_mode():
            return address
        return f"[{ACCENT_STYLE}]{address}[/{ACCENT_STYLE}]"

    def _format_name(self, name: str | None) -> str:
        """Format device name with redaction."""
        if name is None:
            return "-"
        if self.redact:
            name = redact_name(name) or "-"
        return name

    def _format_rssi(self, rssi: int | None) -> str:
        """Format RSSI value."""
        if rssi is None:
            return "-"
        return f"{rssi} dBm"

    def _format_profile(self, device: ScanDevice) -> str:
        """Format matched profile name."""
        if not device.matches:
            return "-"
        top = device.matches[0]
        profile = top.profile
        if is_plain_mode():
            return f"{profile} ({top.score:.2f})"
        return f"[{ACCENT_STYLE}]{profile}[/{ACCENT_STYLE}] ({top.score:.2f})"

    def _format_medical(self, device: ScanDevice) -> str:
        """Format medical indicator."""
        if device.medical and device.medical.confidence in ("high", "medium"):
            if is_plain_mode():
                return "MED"
            return SCAN_MED_BADGE
        return ""

    def _format_rotating(self, rotating: bool) -> str:
        """Format rotating address indicator."""
        return "RPA" if rotating else ""

    def _build_table(self, title: str | None = None) -> Table:
        """Build a Rich table for scan results."""
        if is_plain_mode():
            table = Table(show_header=True, header_style=None, title=title)
        else:
            table = Table(
                show_header=True,
                header_style=BRAND_STYLE,
                title=f"[{BRAND}]{title}[/{BRAND}]" if title else None,
                title_style=BRAND_STYLE,
            )

        table.add_column("Address", style=ACCENT_STYLE if not is_plain_mode() else None)
        table.add_column("Name")
        table.add_column("RSSI", justify="right")
        table.add_column("Profile")
        table.add_column("Flags", justify="center")

        for device in self._devices:
            flags = []
            med = self._format_medical(device)
            if med:
                flags.append(med)
            rot = self._format_rotating(device.rotating)
            if rot:
                flags.append(rot)

            addr = device.address.value
            if self.redact:
                addr = redact_address(addr)

            name = self._format_name(device.name)
            rssi = self._format_rssi(device.rssi.last if device.rssi else None)
            profile = self._format_profile(device)
            flags_str = " ".join(flags)

            table.add_row(addr, name, rssi, profile, flags_str)

        return table

    def start_live(self) -> None:
        """Start live table updates (TTY only, ≤4 Hz)."""
        if self.no_live or not is_tty() or is_plain_mode():
            # Print voice line without live table
            if should_show_attitude():
                self.console.print(scan_started_voice())
            return

        # Print voice line
        if should_show_attitude():
            self.console.print(scan_started_voice())

        self._live = Live(
            self._build_table("Scanning..."),
            console=self.console,
            refresh_per_second=4,  # ≤4 Hz
            transient=True,  # Clears on stop
        )
        self._live.start()

    def update(self, device: ScanDevice, is_new: bool = False) -> None:
        """Update table with device (called on each device update)."""
        if is_new:
            self._devices.append(device)
            if device.medical and device.medical.confidence in ("high", "medium"):
                self._medical_count += 1
            if device.matches:
                self._matched_count += 1
        else:
            # Update existing device
            for i, d in enumerate(self._devices):
                if d.address.value == device.address.value:
                    self._devices[i] = device
                    break

        if self._live:
            self._live.update(self._build_table("Scanning..."))

    def stop_live(self) -> None:
        """Stop live updates."""
        if self._live:
            self._live.stop()
            self._live = None

    def print_final(self, result: ScanResult) -> None:
        """Print final table and summary."""
        # Update devices from result
        self._devices = list(result.devices)
        self._medical_count = result.totals.medical
        self._matched_count = result.totals.matched

        # Print final table
        table = self._build_table("Scan Results")
        self.console.print(table)

        # Print summary voice line
        voice = scan_complete_voice(
            result.totals.devices,
            result.totals.medical,
            result.totals.matched,
        )
        self.console.print(voice)

    def print_plain_summary(self, result: ScanResult) -> None:
        """Print plain text summary (no table)."""
        for device in result.devices:
            addr = device.address.value
            if self.redact:
                addr = redact_address(addr)
            name = self._format_name(device.name)
            rssi = device.rssi.last if device.rssi else None

            parts = [addr]
            if name != "-":
                parts.append(name)
            if rssi is not None:
                parts.append(f"{rssi} dBm")
            if device.medical and device.medical.confidence in ("high", "medium"):
                parts.append("MED")
            if device.matches:
                parts.append(f"profile:{device.matches[0].profile}")
            if device.rotating:
                parts.append("RPA")

            print("  ".join(parts))

        # Summary line
        print(f"Found {result.totals.devices} device(s).")
