"""Scan table rendering for text UI.

SPEC-01 §8: Live table (TTY only, ≤4 Hz), final table, summary line.
Theme: hot pink #ff2e88 for brand/headers/MED badge, cyan for addresses/profiles/values.

Columns: # · Name · Address (+type) · RSSI (+bar) · Seen · Int · Conn · Mfr · Services · Match · MED
Summary: "3 devices · 1 medical · 1 matched · 3.0 s · active · virtual"
"""

from __future__ import annotations

import hashlib
from typing import TYPE_CHECKING

from rich.console import Console
from rich.live import Live
from rich.table import Table

from ..model.address import AddressType
from .voice import (
    ACCENT_STYLE,
    BRAND,
    BRAND_STYLE,
    SCAN_MED_BADGE,
    is_plain_mode,
    is_tty,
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


def _address_type_short(addr_type: AddressType) -> str:
    """Short label for address type: pub/static/rpa/nrpa/?."""
    return {
        AddressType.PUBLIC: "pub",
        AddressType.RANDOM_STATIC: "static",
        AddressType.RANDOM_RPA: "rpa",
        AddressType.RANDOM_NRPA: "nrpa",
        AddressType.UNKNOWN: "?",
    }.get(addr_type, "?")


def _rssi_bar(rssi: int | None) -> str:
    """Generate RSSI signal bar: ▁▂▃▄▅▆▇█ based on -100 to -30 dBm."""
    if rssi is None:
        return ""
    bars = "▁▂▃▄▅▆▇█"
    # Map RSSI: -100 dBm = 0, -30 dBm = 7
    idx = max(0, min(7, (rssi + 100) // 10))
    return bars[idx]


def _format_services(uuids: list[str], names: dict[str, str]) -> str:
    """Format services: show up to 2 names + '+n' if more."""
    if not uuids:
        return "-"
    shown = []
    for uuid in uuids[:2]:
        name = names.get(uuid, uuid[:8])
        shown.append(name)
    result = ", ".join(shown)
    if len(uuids) > 2:
        result += f" +{len(uuids) - 2}"
    return result


def _format_manufacturers(mfrs: dict[int, str]) -> str:
    """Format manufacturer names, first one only."""
    if not mfrs:
        return "-"
    names = list(mfrs.values())
    if names:
        return names[0]
    return "-"


class ScanTableRenderer:
    """Renders scan results as a Rich table with optional live updates."""

    def __init__(
        self,
        console: Console,
        redact: bool = False,
        no_live: bool = False,
        backend_type: str = "bluez",
    ) -> None:
        self.console = console
        self.redact = redact
        self.no_live = no_live
        self.backend_type = backend_type
        self._live: Live | None = None
        self._devices: list[ScanDevice] = []
        self._medical_count = 0
        self._matched_count = 0
        self._scan_mode = "active"
        self._duration_s = 0.0

    def _format_address(self, device: ScanDevice) -> str:
        """Format address with type: addr (type)."""
        addr = device.address.value
        if self.redact:
            addr = redact_address(addr)
        type_short = _address_type_short(device.address.type)
        return f"{addr} ({type_short})"

    def _format_name(self, name: str | None) -> str:
        """Format device name with redaction."""
        if name is None:
            return "-"
        if self.redact:
            name = redact_name(name) or "-"
        return name

    def _format_rssi(self, rssi: int | None) -> str:
        """Format RSSI value with bar."""
        if rssi is None:
            return "-"
        bar = _rssi_bar(rssi)
        return f"{rssi} {bar}"

    def _format_seen(self, device: ScanDevice) -> str:
        """Format first seen time as relative or absolute."""
        if device.first_seen:
            return device.first_seen.strftime("%H:%M:%S")
        return "-"

    def _format_interval(self, device: ScanDevice) -> str:
        """Format advertising interval with ~ if approximate."""
        if device.interval_ms_est is None:
            return "-"
        val = int(device.interval_ms_est)
        prefix = "~" if device.interval_approx else ""
        return f"{prefix}{val}ms"

    def _format_connectable(self, device: ScanDevice) -> str:
        """Format connectable status."""
        if device.connectable is None:
            return "?"
        return "Y" if device.connectable else "N"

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

        # Columns per SPEC-01 §8
        table.add_column("#", justify="right", width=3)
        table.add_column("Name")
        table.add_column("Address", style=ACCENT_STYLE if not is_plain_mode() else None)
        table.add_column("RSSI", justify="right")
        table.add_column("Seen")
        table.add_column("Int", justify="right")
        table.add_column("Conn", justify="center")
        table.add_column("Mfr")
        table.add_column("Services")
        table.add_column("Match")
        table.add_column("MED", justify="center")

        for i, device in enumerate(self._devices, 1):
            addr_cell = self._format_address(device)
            name = self._format_name(device.name)
            rssi = self._format_rssi(device.rssi.last if device.rssi else None)
            seen = self._format_seen(device)
            interval = self._format_interval(device)
            conn = self._format_connectable(device)
            mfr = _format_manufacturers(device.manufacturers)
            services = _format_services(device.service_uuids, device.service_names)
            profile = self._format_profile(device)
            med = self._format_medical(device)

            table.add_row(
                str(i), name, addr_cell, rssi, seen, interval, conn, mfr, services, profile, med
            )

        return table

    def start_live(self) -> None:
        """Start live table updates (TTY only, ≤4 Hz)."""
        if self.no_live or not is_tty() or is_plain_mode():
            if should_show_attitude():
                self.console.print(scan_started_voice())
            return

        if should_show_attitude():
            self.console.print(scan_started_voice())

        self._live = Live(
            self._build_table("Scanning..."),
            console=self.console,
            refresh_per_second=4,
            transient=True,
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
        self._devices = list(result.devices)
        self._medical_count = result.totals.medical
        self._matched_count = result.totals.matched
        self._scan_mode = result.mode
        self._duration_s = result.duration_s

        table = self._build_table("Scan Results")
        self.console.print(table)

        summary = self._build_summary_line(result)
        self.console.print(summary)

    def _build_summary_line(self, result: ScanResult) -> str:
        """Build summary line: '3 devices · 1 medical · 1 matched · 3.0 s · active · virtual'."""
        parts = [
            f"{result.totals.devices} device{'s' if result.totals.devices != 1 else ''}",
            f"{result.totals.medical} medical",
            f"{result.totals.matched} matched",
            f"{result.duration_s:.1f} s",
            result.mode,
            self.backend_type,
        ]
        if is_plain_mode():
            return " · ".join(parts)
        return f"[{BRAND}]" + " · ".join(parts) + f"[/{BRAND}]"

    def print_plain_summary(self, result: ScanResult) -> None:
        """Print plain text summary (no table, columns as text)."""
        for i, device in enumerate(result.devices, 1):
            addr = device.address.value
            if self.redact:
                addr = redact_address(addr)
            addr_type = _address_type_short(device.address.type)
            name = self._format_name(device.name)
            rssi = device.rssi.last if device.rssi else None
            rssi_str = f"{rssi} dBm" if rssi is not None else "-"
            conn = (
                "conn" if device.connectable else "non-conn" if device.connectable is False else ""
            )
            mfr = _format_manufacturers(device.manufacturers)
            services = _format_services(device.service_uuids, device.service_names)
            med = (
                "MED" if device.medical and device.medical.confidence in ("high", "medium") else ""
            )
            profile = f"profile:{device.matches[0].profile}" if device.matches else ""

            parts = [f"#{i}", name, f"{addr} ({addr_type})", rssi_str]
            if conn:
                parts.append(conn)
            if mfr != "-":
                parts.append(mfr)
            if services != "-":
                parts.append(services)
            if profile:
                parts.append(profile)
            if med:
                parts.append(med)

            print("  ".join(parts))

        # Summary line
        summary_parts = [
            f"{result.totals.devices} devices",
            f"{result.totals.medical} medical",
            f"{result.totals.matched} matched",
            f"{result.duration_s:.1f} s",
            result.mode,
            self.backend_type,
        ]
        print(" · ".join(summary_parts))
