"""Fake BlueZ D-Bus fixtures for testing adapter discovery and doctor checks.

Mocks D-Bus ObjectManager to return configured adapter information.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
from unittest import mock

import pytest


@dataclass
class FakeDbusVariant:
    """Mimics dbus_fast Variant behavior."""

    value: Any


@dataclass
class FakeAdapterProps:
    """Properties for a fake BlueZ adapter."""

    path: str = "/org/bluez/hci0"
    address: str = "00:11:22:33:44:55"
    address_type: str = "public"
    name: str = "test-adapter"
    powered: bool = True
    discoverable: bool = False
    manufacturer: int = 2  # Intel

    # LEAdvertisingManager1 properties
    can_advertise: bool = True
    active_instances: int = 0
    supported_instances: int = 5
    supported_features: list[str] = field(default_factory=list)
    min_tx_power: int | None = -20
    max_tx_power: int | None = 7
    max_adv_len: int | None = 31

    # GattManager1
    can_serve_gatt: bool = True

    # Additional metadata
    modalias: str = "usb:v8087p0026d0001"
    controller_address: str | None = None  # Same as address if None


def _wrap_props(props: dict) -> dict:
    """Wrap property values in FakeDbusVariant."""
    return {k: FakeDbusVariant(v) for k, v in props.items()}


class FakeBluezDbus:
    """Fake BlueZ D-Bus ObjectManager.

    Returns configured adapters when call_get_managed_objects is called.
    """

    def __init__(self):
        self.adapters: list[FakeAdapterProps] = []
        self._error: str | None = None
        self._connection_error: str | None = None

    def add_adapter(self, **kwargs) -> FakeBluezDbus:
        """Add an adapter with given properties."""
        self.adapters.append(FakeAdapterProps(**kwargs))
        return self

    def add_working_adapter(
        self,
        path: str = "/org/bluez/hci0",
        address: str = "AA:BB:CC:DD:EE:FF",
    ) -> FakeBluezDbus:
        """Add a fully-working adapter."""
        return self.add_adapter(
            path=path,
            address=address,
            powered=True,
            can_advertise=True,
            can_serve_gatt=True,
        )

    def add_zephyr_adapter(
        self,
        path: str = "/org/bluez/hci0",
    ) -> FakeBluezDbus:
        """Add a Zephyr nRF52840 adapter (problematic for peripheral mode)."""
        return self.add_adapter(
            path=path,
            address="F6:EC:34:1D:3C:F0",  # BlueZ-invented address
            powered=True,
            can_advertise=True,
            can_serve_gatt=True,
            manufacturer=1521,  # Zephyr Project
            supported_features=[],
            min_tx_power=0,
            max_tx_power=0,
            controller_address="00:00:00:00:00:00",  # Real controller address
        )

    def set_error(self, error: str) -> FakeBluezDbus:
        """Set error to return instead of adapters."""
        self._error = error
        return self

    def set_connection_error(self, error: str) -> FakeBluezDbus:
        """Set connection error."""
        self._connection_error = error
        return self

    def build_managed_objects(self) -> dict[str, dict[str, dict]]:
        """Build the managed objects dict that ObjectManager returns."""
        result = {}

        for adapter in self.adapters:
            path = adapter.path
            ifaces: dict[str, dict] = {}

            # Adapter1 interface
            adapter1_props = {
                "Address": adapter.address,
                "AddressType": adapter.address_type,
                "Name": adapter.name,
                "Powered": adapter.powered,
                "Discoverable": adapter.discoverable,
                "Manufacturer": adapter.manufacturer,
                "Modalias": adapter.modalias,
            }
            ifaces["org.bluez.Adapter1"] = _wrap_props(adapter1_props)

            # LEAdvertisingManager1 interface (optional)
            if adapter.can_advertise:
                caps = {}
                if adapter.min_tx_power is not None:
                    caps["MinTxPower"] = adapter.min_tx_power
                if adapter.max_tx_power is not None:
                    caps["MaxTxPower"] = adapter.max_tx_power
                if adapter.max_adv_len is not None:
                    caps["MaxAdvLen"] = adapter.max_adv_len

                adv_props = {
                    "ActiveInstances": adapter.active_instances,
                    "SupportedInstances": adapter.supported_instances,
                    "SupportedFeatures": adapter.supported_features,
                    "SupportedCapabilities": _wrap_props(caps),
                }
                ifaces["org.bluez.LEAdvertisingManager1"] = _wrap_props(adv_props)

            # GattManager1 interface (optional)
            if adapter.can_serve_gatt:
                ifaces["org.bluez.GattManager1"] = {}

            result[path] = ifaces

        return result

    async def get_adapters(self) -> tuple[list[dict], str | None]:
        """Mock implementation matching _bluez_adapters() return type."""
        if self._connection_error:
            return [], f"cannot reach the system bus: {self._connection_error}"
        if self._error:
            return [], f"org.bluez unavailable: {self._error}"

        managed = self.build_managed_objects()
        adapters = []

        for path, ifaces in managed.items():
            if "org.bluez.Adapter1" not in ifaces:
                continue

            props = ifaces["org.bluez.Adapter1"]

            def _v(key, default=None):
                item = props.get(key)
                return item.value if hasattr(item, "value") else (item or default)

            adv_props = ifaces.get("org.bluez.LEAdvertisingManager1", {})

            def _av(key, default=None):
                item = adv_props.get(key)
                return item.value if hasattr(item, "value") else (item or default)

            caps = _av("SupportedCapabilities", {}) or {}

            def _cap(key, default=None):
                item = caps.get(key)
                return item.value if hasattr(item, "value") else (item or default)

            name = path.rsplit("/", 1)[-1]
            adapter_data = self.adapters[[a.path for a in self.adapters].index(path)]
            controller_addr = adapter_data.controller_address or _v("Address", "?")

            adapters.append(
                {
                    "path": path,
                    "name": name,
                    "address": _v("Address", "?"),
                    "controller_address": controller_addr,
                    "address_type": _v("AddressType", "?"),
                    "manufacturer": _v("Manufacturer", None),
                    "modalias": _v("Modalias", ""),
                    "powered": bool(_v("Powered", False)),
                    "discoverable": bool(_v("Discoverable", False)),
                    "can_advertise": "org.bluez.LEAdvertisingManager1" in ifaces,
                    "can_serve_gatt": "org.bluez.GattManager1" in ifaces,
                    "active_instances": _av("ActiveInstances", 0),
                    "supported_instances": _av("SupportedInstances", 0),
                    "supported_features": list(_av("SupportedFeatures", []) or []),
                    "min_tx_power": _cap("MinTxPower", None),
                    "max_tx_power": _cap("MaxTxPower", None),
                    "max_adv_len": _cap("MaxAdvLen", None),
                }
            )

        return adapters, None


@pytest.fixture
def fake_dbus_fixture():
    """Pytest fixture that returns a FakeBluezDbus builder.

    Usage:
        def test_something(fake_dbus_fixture):
            fake = fake_dbus_fixture
            fake.add_working_adapter()
            # Patch _bluez_adapters to use fake.get_adapters
    """
    return FakeBluezDbus()


@pytest.fixture
def fake_dbus_one_adapter():
    """Pre-configured fake D-Bus with one working adapter."""
    fake = FakeBluezDbus()
    fake.add_working_adapter()
    return fake


@pytest.fixture
def fake_dbus_zephyr():
    """Pre-configured fake D-Bus with a Zephyr adapter."""
    fake = FakeBluezDbus()
    fake.add_zephyr_adapter()
    return fake


def patch_bluez_adapters(fake: FakeBluezDbus):
    """Create a patch for _bluez_adapters."""
    return mock.patch(
        "brat.commands.doctor._bluez_adapters",
        return_value=fake.get_adapters(),
    )
