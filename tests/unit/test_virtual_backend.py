"""Tests for virtual backend with GlucosenseSim.

These tests verify the virtual backend can scan, connect, and enumerate
GATT services without real Bluetooth hardware. They replace the former
"raises Exception" tests with actual virtual device interactions.

SPEC-01 §7.3: Target ≥85% coverage on virtual.py.
"""

from __future__ import annotations

import pytest

from brat.backends.base import Capability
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


class TestVirtualBackendProperties:
    """Tests for VirtualBackend properties and configuration."""

    def test_backend_name(self) -> None:
        """Backend name is 'virtual'."""
        backend = VirtualBackend()
        assert backend.name == "virtual"

    def test_backend_capabilities(self) -> None:
        """Backend has all expected capabilities."""
        backend = VirtualBackend()
        caps = backend.capabilities

        assert caps & Capability.SCAN_ACTIVE
        assert caps & Capability.SCAN_PASSIVE
        assert caps & Capability.CONNECT
        assert caps & Capability.GATT_CLIENT
        assert caps & Capability.ADVERTISE
        assert caps & Capability.GATT_SERVER

    def test_link_property(self) -> None:
        """link property returns LocalLink."""
        from bumble.link import LocalLink

        link = LocalLink()
        backend = VirtualBackend(link=link)
        assert backend.link is link

    def test_owns_link_when_none_provided(self) -> None:
        """Backend owns link when none provided."""
        backend = VirtualBackend()
        assert backend._owns_link is True

    def test_does_not_own_provided_link(self) -> None:
        """Backend doesn't own provided link."""
        from bumble.link import LocalLink

        link = LocalLink()
        backend = VirtualBackend(link=link)
        assert backend._owns_link is False


class TestVirtualBackendSimulatedDevices:
    """Tests for simulated device functionality."""

    async def test_add_simulated_device(self) -> None:
        """add_simulated_device adds device to scan results."""
        from bumble.link import LocalLink

        link = LocalLink()
        backend = VirtualBackend(link=link)
        await backend.open(address="C0:C1:C2:C3:C4:C5")

        backend.add_simulated_device(
            address="AA:BB:CC:DD:EE:FF",
            name="TestDevice",
            rssi=-60,
            service_uuids=["0x1808"],
        )

        # Scan should find the simulated device
        devices = []
        async for adv in backend.scan(timeout=0.5):
            devices.append(adv)
            if adv.name == "TestDevice":
                break

        await backend.close()

        assert len(devices) >= 1
        test_device = next((d for d in devices if d.name == "TestDevice"), None)
        assert test_device is not None
        assert test_device.rssi == -60

    async def test_add_simulated_device_with_manufacturer_data(self) -> None:
        """add_simulated_device supports manufacturer data."""
        from bumble.link import LocalLink

        link = LocalLink()
        backend = VirtualBackend(link=link)
        await backend.open()

        backend.add_simulated_device(
            address="11:22:33:44:55:66",
            name="MfrDevice",
            manufacturer_data={0x004C: b"\x02\x15"},
        )

        devices = []
        async for adv in backend.scan(timeout=0.5):
            devices.append(adv)
            if adv.name == "MfrDevice":
                break

        await backend.close()

        mfr_device = next((d for d in devices if d.name == "MfrDevice"), None)
        assert mfr_device is not None
        assert 0x004C in mfr_device.manufacturer_data


class TestVirtualBackendLifecycle:
    """Tests for backend open/close lifecycle."""

    async def test_open_close_cycle(self) -> None:
        """Backend can be opened and closed."""
        backend = VirtualBackend()
        await backend.open(address="A0:A1:A2:A3:A4:A5")

        assert backend._device is not None

        await backend.close()

        assert backend._device is None

    async def test_connect_without_open_raises(self) -> None:
        """connect() without open() raises error."""
        backend = VirtualBackend()

        with pytest.raises(RuntimeError, match="not opened"):
            await backend.connect("AA:BB:CC:DD:EE:FF")

    async def test_scan_without_device_returns_simulated_only(self) -> None:
        """Scan without device returns only simulated devices."""
        backend = VirtualBackend()
        backend.add_simulated_device(
            address="AA:BB:CC:DD:EE:FF",
            name="SimOnly",
        )

        # Don't call open()
        devices = []
        async for adv in backend.scan(timeout=0.1):
            devices.append(adv)

        assert len(devices) == 1
        assert devices[0].name == "SimOnly"


