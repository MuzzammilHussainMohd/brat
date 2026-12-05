"""GlucoSense simulated device for testing.

Implements the glucosense profile from profiles/glucosense.yaml as a
Bumble GATT server that can be scanned, connected to, and enumerated.

The device responds to the glucosense-7e protocol commands with valid
CRC-checked responses.
"""

from __future__ import annotations

import asyncio
import struct
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from bumble.device import Device as BumbleDevice
    from bumble.link import LocalLink


# UUIDs from glucosense.yaml
NUS_SERVICE_UUID = "6e400001-b5a3-f393-e0a9-e50e24dcca9e"
NUS_TX_UUID = "6e400003-b5a3-f393-e0a9-e50e24dcca9e"
NUS_RX_UUID = "6e400002-b5a3-f393-e0a9-e50e24dcca9e"
GLUCOSE_SERVICE_UUID = "00001808-0000-1000-8000-00805f9b34fb"
GLUCOSE_MEASUREMENT_UUID = "00002a18-0000-1000-8000-00805f9b34fb"


def _crc16_modbus(data: bytes) -> int:
    """Calculate CRC-16/MODBUS checksum."""
    crc = 0xFFFF
    for byte in data:
        crc ^= byte
        for _ in range(8):
            if crc & 1:
                crc = (crc >> 1) ^ 0xA001
            else:
                crc >>= 1
    return crc


def _build_response(cmd: int, payload: bytes, direction: int = 1) -> bytes:
    """Build a glucosense-7e protocol response frame.

    Frame format: 7E 00 <dir> 10 20 <cmd> <len:u16be> <payload> <crc16:be> EF
    """
    header = bytes([0x7E, 0x00, direction, 0x10, 0x20, cmd])
    length = struct.pack(">H", len(payload))
    body = header + length + payload
    crc = struct.pack(">H", _crc16_modbus(body))
    return body + crc + bytes([0xEF])


