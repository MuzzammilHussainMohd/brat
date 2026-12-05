"""Tests for virtual backend with GlucosenseSim.

These tests verify the virtual backend can scan, connect, and enumerate
GATT services without real Bluetooth hardware. They replace the former
"raises Exception" tests with actual virtual device interactions.
"""

from __future__ import annotations

import pytest

from brat.backends.glucosense_sim import GlucosenseSim
from brat.backends.virtual import VirtualBackend


@pytest.fixture
def local_link():
    """Create a shared LocalLink for virtual BLE testing."""
    from bumble.link import LocalLink

    return LocalLink()


@pytest.fixture
async def glucosense_sim(local_link):
    """Start a GlucosenseSim on the shared link."""
    sim = GlucosenseSim(local_link, address="61:62:63:04:05:06")
    await sim.start()
    yield sim
    await sim.stop()


@pytest.fixture
async def virtual_backend(local_link):
    """Create and open a VirtualBackend on the shared link."""
    backend = VirtualBackend(local_link)
    await backend.open(address="C0:C1:C2:C3:C4:C5")
    yield backend
    await backend.close()


class TestVirtualBackendScan:
    """Tests for VirtualBackend scanning."""

    async def test_scan_finds_glucosense_sim(
        self, glucosense_sim: GlucosenseSim, virtual_backend: VirtualBackend
    ) -> None:
        """scan should find the simulated GlucoSense device."""
        devices = []
        async for adv in virtual_backend.scan(timeout=1.0):
            devices.append(adv)
            if adv.name == "GlucoSense":
                break

        assert len(devices) >= 1
        glucosense = next((d for d in devices if d.name == "GlucoSense"), None)
        assert glucosense is not None
        assert glucosense.connectable is True

    async def test_scan_returns_adv_records(
        self, glucosense_sim: GlucosenseSim, virtual_backend: VirtualBackend
    ) -> None:
        """scan should return proper AdvRecord objects."""
        async for adv in virtual_backend.scan(timeout=0.5):
            assert adv.address is not None
            assert adv.address.value is not None
            assert adv.rssi is not None
            break


class TestVirtualBackendConnect:
    """Tests for VirtualBackend connection."""

    async def test_connect_to_glucosense(
        self, glucosense_sim: GlucosenseSim, virtual_backend: VirtualBackend
    ) -> None:
        """connect should establish connection to simulated device."""
        # Find the device first
        device_address = None
        async for adv in virtual_backend.scan(timeout=1.0):
            if adv.name == "GlucoSense":
                device_address = adv.address.value
                break

        assert device_address is not None, "GlucoSense not found in scan"

        conn = await virtual_backend.connect(device_address)
        assert conn.connected is True

        await conn.disconnect()

    async def test_connect_timeout_raises(self, virtual_backend: VirtualBackend) -> None:
        """connect to nonexistent address should timeout."""
        with pytest.raises(TimeoutError, match="timed out"):
            await virtual_backend.connect("FF:FF:FF:FF:FF:FF", timeout=0.5)


class TestVirtualBackendGATT:
    """Tests for VirtualBackend GATT operations."""

    async def test_discover_services_finds_nus(
        self, glucosense_sim: GlucosenseSim, virtual_backend: VirtualBackend
    ) -> None:
        """discover_services should find NUS on GlucoSense."""
        # Scan and connect
        device_address = None
        async for adv in virtual_backend.scan(timeout=1.0):
            if adv.name == "GlucoSense":
                device_address = adv.address.value
                break

        assert device_address is not None
        conn = await virtual_backend.connect(device_address)

        # Discover services
        services = await conn.discover_services()
        assert len(services) > 0

        # Check for Nordic UART Service
        nus_uuid = "6E400001-B5A3-F393-E0A9-E50E24DCCA9E"
        nus = next((s for s in services if nus_uuid in s.uuid.upper()), None)
        assert nus is not None, "NUS service not found"

        await conn.disconnect()

    async def test_discover_services_finds_glucose(
        self, glucosense_sim: GlucosenseSim, virtual_backend: VirtualBackend
    ) -> None:
        """discover_services should find Glucose Service on GlucoSense."""
        device_address = None
        async for adv in virtual_backend.scan(timeout=1.0):
            if adv.name == "GlucoSense":
                device_address = adv.address.value
                break

        assert device_address is not None
        conn = await virtual_backend.connect(device_address)

        services = await conn.discover_services()

        # Check for Glucose Service (0x1808)
        glucose = next((s for s in services if "1808" in s.uuid.upper()), None)
        assert glucose is not None, "Glucose service not found"

        await conn.disconnect()

    async def test_gatt_layout_matches_profile(
        self, glucosense_sim: GlucosenseSim, virtual_backend: VirtualBackend
    ) -> None:
        """GATT layout should match glucosense profile structure."""
        device_address = None
        async for adv in virtual_backend.scan(timeout=1.0):
            if adv.name == "GlucoSense":
                device_address = adv.address.value
                break

        assert device_address is not None
        conn = await virtual_backend.connect(device_address)
        services = await conn.discover_services()

        # Expected service UUIDs from glucosense.yaml
        expected_services = {
            "1800",  # Generic Access
            "1808",  # Glucose
            "6E400001-B5A3-F393-E0A9-E50E24DCCA9E",  # NUS
        }

        found_services = {s.uuid.upper() for s in services}
        # Check that expected services are present (may have more)
        for expected in expected_services:
            assert any(expected.upper() in s.upper() for s in found_services), (
                f"Service {expected} not found"
            )

        await conn.disconnect()


class TestVirtualBackendReadWrite:
    """Tests for VirtualBackend read/write operations."""

    async def test_read_device_name(
        self, glucosense_sim: GlucosenseSim, virtual_backend: VirtualBackend
    ) -> None:
        """read_characteristic should return device name."""
        device_address = None
        async for adv in virtual_backend.scan(timeout=1.0):
            if adv.name == "GlucoSense":
                device_address = adv.address.value
                break

        assert device_address is not None
        conn = await virtual_backend.connect(device_address)
        await conn.discover_services()

        # Read Device Name characteristic (0x2A00)
        value = await conn.read_characteristic("00002a00-0000-1000-8000-00805f9b34fb")
        assert value == b"GlucoSense"

        await conn.disconnect()

    async def test_read_glucose_measurement(
        self, glucosense_sim: GlucosenseSim, virtual_backend: VirtualBackend
    ) -> None:
        """read_characteristic should return glucose measurement."""
        device_address = None
        async for adv in virtual_backend.scan(timeout=2.0):
            if adv.name == "GlucoSense":
                device_address = adv.address.value
                break

        assert device_address is not None, "GlucoSense not found in scan"
        conn = await virtual_backend.connect(device_address)
        await conn.discover_services()

        # Read Glucose Measurement characteristic (0x2A18)
        value = await conn.read_characteristic("00002a18-0000-1000-8000-00805f9b34fb")
        assert len(value) > 0

        await conn.disconnect()