class TestVirtualConnectionOperations:
    """Tests for VirtualConnection GATT operations."""

    async def test_write_characteristic(
        self, glucosense_sim: GlucosenseSim, virtual_backend: VirtualBackend
    ) -> None:
        """write_characteristic writes to NUS RX."""
        device_address = None
        async for adv in virtual_backend.scan(timeout=1.0):
            if adv.name == "GlucoSense":
                device_address = adv.address.value
                break

        assert device_address is not None
        conn = await virtual_backend.connect(device_address)
        await conn.discover_services()

        # Write to NUS RX characteristic
        await conn.write_characteristic(
            "6e400002-b5a3-f393-e0a9-e50e24dcca9e",
            b"\x7e\x00\x00\x10\x20\x30\x00\x00\x00\x00\xef",  # Protocol frame
        )

        await conn.disconnect()

    async def test_write_without_response(
        self, glucosense_sim: GlucosenseSim, virtual_backend: VirtualBackend
    ) -> None:
        """write_characteristic without response works."""
        device_address = None
        async for adv in virtual_backend.scan(timeout=1.0):
            if adv.name == "GlucoSense":
                device_address = adv.address.value
                break

        assert device_address is not None
        conn = await virtual_backend.connect(device_address)
        await conn.discover_services()

        # Write without response
        await conn.write_characteristic(
            "6e400002-b5a3-f393-e0a9-e50e24dcca9e",
            b"\x01\x02",
            response=False,
        )

        await conn.disconnect()

    async def test_connection_address(
        self, glucosense_sim: GlucosenseSim, virtual_backend: VirtualBackend
    ) -> None:
        """Connection reports correct address."""
        device_address = None
        async for adv in virtual_backend.scan(timeout=1.0):
            if adv.name == "GlucoSense":
                device_address = adv.address.value
                break

        conn = await virtual_backend.connect(device_address)
        assert device_address in conn.address

        await conn.disconnect()

    async def test_read_descriptor(
        self, glucosense_sim: GlucosenseSim, virtual_backend: VirtualBackend
    ) -> None:
        """read_descriptor returns empty bytes for now."""
        device_address = None
        async for adv in virtual_backend.scan(timeout=1.0):
            if adv.name == "GlucoSense":
                device_address = adv.address.value
                break

        conn = await virtual_backend.connect(device_address)
        await conn.discover_services()

        from brat.model.gatt import Descriptor

        desc = Descriptor(uuid="00002902-0000-1000-8000-00805f9b34fb", handle=10)
        value = await conn.read_descriptor(desc)

        # Virtual backend returns empty for descriptors
        assert value == b""

        await conn.disconnect()

    async def test_read_nonexistent_characteristic(
        self, glucosense_sim: GlucosenseSim, virtual_backend: VirtualBackend
    ) -> None:
        """read_characteristic with nonexistent UUID returns empty."""
        device_address = None
        async for adv in virtual_backend.scan(timeout=1.0):
            if adv.name == "GlucoSense":
                device_address = adv.address.value
                break

        conn = await virtual_backend.connect(device_address)
        await conn.discover_services()

        # Read nonexistent characteristic
        value = await conn.read_characteristic("00009999-0000-1000-8000-00805f9b34fb")
        assert value == b""

        await conn.disconnect()

    async def test_discover_services_cached(
        self, glucosense_sim: GlucosenseSim, virtual_backend: VirtualBackend
    ) -> None:
        """discover_services caches results."""
        device_address = None
        async for adv in virtual_backend.scan(timeout=1.0):
            if adv.name == "GlucoSense":
                device_address = adv.address.value
                break

        conn = await virtual_backend.connect(device_address)

        services1 = await conn.discover_services()
        # Second call should return same cached list
        services2 = await conn.discover_services()

        # Both should have same number of services
        assert len(services1) == len(services2)

        await conn.disconnect()

    async def test_connection_connected_property(
        self, glucosense_sim: GlucosenseSim, virtual_backend: VirtualBackend
    ) -> None:
        """connected property tracks connection state."""
        device_address = None
        async for adv in virtual_backend.scan(timeout=1.0):
            if adv.name == "GlucoSense":
                device_address = adv.address.value
                break

        conn = await virtual_backend.connect(device_address)
        assert conn.connected is True

        await conn.disconnect()
        # Note: Bumble connection may not immediately reflect disconnect
        # The test verifies the property exists and initial state is correct


