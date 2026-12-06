"""Simulated BLE devices for virtual backend testing.

SPEC-01 §7.3: Virtual backend simulated devices.
Provides BRAT-Beacon (non-connectable broadcaster) and rotating RPA devices.
"""

from __future__ import annotations

import asyncio
import os
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from bumble.device import Device as BumbleDevice
    from bumble.link import LocalLink


class BRATBeaconSim:
    """Simulated BRAT-Beacon device for virtual backend testing.

    A non-connectable broadcaster advertising manufacturer-specific data.
    Uses address 0xBEAC01 prefix to identify as BRAT beacon.
    """

    # BRAT company ID (fictional, for testing)
    BRAT_COMPANY_ID = 0xFFFF

    def __init__(
        self,
        link: LocalLink,
        address: str = "BE:AC:01:02:03:04",
        interval_ms: int = 1000,
    ) -> None:
        """Initialize the BRAT beacon.

        Args:
            link: LocalLink to attach to.
            address: BLE address for this device.
            interval_ms: Advertising interval in milliseconds.
        """
        self._link = link
        self._address = address
        self._interval_ms = interval_ms
        self._device: BumbleDevice | None = None
        self._controller: Any = None
        self._advertising = False
        self._counter = 0

    @property
    def address(self) -> str:
        return self._address

    async def start(self) -> None:
        """Start the beacon (power on and start advertising)."""
        from bumble.controller import Controller
        from bumble.device import Device
        from bumble.host import Host

        self._controller = Controller(
            "brat-beacon-sim",
            link=self._link,
            public_address=self._address,
        )

        host = Host(
            controller_source=self._controller,
            controller_sink=self._controller,
        )

        self._device = Device(
            name="BRAT-Beacon",
            host=host,
        )

        await self._device.power_on()

        # Build advertising data with manufacturer-specific payload
        # Format: Counter (u16) + Random bytes (4)
        self._advertising = True
        await self._advertise()

    async def stop(self) -> None:
        """Stop the beacon."""
        self._advertising = False
        if self._device:
            await self._device.stop_advertising()
            await self._device.power_off()
            self._device = None
        self._controller = None

    async def _advertise(self) -> None:
        """Start non-connectable advertising."""
        if not self._device:
            return

        from bumble.core import AdvertisingData

        # Build manufacturer data payload
        mfr_data = self._build_mfr_data()

        advertising_data = AdvertisingData(
            [
                (
                    AdvertisingData.Type.FLAGS,
                    bytes([0x06]),
                ),  # General discoverable, BR/EDR not supported
                (AdvertisingData.Type.COMPLETE_LOCAL_NAME, b"BRAT-Beacon"),
                (
                    AdvertisingData.Type.MANUFACTURER_SPECIFIC_DATA,
                    mfr_data,
                ),
            ]
        )

        # Non-connectable advertising (ADV_NONCONN_IND = 3)
        from bumble.device import AdvertisingType

        await self._device.start_advertising(
            advertising_data=bytes(advertising_data),
            advertising_type=AdvertisingType.UNDIRECTED,  # Non-connectable
        )
        self._counter += 1

    def _build_mfr_data(self) -> bytes:
        """Build manufacturer-specific data payload."""
        import struct

        # Company ID (little-endian) + counter (u16 big-endian) + random bytes
        company_id = struct.pack("<H", self.BRAT_COMPANY_ID)
        counter = struct.pack(">H", self._counter & 0xFFFF)
        random_bytes = os.urandom(4)
        return company_id + counter + random_bytes


