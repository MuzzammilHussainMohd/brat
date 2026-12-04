"""Adapter discovery and stable identification.

Discovers BLE adapters on the system and assigns stable IDs that
persist across reboots and re-enumerations.

Stable ID formats:
- usb:<VID>:<PID>:<serial>  - USB adapter with serial number
- usb-path:<sysfs path>     - USB adapter without serial (position-based)
- virtual:<name>            - Bumble virtual adapter
"""

from __future__ import annotations

import asyncio
import os
import re
from pathlib import Path
from typing import Literal

from ..model.adapter import AdapterInfo, AdapterRole
from ..model.address import AddressType, BdAddr


async def discover_adapters() -> list[AdapterInfo]:
    """Discover all BLE adapters on the system.

    Returns adapters sorted by hci index (hci0, hci1, ...).
    Each adapter gets a stable_id that persists across reboots.
    """
    adapters: list[AdapterInfo] = []

    # Check for Linux BlueZ adapters
    if os.path.exists("/sys/class/bluetooth"):
        adapters.extend(await _discover_bluez_adapters())

    return sorted(adapters, key=lambda a: _hci_sort_key(a.index))


async def _discover_bluez_adapters() -> list[AdapterInfo]:
    """Discover BlueZ (Linux) adapters."""
    adapters: list[AdapterInfo] = []
    bluetooth_path = Path("/sys/class/bluetooth")

    if not bluetooth_path.exists():
        return adapters

    for hci_dir in bluetooth_path.iterdir():
        if not hci_dir.name.startswith("hci"):
            continue

        index = hci_dir.name
        address = _read_sysfs(hci_dir / "address")
        stable_id = await _stable_id_for_hci(hci_dir)
        bus = _detect_bus(hci_dir)

        # Determine address type
        addr_type = AddressType.PUBLIC
        if address:
            first_byte = int(address.split(":")[0], 16)
            if first_byte & 0xC0 == 0xC0:
                addr_type = AddressType.RANDOM_STATIC

        adapters.append(
            AdapterInfo(
                index=index,
                stable_id=stable_id,
                address=BdAddr(value=address.upper(), type=addr_type) if address else None,
                bus=bus,
                name=_read_sysfs(hci_dir / "name"),
                manufacturer=_read_sysfs(hci_dir / "manufacturer"),
            )
        )

    return adapters


async def _stable_id_for_hci(hci_dir: Path) -> str:
    """Generate a stable ID for a BlueZ adapter.

    Priority:
    1. USB with serial: usb:<VID>:<PID>:<serial>
    2. USB without serial: usb-path:<sysfs path>
    3. Fallback: hci<N>-<address>
    """
    # Follow symlink to find device path
    device_path = hci_dir / "device"
    if device_path.is_symlink():
        real_path = device_path.resolve()

        # Walk up to find USB device
        usb_info = _find_usb_info(real_path)
        if usb_info:
            vid, pid, serial, usb_path = usb_info
            if serial:
                return f"usb:{vid}:{pid}:{serial}"
            return f"usb-path:{usb_path}"

    # Fallback to hci index + address
    address = _read_sysfs(hci_dir / "address")
    if address:
        return f"{hci_dir.name}-{address.replace(':', '')}"
    return hci_dir.name


def _find_usb_info(device_path: Path) -> tuple[str, str, str | None, str] | None:
    """Find USB VID, PID, serial number, and bus path for a device."""
    path = device_path
    while path != path.parent:
        # Look for USB device markers
        vid_file = path / "idVendor"
        pid_file = path / "idProduct"

        if vid_file.exists() and pid_file.exists():
            vid = _read_sysfs(vid_file)
            pid = _read_sysfs(pid_file)
            serial = _read_sysfs(path / "serial")

            # Extract bus path (e.g., "1-2.3")
            match = re.search(r"/usb\d+/([\d.-]+)", str(path))
            usb_path = match.group(1) if match else str(path.name)

            return (vid or "", pid or "", serial, usb_path)

        path = path.parent

    return None


def _detect_bus(hci_dir: Path) -> Literal["usb", "uart", "sdio", "pci", "virtual", "unknown"]:
    """Detect the bus type for an adapter."""
    device_path = hci_dir / "device"

    if not device_path.exists():
        return "virtual"

    if device_path.is_symlink():
        real_path = str(device_path.resolve())

        if "/usb" in real_path:
            return "usb"
        if "/serial" in real_path or "/tty" in real_path:
            return "uart"
        if "/sdio" in real_path or "/mmc" in real_path:
            return "sdio"
        if "/pci" in real_path:
            return "pci"

    return "unknown"


def _read_sysfs(path: Path) -> str | None:
    """Read a sysfs file, returning None if it doesn't exist."""
    try:
        return path.read_text().strip()
    except (FileNotFoundError, PermissionError, OSError):
        return None


def _hci_sort_key(index: str) -> int:
    """Sort key for hci indices."""
    match = re.match(r"hci(\d+)", index)
    return int(match.group(1)) if match else 999


async def get_adapter_by_id(adapter_id: str) -> AdapterInfo | None:
    """Find an adapter by stable_id or hci index."""
    adapters = await discover_adapters()

    for adapter in adapters:
        if adapter.stable_id == adapter_id:
            return adapter
        if adapter.index == adapter_id:
            return adapter

    return None


async def wait_for_adapter(
    adapter_id: str | None = None,
    timeout: float = 10.0,
) -> AdapterInfo | None:
    """Wait for an adapter to become available.

    If adapter_id is None, waits for any adapter.
    Returns None if timeout is reached.
    """
    end_time = asyncio.get_event_loop().time() + timeout

    while asyncio.get_event_loop().time() < end_time:
        adapters = await discover_adapters()

        if adapter_id:
            for adapter in adapters:
                if adapter.stable_id == adapter_id or adapter.index == adapter_id:
                    return adapter
        elif adapters:
            return adapters[0]

        await asyncio.sleep(0.5)

    return None
