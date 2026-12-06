"""Tests for BlueZ backend with FakeBleakScanner.

SPEC-01 §7.2: Tests for BlueZ backend using fake Bleak components.
Target coverage: ≥85% on bluez.py.
"""

from __future__ import annotations

import asyncio
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from brat.backends.bluez import (
    BlueZBackend,
    BlueZConnection,
    _bleak_props_to_flags,
    _bleak_to_adv_record,
)
from brat.model.gatt import CharProps


class FakeBLEDevice:
    """Fake bleak BLEDevice for testing."""

    def __init__(
        self,
        address: str = "AA:BB:CC:DD:EE:FF",
        name: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        self.address = address
        self.name = name
        self.details = details or {"props": {"Connectable": True}}


class FakeAdvertisementData:
    """Fake bleak AdvertisementData for testing."""

    def __init__(
        self,
        rssi: int = -50,
        local_name: str | None = None,
        manufacturer_data: dict[int, bytes] | None = None,
        service_uuids: list[str] | None = None,
        service_data: dict[str, bytes] | None = None,
        tx_power: int | None = None,
    ) -> None:
        self.rssi = rssi
        self.local_name = local_name
        self.manufacturer_data = manufacturer_data or {}
        self.service_uuids = service_uuids or []
        self.service_data = service_data or {}
        self.tx_power = tx_power


class FakeBleakScanner:
    """Fake BleakScanner for testing without real hardware."""

    def __init__(
        self,
        detection_callback: Any = None,
        adapter: str | None = None,
        scanning_mode: str = "active",
    ) -> None:
        self.detection_callback = detection_callback
        self.adapter = adapter
        self.scanning_mode = scanning_mode
        self._devices: list[tuple[FakeBLEDevice, FakeAdvertisementData]] = []
        self._running = False

    def add_device(
        self,
        device: FakeBLEDevice,
        adv_data: FakeAdvertisementData,
    ) -> None:
        """Add a fake device that will be discovered."""
        self._devices.append((device, adv_data))

    async def __aenter__(self) -> FakeBleakScanner:
        self._running = True
        # Trigger callbacks for pre-added devices
        for device, adv_data in self._devices:
            if self.detection_callback:
                self.detection_callback(device, adv_data)
        return self

    async def __aexit__(self, *args: Any) -> None:
        self._running = False


class FakeBleakGATTCharacteristic:
    """Fake bleak characteristic for testing."""

    def __init__(
        self,
        uuid: str = "00002a00-0000-1000-8000-00805f9b34fb",
        handle: int = 1,
        properties: list[str] | None = None,
        descriptors: list[Any] | None = None,
    ) -> None:
        self.uuid = uuid
        self.handle = handle
        self.properties = properties or ["read"]
        self.descriptors = descriptors or []


class FakeBleakGATTService:
    """Fake bleak service for testing."""

    def __init__(
        self,
        uuid: str = "00001800-0000-1000-8000-00805f9b34fb",
        handle: int = 1,
        characteristics: list[FakeBleakGATTCharacteristic] | None = None,
    ) -> None:
        self.uuid = uuid
        self.handle = handle
        self.characteristics = characteristics or []


class FakeBleakClient:
    """Fake BleakClient for testing."""

    def __init__(
        self,
        address: str,
        adapter: str | None = None,
        timeout: float = 10.0,
    ) -> None:
        self.address = address
        self._adapter = adapter
        self._timeout = timeout
        self._connected = False
        self._services: list[FakeBleakGATTService] = []
        self._char_values: dict[str, bytes] = {}
        self._notify_callbacks: dict[str, Any] = {}

    @property
    def is_connected(self) -> bool:
        return self._connected

    @property
    def services(self) -> list[FakeBleakGATTService]:
        return self._services

    async def connect(self) -> None:
        self._connected = True

    async def disconnect(self) -> None:
        self._connected = False

    async def read_gatt_char(self, uuid: str) -> bytearray:
        return bytearray(self._char_values.get(uuid, b"test_value"))

    async def write_gatt_char(
        self,
        uuid: str,
        data: bytes,
        response: bool = True,
    ) -> None:
        self._char_values[uuid] = data

    async def start_notify(self, uuid: str, callback: Any) -> None:
        self._notify_callbacks[uuid] = callback

    async def stop_notify(self, uuid: str) -> None:
        self._notify_callbacks.pop(uuid, None)

    async def read_gatt_descriptor(self, handle: int) -> bytearray:
        return bytearray(b"\x00\x00")


class TestBleakToAdvRecord:
    """Tests for _bleak_to_adv_record conversion."""

    def test_basic_conversion(self) -> None:
        """Convert basic device and advertisement data."""
        device = FakeBLEDevice(address="AA:BB:CC:DD:EE:FF")
        adv_data = FakeAdvertisementData(rssi=-65, local_name="TestDevice")

        record = _bleak_to_adv_record(device, adv_data)

        assert record.address.value == "AA:BB:CC:DD:EE:FF"
        assert record.rssi == -65
        assert record.name == "TestDevice"

    def test_manufacturer_data_conversion(self) -> None:
        """Convert manufacturer data."""
        device = FakeBLEDevice()
        adv_data = FakeAdvertisementData(manufacturer_data={0x004C: b"\x02\x15\x00\x00"})

        record = _bleak_to_adv_record(device, adv_data)

        assert 0x004C in record.manufacturer_data
        assert record.manufacturer_data[0x004C] == b"\x02\x15\x00\x00"

    def test_service_uuid_conversion(self) -> None:
        """Convert service UUIDs."""
        device = FakeBLEDevice()
        adv_data = FakeAdvertisementData(
            service_uuids=["0x1808", "00001800-0000-1000-8000-00805f9b34fb"]
        )

        record = _bleak_to_adv_record(device, adv_data)

        assert len(record.service_uuids) == 2
        assert "0x1808" in record.service_uuids

    def test_service_data_conversion(self) -> None:
        """Convert service data."""
        device = FakeBLEDevice()
        adv_data = FakeAdvertisementData(service_data={"0x1808": b"\x01\x02\x03"})

        record = _bleak_to_adv_record(device, adv_data)

        assert "0x1808" in record.service_data
        assert record.service_data["0x1808"] == b"\x01\x02\x03"

    def test_tx_power_conversion(self) -> None:
        """Convert TX power."""
        device = FakeBLEDevice()
        adv_data = FakeAdvertisementData(tx_power=-10)

        record = _bleak_to_adv_record(device, adv_data)

        assert record.tx_power == -10

    def test_connectable_from_details(self) -> None:
        """Get connectable flag from device details."""
        device = FakeBLEDevice(details={"props": {"Connectable": False}})
        adv_data = FakeAdvertisementData()

        record = _bleak_to_adv_record(device, adv_data)

        assert record.connectable is False

    def test_connectable_no_details(self) -> None:
        """Default to connectable=True when no details."""
        device = FakeBLEDevice()
        device.details = None
        adv_data = FakeAdvertisementData()

        record = _bleak_to_adv_record(device, adv_data)

        assert record.connectable is True


class TestBleakPropsToFlags:
    """Tests for _bleak_props_to_flags conversion."""

    def test_read_property(self) -> None:
        """Convert read property."""
        char = FakeBleakGATTCharacteristic(properties=["read"])
        props = _bleak_props_to_flags(char)
        assert props & CharProps.READ

    def test_write_property(self) -> None:
        """Convert write property."""
        char = FakeBleakGATTCharacteristic(properties=["write"])
        props = _bleak_props_to_flags(char)
        assert props & CharProps.WRITE

    def test_write_no_response_property(self) -> None:
        """Convert write-without-response property."""
        char = FakeBleakGATTCharacteristic(properties=["write-without-response"])
        props = _bleak_props_to_flags(char)
        assert props & CharProps.WRITE_NO_RESPONSE

    def test_notify_property(self) -> None:
        """Convert notify property."""
        char = FakeBleakGATTCharacteristic(properties=["notify"])
        props = _bleak_props_to_flags(char)
        assert props & CharProps.NOTIFY

    def test_indicate_property(self) -> None:
        """Convert indicate property."""
        char = FakeBleakGATTCharacteristic(properties=["indicate"])
        props = _bleak_props_to_flags(char)
        assert props & CharProps.INDICATE

    def test_broadcast_property(self) -> None:
        """Convert broadcast property."""
        char = FakeBleakGATTCharacteristic(properties=["broadcast"])
        props = _bleak_props_to_flags(char)
        assert props & CharProps.BROADCAST

    def test_auth_signed_write_property(self) -> None:
        """Convert authenticated-signed-writes property."""
        char = FakeBleakGATTCharacteristic(properties=["authenticated-signed-writes"])
        props = _bleak_props_to_flags(char)
        assert props & CharProps.AUTH_SIGNED_WRITE

    def test_extended_property(self) -> None:
        """Convert extended-properties property."""
        char = FakeBleakGATTCharacteristic(properties=["extended-properties"])
        props = _bleak_props_to_flags(char)
        assert props & CharProps.EXTENDED

    def test_multiple_properties(self) -> None:
        """Convert multiple properties."""
        char = FakeBleakGATTCharacteristic(properties=["read", "write", "notify"])
        props = _bleak_props_to_flags(char)
        assert props & CharProps.READ
        assert props & CharProps.WRITE
        assert props & CharProps.NOTIFY


class TestBlueZBackend:
    """Tests for BlueZBackend."""

    def test_name(self) -> None:
        """Backend name is bluez."""
        backend = BlueZBackend()
        assert backend.name == "bluez"

    def test_capabilities(self) -> None:
        """Backend has expected capabilities."""
        from brat.backends.base import Capability

        backend = BlueZBackend()
        caps = backend.capabilities

        assert caps & Capability.SCAN_ACTIVE
        assert caps & Capability.SCAN_PASSIVE
        assert caps & Capability.CONNECT
        assert caps & Capability.GATT_CLIENT
        assert caps & Capability.RECORD

    @pytest.mark.asyncio
    async def test_open_with_adapter(self) -> None:
        """open() sets adapter."""
        from brat.model.adapter import AdapterInfo
        from brat.model.address import AddressType, BdAddr

        backend = BlueZBackend()
        adapter = AdapterInfo(
            index="hci0",
            stable_id="hci0",
            address=BdAddr(value="AA:BB:CC:DD:EE:FF", type=AddressType.PUBLIC),
            powered=True,
        )

        await backend.open(adapter)
        assert backend._adapter == "hci0"

    @pytest.mark.asyncio
    async def test_open_without_adapter(self) -> None:
        """open() without adapter uses default."""
        backend = BlueZBackend()
        await backend.open()
        assert backend._adapter is None

    @pytest.mark.asyncio
    async def test_close_with_recorder(self) -> None:
        """close() closes recorder."""
        recorder = MagicMock()
        backend = BlueZBackend(recorder=recorder)

        await backend.close()

        recorder.close.assert_called_once()

    @pytest.mark.asyncio
    async def test_scan_with_fake_scanner(self) -> None:
        """scan() yields AdvRecords using FakeBleakScanner."""

        class IteratingFakeScanner:
            def __init__(self, devices: list[tuple[FakeBLEDevice, FakeAdvertisementData]]) -> None:
                self._devices = devices
                self.detection_callback = None

            async def __aenter__(self) -> IteratingFakeScanner:
                return self

            async def __aexit__(self, *args: Any) -> None:
                pass

        fake_devices = [
            (
                FakeBLEDevice(address="11:22:33:44:55:66"),
                FakeAdvertisementData(rssi=-55, local_name="FakeDevice"),
            ),
        ]

        def mock_scanner(detection_callback: Any = None, **kwargs: Any) -> IteratingFakeScanner:
            scanner = IteratingFakeScanner(fake_devices)
            scanner.detection_callback = detection_callback

            # Schedule callback to fire the device after scanner starts
            async def fire_callback() -> None:
                await asyncio.sleep(0.01)
                for device, adv_data in fake_devices:
                    detection_callback(device, adv_data)

            asyncio.get_event_loop().create_task(fire_callback())
            return scanner

        backend = BlueZBackend()

        with patch("brat.backends.bluez.BleakScanner", side_effect=mock_scanner):
            records = []
            async for record in backend.scan(timeout=0.5):
                records.append(record)
                break

            assert len(records) == 1
            assert records[0].address.value == "11:22:33:44:55:66"
            assert records[0].name == "FakeDevice"

    @pytest.mark.asyncio
    async def test_scan_records_advertisements(self) -> None:
        """scan() records advertisements when recorder is provided."""

        def mock_scanner(detection_callback: Any = None, **kwargs: Any) -> MagicMock:
            scanner = MagicMock()

            async def aenter(*args: Any) -> MagicMock:
                # Fire callback
                await asyncio.sleep(0.01)
                detection_callback(
                    FakeBLEDevice(),
                    FakeAdvertisementData(local_name="RecordedDevice"),
                )
                return scanner

            scanner.__aenter__ = aenter
            scanner.__aexit__ = AsyncMock(return_value=None)
            return scanner

        recorder = MagicMock()
        backend = BlueZBackend(recorder=recorder)

        with patch("brat.backends.bluez.BleakScanner", side_effect=mock_scanner):
            async for _ in backend.scan(timeout=0.5):
                break

        recorder.record_scan_start.assert_called_once()
        recorder.record_advertisement.assert_called()


class TestBlueZConnection:
    """Tests for BlueZConnection."""

    @pytest.fixture
    def fake_client(self) -> FakeBleakClient:
        """Create a fake Bleak client."""
        client = FakeBleakClient("AA:BB:CC:DD:EE:FF")
        client._connected = True

        # Add fake services
        char = FakeBleakGATTCharacteristic(
            uuid="00002a00-0000-1000-8000-00805f9b34fb",
            handle=2,
            properties=["read"],
            descriptors=[],
        )
        service = FakeBleakGATTService(
            uuid="00001800-0000-1000-8000-00805f9b34fb",
            handle=1,
            characteristics=[char],
        )
        client._services = [service]
        client._char_values["00002a00-0000-1000-8000-00805f9b34fb"] = b"TestDevice"

        return client

    def test_address(self, fake_client: FakeBleakClient) -> None:
        """Connection reports correct address."""
        conn = BlueZConnection(fake_client)
        assert conn.address == "AA:BB:CC:DD:EE:FF"

    def test_connected(self, fake_client: FakeBleakClient) -> None:
        """Connection reports connected status."""
        conn = BlueZConnection(fake_client)
        assert conn.connected is True

        fake_client._connected = False
        assert conn.connected is False

    @pytest.mark.asyncio
    async def test_disconnect(self, fake_client: FakeBleakClient) -> None:
        """disconnect() disconnects the client."""
        conn = BlueZConnection(fake_client)
        await conn.disconnect()
        assert fake_client._connected is False

    @pytest.mark.asyncio
    async def test_disconnect_with_recorder(self, fake_client: FakeBleakClient) -> None:
        """disconnect() records disconnect event."""
        recorder = MagicMock()
        conn = BlueZConnection(fake_client, recorder=recorder)

        await conn.disconnect()

        recorder.record_disconnect.assert_called_once_with("AA:BB:CC:DD:EE:FF")

    @pytest.mark.asyncio
    async def test_discover_services(self, fake_client: FakeBleakClient) -> None:
        """discover_services() returns BRAT Service models."""
        conn = BlueZConnection(fake_client)

        services = await conn.discover_services()

        assert len(services) == 1
        assert services[0].uuid == "00001800-0000-1000-8000-00805f9b34fb"
        assert len(services[0].characteristics) == 1

    @pytest.mark.asyncio
    async def test_discover_services_cached(self, fake_client: FakeBleakClient) -> None:
        """discover_services() caches results."""
        conn = BlueZConnection(fake_client)

        services1 = await conn.discover_services()
        services2 = await conn.discover_services()

        assert services1 is services2

    @pytest.mark.asyncio
    async def test_discover_services_with_recorder(self, fake_client: FakeBleakClient) -> None:
        """discover_services() records services."""
        recorder = MagicMock()
        conn = BlueZConnection(fake_client, recorder=recorder)

        await conn.discover_services()

        recorder.record_services.assert_called_once()

    @pytest.mark.asyncio
    async def test_read_characteristic_by_string(self, fake_client: FakeBleakClient) -> None:
        """read_characteristic() reads by UUID string."""
        conn = BlueZConnection(fake_client)

        value = await conn.read_characteristic("00002a00-0000-1000-8000-00805f9b34fb")

        assert value == b"TestDevice"

    @pytest.mark.asyncio
    async def test_read_characteristic_with_recorder(self, fake_client: FakeBleakClient) -> None:
        """read_characteristic() records read event."""
        recorder = MagicMock()
        conn = BlueZConnection(fake_client, recorder=recorder)

        await conn.read_characteristic("00002a00-0000-1000-8000-00805f9b34fb")

        recorder.record_read.assert_called_once()

    @pytest.mark.asyncio
    async def test_write_characteristic(self, fake_client: FakeBleakClient) -> None:
        """write_characteristic() writes to characteristic."""
        conn = BlueZConnection(fake_client)
        uuid = "00002a00-0000-1000-8000-00805f9b34fb"

        await conn.write_characteristic(uuid, b"NewValue")

        assert fake_client._char_values[uuid] == b"NewValue"

    @pytest.mark.asyncio
    async def test_write_characteristic_with_recorder(self, fake_client: FakeBleakClient) -> None:
        """write_characteristic() records write event."""
        recorder = MagicMock()
        conn = BlueZConnection(fake_client, recorder=recorder)

        await conn.write_characteristic(
            "00002a00-0000-1000-8000-00805f9b34fb",
            b"test",
            response=True,
        )

        recorder.record_write.assert_called_once()

    @pytest.mark.asyncio
    async def test_read_descriptor(self, fake_client: FakeBleakClient) -> None:
        """read_descriptor() reads descriptor value."""
        conn = BlueZConnection(fake_client)
        from brat.model.gatt import Descriptor

        desc = Descriptor(uuid="00002902-0000-1000-8000-00805f9b34fb", handle=3)
        value = await conn.read_descriptor(desc)

        assert value == b"\x00\x00"

    @pytest.mark.asyncio
    async def test_read_descriptor_no_handle_raises(self, fake_client: FakeBleakClient) -> None:
        """read_descriptor() raises when descriptor has no handle."""
        conn = BlueZConnection(fake_client)
        from brat.model.gatt import Descriptor

        desc = Descriptor(uuid="00002902-0000-1000-8000-00805f9b34fb", handle=None)

        with pytest.raises(ValueError, match="no handle"):
            await conn.read_descriptor(desc)

    @pytest.mark.asyncio
    async def test_read_descriptor_by_handle_string(self, fake_client: FakeBleakClient) -> None:
        """read_descriptor() can read by handle as string."""
        conn = BlueZConnection(fake_client)

        value = await conn.read_descriptor("3")

        assert value == b"\x00\x00"


class TestBlueZBackendConnect:
    """Tests for BlueZBackend connect() method."""

    @pytest.mark.asyncio
    async def test_connect_creates_connection(self) -> None:
        """connect() creates a BlueZConnection."""
        fake_client = FakeBleakClient("AA:BB:CC:DD:EE:FF")

        backend = BlueZBackend()

        with patch("brat.backends.bluez.BleakClient", return_value=fake_client):
            conn = await backend.connect("AA:BB:CC:DD:EE:FF")

            assert conn.address == "AA:BB:CC:DD:EE:FF"
            assert conn.connected is True

    @pytest.mark.asyncio
    async def test_connect_records_events(self) -> None:
        """connect() records connect and connected events."""
        fake_client = FakeBleakClient("AA:BB:CC:DD:EE:FF")
        recorder = MagicMock()
        backend = BlueZBackend(recorder=recorder)

        with patch("brat.backends.bluez.BleakClient", return_value=fake_client):
            await backend.connect("AA:BB:CC:DD:EE:FF")

            recorder.record_connect.assert_called_once_with("AA:BB:CC:DD:EE:FF")
            recorder.record_connected.assert_called_once_with("AA:BB:CC:DD:EE:FF")

    @pytest.mark.asyncio
    async def test_connect_uses_adapter(self) -> None:
        """connect() passes adapter to BleakClient."""
        from brat.model.adapter import AdapterInfo
        from brat.model.address import AddressType, BdAddr

        fake_client = FakeBleakClient("AA:BB:CC:DD:EE:FF")
        backend = BlueZBackend()

        adapter = AdapterInfo(
            index="hci1",
            stable_id="hci1",
            address=BdAddr(value="11:22:33:44:55:66", type=AddressType.PUBLIC),
        )
        await backend.open(adapter)

        with patch("brat.backends.bluez.BleakClient", return_value=fake_client) as mock_client:
            await backend.connect("AA:BB:CC:DD:EE:FF")

            mock_client.assert_called_once_with(
                "AA:BB:CC:DD:EE:FF",
                adapter="hci1",
                timeout=10.0,
            )


class TestBlueZConnectionSubscribe:
    """Tests for BlueZConnection subscribe() method."""

    @pytest.fixture
    def subscribable_client(self) -> FakeBleakClient:
        """Create a fake client with notify support."""
        client = FakeBleakClient("AA:BB:CC:DD:EE:FF")
        client._connected = True

        char = FakeBleakGATTCharacteristic(
            uuid="00002a18-0000-1000-8000-00805f9b34fb",
            handle=2,
            properties=["notify"],
        )
        service = FakeBleakGATTService(
            uuid="00001808-0000-1000-8000-00805f9b34fb",
            handle=1,
            characteristics=[char],
        )
        client._services = [service]

        return client

    @pytest.mark.asyncio
    async def test_subscribe_starts_notify(self, subscribable_client: FakeBleakClient) -> None:
        """subscribe() calls start_notify."""
        conn = BlueZConnection(subscribable_client)

        # Start subscription and immediately close it
        async def consume_one() -> bytes | None:
            async for value in conn.subscribe("00002a18-0000-1000-8000-00805f9b34fb"):
                return value
            return None

        # Trigger a notification after a short delay
        async def send_notification() -> None:
            await asyncio.sleep(0.05)
            uuid = "00002a18-0000-1000-8000-00805f9b34fb"
            if uuid in subscribable_client._notify_callbacks:
                subscribable_client._notify_callbacks[uuid](
                    MagicMock(),
                    bytearray(b"\x01\x02"),
                )

        asyncio.get_event_loop().create_task(send_notification())

        result = await asyncio.wait_for(consume_one(), timeout=1.0)
        assert result == b"\x01\x02"

    @pytest.mark.asyncio
    async def test_subscribe_records_notifications(
        self, subscribable_client: FakeBleakClient
    ) -> None:
        """subscribe() records notification events."""
        recorder = MagicMock()
        conn = BlueZConnection(subscribable_client, recorder=recorder)

        async def consume_one() -> bytes | None:
            async for value in conn.subscribe("00002a18-0000-1000-8000-00805f9b34fb"):
                return value
            return None

        async def send_notification() -> None:
            await asyncio.sleep(0.05)
            uuid = "00002a18-0000-1000-8000-00805f9b34fb"
            if uuid in subscribable_client._notify_callbacks:
                subscribable_client._notify_callbacks[uuid](
                    MagicMock(),
                    bytearray(b"\x03\x04"),
                )

        asyncio.get_event_loop().create_task(send_notification())

        await asyncio.wait_for(consume_one(), timeout=1.0)
        recorder.record_notification.assert_called()