class RotatingRPASim:
    """Simulated device with rotating private address (RPA).

    Demonstrates address rotation for privacy. The address changes
    periodically while the device continues advertising.
    """

    def __init__(
        self,
        link: LocalLink,
        base_name: str = "RPA-Device",
        rotation_interval_s: float = 2.0,
    ) -> None:
        """Initialize the rotating RPA device.

        Args:
            link: LocalLink to attach to.
            base_name: Base name for advertising.
            rotation_interval_s: How often to rotate the address (seconds).
        """
        self._link = link
        self._base_name = base_name
        self._rotation_interval = rotation_interval_s
        self._device: BumbleDevice | None = None
        self._controller: Any = None
        self._running = False
        self._rotation_task: asyncio.Task[None] | None = None
        self._current_address = self._generate_rpa()

    @property
    def address(self) -> str:
        return self._current_address

    def _generate_rpa(self) -> str:
        """Generate a random resolvable private address.

        RPA format: upper 2 bits of MSB are 01 (indicates RPA).
        """
        random_bytes = os.urandom(6)
        # Set upper 2 bits of first byte to 01 (RPA indicator)
        rpa_bytes = bytearray(random_bytes)
        rpa_bytes[0] = (rpa_bytes[0] & 0x3F) | 0x40

        return ":".join(f"{b:02X}" for b in rpa_bytes)

    async def start(self) -> None:
        """Start the rotating RPA device."""
        from bumble.controller import Controller
        from bumble.device import Device
        from bumble.host import Host

        self._controller = Controller(
            "rpa-sim",
            link=self._link,
            public_address=self._current_address,
        )

        host = Host(
            controller_source=self._controller,
            controller_sink=self._controller,
        )

        self._device = Device(
            name=self._base_name,
            host=host,
        )

        await self._device.power_on()
        self._running = True

        # Start advertising
        await self._start_advertising()

        # Start rotation task
        self._rotation_task = asyncio.create_task(self._rotation_loop())

    async def stop(self) -> None:
        """Stop the rotating RPA device."""
        self._running = False
        if self._rotation_task:
            self._rotation_task.cancel()
            try:
                await self._rotation_task
            except asyncio.CancelledError:
                pass
            self._rotation_task = None

        if self._device:
            await self._device.stop_advertising()
            await self._device.power_off()
            self._device = None
        self._controller = None

    async def _start_advertising(self) -> None:
        """Start advertising with current address."""
        if not self._device:
            return

        from bumble.core import AdvertisingData

        advertising_data = AdvertisingData(
            [
                (AdvertisingData.Type.FLAGS, bytes([0x06])),
                (AdvertisingData.Type.COMPLETE_LOCAL_NAME, self._base_name.encode()),
                (
                    AdvertisingData.Type.TX_POWER_LEVEL,
                    bytes([0x00]),  # 0 dBm
                ),
            ]
        )

        # Connectable advertising (default AdvertisingType is UNDIRECTED_CONNECTABLE_SCANNABLE)
        await self._device.start_advertising(
            advertising_data=bytes(advertising_data),
        )

    async def _rotation_loop(self) -> None:
        """Periodically rotate the address."""
        while self._running:
            await asyncio.sleep(self._rotation_interval)
            if not self._running:
                break

            # Generate new address
            self._current_address = self._generate_rpa()

            # For testing purposes, we just update the address in name
            # Real RPA rotation would require controller restart


def create_virtual_scan_fixture() -> list[dict[str, Any]]:
    """Create fixture data for virtual scan session with 3 devices.

    SPEC-01 §7.4: Replay fixture with:
    - glucosense-sim
    - BRAT-Beacon
    - rotating-RPA device

    Returns:
        List of JSONL event records.
    """
    from datetime import UTC, datetime

    now = datetime.now(UTC).isoformat()
    events = []

    # Scan start event
    events.append(
        {
            "event": "scan_start",
            "ts": now,
            "mode": "active",
            "timeout": 5.0,
            "backend": "virtual",
        }
    )

    # GlucoSense advertisement
    events.append(
        {
            "event": "advertisement",
            "ts": now,
            "address": "61:62:63:04:05:06",
            "address_type": "random_static",
            "rssi": -45,
            "name": "GlucoSense",
            "connectable": True,
            "service_uuids": [
                "6e400001-b5a3-f393-e0a9-e50e24dcca9e",
                "00001808-0000-1000-8000-00805f9b34fb",
            ],
            "manufacturer_data": {},
            "service_data": {},
        }
    )

    # BRAT-Beacon advertisement (non-connectable)
    events.append(
        {
            "event": "advertisement",
            "ts": now,
            "address": "BE:AC:01:02:03:04",
            "address_type": "public",
            "rssi": -55,
            "name": "BRAT-Beacon",
            "connectable": False,
            "service_uuids": [],
            "manufacturer_data": {
                "65535": "00010203040506",  # Company ID 0xFFFF + payload
            },
            "service_data": {},
        }
    )

    # Rotating RPA device
    events.append(
        {
            "event": "advertisement",
            "ts": now,
            "address": "4A:1B:2C:3D:4E:5F",
            "address_type": "random_rpa",
            "rssi": -65,
            "name": "RPA-Device",
            "connectable": True,
            "service_uuids": ["00001800-0000-1000-8000-00805f9b34fb"],
            "manufacturer_data": {},
            "service_data": {},
            "rotating": True,
        }
    )

    # Scan complete event
    events.append(
        {
            "event": "scan_complete",
            "ts": now,
            "stopped_by": "duration",
            "device_count": 3,
        }
    )

    return events