class GlucosenseSim:
    """Simulated GlucoSense device for virtual backend testing.

    Creates a Bumble device with the glucosense GATT profile and
    responds to protocol commands.
    """

    # Protocol command codes
    CMD_STATUS = 0x30
    CMD_HISTORY = 0x40
    CMD_ALARM_SET = 0x20

    def __init__(self, link: LocalLink, address: str = "G1:U2:C3:O4:S5:E6") -> None:
        """Initialize the simulated device.

        Args:
            link: LocalLink to attach to (shared with the client backend).
            address: BLE address for this device.
        """
        self._link = link
        self._address = address
        self._device: BumbleDevice | None = None
        self._controller: Any = None
        self._nus_tx_char: Any = None
        self._connection: Any = None

    @property
    def address(self) -> str:
        return self._address

    async def start(self) -> None:
        """Start the simulated device (power on and start advertising)."""
        from bumble.controller import Controller
        from bumble.core import AdvertisingData
        from bumble.device import Device
        from bumble.host import Host

        self._controller = Controller(
            "glucosense-sim",
            link=self._link,
            public_address=self._address,
        )

        host = Host(
            controller_source=self._controller,
            controller_sink=self._controller,
        )

        self._device = Device(
            name="GlucoSense",
            host=host,
        )

        # Build GATT services matching glucosense.yaml
        services = self._build_gatt_services()
        for service in services:
            self._device.add_service(service)

        await self._device.power_on()

        # Set up advertising data
        advertising_data = AdvertisingData(
            [
                (AdvertisingData.Type.COMPLETE_LOCAL_NAME, b"GlucoSense"),
                (
                    AdvertisingData.Type.COMPLETE_LIST_OF_128_BIT_SERVICE_CLASS_UUIDS,
                    bytes.fromhex(NUS_SERVICE_UUID.replace("-", ""))[::-1],
                ),
            ]
        )

        await self._device.start_advertising(advertising_data=bytes(advertising_data))

    async def stop(self) -> None:
        """Stop the simulated device."""
        if self._device:
            await self._device.stop_advertising()
            await self._device.power_off()
            self._device = None
        self._controller = None

    def _build_gatt_services(self) -> list[Any]:
        """Build GATT services matching the glucosense profile."""
        from bumble.gatt import (
            GATT_APPEARANCE_CHARACTERISTIC,
            GATT_DEVICE_NAME_CHARACTERISTIC,
            GATT_GENERIC_ACCESS_SERVICE,
            Characteristic,
            CharacteristicValue,
            Service,
        )

        services = []

        # Generic Access Service (0x1800)
        services.append(
            Service(
                GATT_GENERIC_ACCESS_SERVICE,
                [
                    Characteristic(
                        GATT_DEVICE_NAME_CHARACTERISTIC,
                        Characteristic.Properties.READ,
                        Characteristic.READABLE,
                        CharacteristicValue(read=lambda _: b"GlucoSense"),
                    ),
                    Characteristic(
                        GATT_APPEARANCE_CHARACTERISTIC,
                        Characteristic.Properties.READ,
                        Characteristic.READABLE,
                        CharacteristicValue(read=lambda _: bytes.fromhex("0000")),
                    ),
                ],
            )
        )

        # Glucose Service (0x1808)
        services.append(
            Service(
                GLUCOSE_SERVICE_UUID,
                [
                    Characteristic(
                        GLUCOSE_MEASUREMENT_UUID,
                        Characteristic.Properties.READ | Characteristic.Properties.NOTIFY,
                        Characteristic.READABLE,
                        CharacteristicValue(read=lambda _: bytes.fromhex("00280100")),
                    ),
                ],
            )
        )

        # Nordic UART Service (NUS)
        self._nus_tx_char = Characteristic(
            NUS_TX_UUID,
            Characteristic.Properties.NOTIFY,
            Characteristic.READABLE,
        )

        nus_rx_char: Characteristic[bytes] = Characteristic(
            NUS_RX_UUID,
            Characteristic.Properties.WRITE | Characteristic.Properties.WRITE_WITHOUT_RESPONSE,
            Characteristic.WRITEABLE,
            CharacteristicValue(write=self._on_nus_rx_write),
        )

        services.append(
            Service(
                NUS_SERVICE_UUID,
                [self._nus_tx_char, nus_rx_char],
            )
        )

        return services

    def _on_nus_rx_write(self, connection: Any, value: bytes) -> None:
        """Handle writes to NUS RX characteristic (protocol commands)."""
        self._connection = connection

        # Parse glucosense-7e frame: 7E 00 <dir> 10 20 <cmd> <len:u16be> <payload> <crc16:be> EF
        if len(value) < 10:
            return
        if value[0] != 0x7E or value[-1] != 0xEF:
            return

        cmd = value[5]
        length = struct.unpack(">H", value[6:8])[0]
        payload = value[8 : 8 + length] if length > 0 else b""

        # Build and send response
        asyncio.get_event_loop().call_soon(
            lambda: asyncio.ensure_future(self._send_response(cmd, payload))
        )

    async def _send_response(self, cmd: int, request_payload: bytes) -> None:
        """Send a protocol response via NUS TX characteristic."""
        if not self._device or not self._nus_tx_char:
            return

        # Build response based on command
        if cmd == self.CMD_STATUS:
            # STATUS response: glucose=120 mg/dL, alarm=0, state=1
            response_payload = struct.pack(">HBB", 120, 0, 1)
        elif cmd == self.CMD_HISTORY:
            # HISTORY response: empty history
            response_payload = b"\x00"
        elif cmd == self.CMD_ALARM_SET:
            # ALARM_SET ack: echo back the alarm value
            response_payload = request_payload[:1] if request_payload else b"\x00"
        else:
            # Unknown command: empty ack
            response_payload = b""

        response = _build_response(cmd, response_payload, direction=1)

        # Notify connected clients
        await self._device.notify_subscribers(self._nus_tx_char, response)