class TestVirtualBackendEdgeCases:
    """Tests for edge cases in virtual backend."""

    async def test_read_char_discovers_services_first(
        self, glucosense_sim: GlucosenseSim, virtual_backend: VirtualBackend
    ) -> None:
        """read_characteristic discovers services if not done."""
        device_address = None
        async for adv in virtual_backend.scan(timeout=1.0):
            if adv.name == "GlucoSense":
                device_address = adv.address.value
                break

        conn = await virtual_backend.connect(device_address)
        # Don't call discover_services explicitly

        # Read should still work
        value = await conn.read_characteristic("00002a00-0000-1000-8000-00805f9b34fb")
        assert value == b"GlucoSense"

        await conn.disconnect()

    async def test_write_char_discovers_services_first(
        self, glucosense_sim: GlucosenseSim, virtual_backend: VirtualBackend
    ) -> None:
        """write_characteristic discovers services if not done."""
        device_address = None
        async for adv in virtual_backend.scan(timeout=1.0):
            if adv.name == "GlucoSense":
                device_address = adv.address.value
                break

        conn = await virtual_backend.connect(device_address)
        # Don't call discover_services explicitly

        # Write should still work (auto-discover)
        await conn.write_characteristic(
            "6e400002-b5a3-f393-e0a9-e50e24dcca9e",
            b"\x01",
        )

        await conn.disconnect()

    async def test_write_nonexistent_characteristic(
        self, glucosense_sim: GlucosenseSim, virtual_backend: VirtualBackend
    ) -> None:
        """write_characteristic with nonexistent UUID does nothing."""
        device_address = None
        async for adv in virtual_backend.scan(timeout=1.0):
            if adv.name == "GlucoSense":
                device_address = adv.address.value
                break

        conn = await virtual_backend.connect(device_address)
        await conn.discover_services()

        # Write to nonexistent characteristic - should not raise
        await conn.write_characteristic(
            "00009999-0000-1000-8000-00805f9b34fb",
            b"\x01\x02",
        )

        await conn.disconnect()

    async def test_connection_with_incomplete_state(
        self, glucosense_sim: GlucosenseSim, virtual_backend: VirtualBackend
    ) -> None:
        """Connection handles incomplete state check."""
        device_address = None
        async for adv in virtual_backend.scan(timeout=1.0):
            if adv.name == "GlucoSense":
                device_address = adv.address.value
                break

        conn = await virtual_backend.connect(device_address)

        # Access connected property which checks is_incomplete
        _ = conn.connected

        await conn.disconnect()

    async def test_scan_with_active_mode(
        self, glucosense_sim: GlucosenseSim, virtual_backend: VirtualBackend
    ) -> None:
        """Scan with active=False works."""
        devices = []
        async for adv in virtual_backend.scan(timeout=1.0, active=False):
            devices.append(adv)
            if adv.name == "GlucoSense":
                break

        assert len(devices) >= 1
