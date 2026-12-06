"""Fake sysfs tree builder for testing adapter discovery.

Creates mock /sys/class/bluetooth structures in tmp_path without
needing real hardware.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import pytest


@dataclass
class AdapterSpec:
    """Specification for a mock adapter in sysfs."""

    index: str = "hci0"
    address: str = "00:11:22:33:44:55"
    manufacturer: str | None = None
    type_: str = "BR/EDR"

    # USB device info
    device_path: str | None = None
    vid: str | None = None
    pid: str | None = None
    serial: str | None = None

    # Additional sysfs attributes
    extra_attrs: dict[str, str] = field(default_factory=dict)


class SysfsBuilder:
    """Builds fake /sys/class/bluetooth structures for testing.

    Example:
        builder = SysfsBuilder(tmp_path)
        bt_path = builder.add_adapter(AdapterSpec(
            index="hci0",
            address="00:11:22:33:44:55",
            vid="0bda", pid="8771", serial="ABC123"
        )).build()
    """

    def __init__(self, base_path: Path):
        self.base_path = base_path
        self.adapters: list[AdapterSpec] = []

    def add_adapter(self, spec: AdapterSpec) -> SysfsBuilder:
        """Add an adapter specification."""
        self.adapters.append(spec)
        return self

    def add_usb_adapter(
        self,
        index: str = "hci0",
        address: str = "00:11:22:33:44:55",
        vid: str = "0bda",
        pid: str = "8771",
        serial: str | None = None,
    ) -> SysfsBuilder:
        """Convenience method to add a USB adapter."""
        return self.add_adapter(
            AdapterSpec(
                index=index,
                address=address,
                device_path=f"devices/usb1/1-2/{vid}:{pid}",
                vid=vid,
                pid=pid,
                serial=serial,
            )
        )

    def add_virtual_adapter(
        self,
        index: str = "hci0",
        address: str = "00:11:22:33:44:55",
    ) -> SysfsBuilder:
        """Convenience method to add a virtual adapter (no device path)."""
        return self.add_adapter(AdapterSpec(index=index, address=address))

    def add_zephyr_adapter(
        self,
        index: str = "hci0",
    ) -> SysfsBuilder:
        """Add an nRF52840 Zephyr adapter with zero address."""
        return self.add_adapter(
            AdapterSpec(
                index=index,
                address="00:00:00:00:00:00",
                manufacturer="1521",
                device_path="devices/usb1/1-3/2fe3:000b",
                vid="2fe3",
                pid="000b",
            )
        )

    def build(self) -> Path:
        """Build the fake sysfs tree and return the bluetooth path."""
        bt_path = self.base_path / "sys" / "class" / "bluetooth"
        bt_path.mkdir(parents=True)

        for adapter in self.adapters:
            self._build_adapter(bt_path, adapter)

        return bt_path

    def _build_adapter(self, bt_path: Path, spec: AdapterSpec) -> None:
        """Build a single adapter's sysfs structure."""
        hci_path = bt_path / spec.index
        hci_path.mkdir()

        # Write address file
        (hci_path / "address").write_text(spec.address + "\n")

        # Write type
        (hci_path / "type").write_text(spec.type_ + "\n")

        # Write manufacturer if specified
        if spec.manufacturer:
            (hci_path / "manufacturer").write_text(spec.manufacturer + "\n")

        # Write extra attributes
        for attr, value in spec.extra_attrs.items():
            (hci_path / attr).write_text(value + "\n")

        # Create device symlink for USB detection
        if spec.device_path:
            device_target = self.base_path / spec.device_path
            device_target.mkdir(parents=True, exist_ok=True)
            (hci_path / "device").symlink_to(device_target)

            # Add USB info if specified
            if spec.vid and spec.pid:
                (device_target / "idVendor").write_text(spec.vid)
                (device_target / "idProduct").write_text(spec.pid)
            if spec.serial:
                (device_target / "serial").write_text(spec.serial)


@pytest.fixture
def sysfs_fixture(tmp_path: Path):
    """Pytest fixture that returns a SysfsBuilder.

    Usage:
        def test_something(sysfs_fixture):
            builder = sysfs_fixture
            bt_path = builder.add_usb_adapter().build()
            # ... test code ...
    """
    return SysfsBuilder(tmp_path)


@pytest.fixture
def sysfs_one_adapter(tmp_path: Path) -> Path:
    """Pre-built sysfs with one working USB adapter."""
    builder = SysfsBuilder(tmp_path)
    return builder.add_usb_adapter(
        index="hci0",
        address="AA:BB:CC:DD:EE:FF",
        vid="0bda",
        pid="8771",
        serial="BRAT001",
    ).build()


@pytest.fixture
def sysfs_two_adapters(tmp_path: Path) -> Path:
    """Pre-built sysfs with two USB adapters."""
    builder = SysfsBuilder(tmp_path)
    builder.add_usb_adapter(
        index="hci0",
        address="AA:BB:CC:DD:EE:FF",
        vid="0bda",
        pid="8771",
        serial="BRAT001",
    )
    builder.add_usb_adapter(
        index="hci1",
        address="11:22:33:44:55:66",
        vid="0bda",
        pid="8771",
        serial="BRAT002",
    )
    return builder.build()


@pytest.fixture
def sysfs_zephyr_adapter(tmp_path: Path) -> Path:
    """Pre-built sysfs with a Zephyr nRF52840 adapter (zero address)."""
    builder = SysfsBuilder(tmp_path)
    return builder.add_zephyr_adapter(index="hci0").build()
