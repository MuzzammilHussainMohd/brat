"""BlueZ backend using bleak for real hardware.

This is the default backend for real BLE operations on Linux.
It wraps bleak to provide a consistent interface.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator
from typing import TYPE_CHECKING

from bleak import BleakClient, BleakScanner
from bleak.backends.characteristic import BleakGATTCharacteristic
from bleak.backends.device import BLEDevice
from bleak.backends.scanner import AdvertisementData

from ..model.address import AddressType, BdAddr
from ..model.device import AdvRecord
from ..model.gatt import Characteristic, CharProps, Descriptor, Service
from .base import Capability, Connection, SessionRecorder

if TYPE_CHECKING:
    from ..model.adapter import AdapterInfo


class BlueZBackend:
    """BlueZ backend via bleak."""

    def __init__(self, recorder: SessionRecorder | None = None) -> None:
        self._adapter: str | None = None
        self._recorder = recorder

    @property
    def capabilities(self) -> Capability:
        return (
            Capability.SCAN_ACTIVE
            | Capability.SCAN_PASSIVE
            | Capability.CONNECT
            | Capability.GATT_CLIENT
            | Capability.RECORD
        )

    @property
    def name(self) -> str:
        return "bluez"

    async def open(self, adapter: AdapterInfo | None = None) -> None:
        if adapter:
            self._adapter = adapter.index

    async def close(self) -> None:
        if self._recorder:
            self._recorder.close()

    async def scan(
        self,
        timeout: float = 10.0,
        active: bool = True,
    ) -> AsyncGenerator[AdvRecord, None]:
        if self._recorder:
            self._recorder.record_scan_start(active, timeout)

        queue: asyncio.Queue[tuple[BLEDevice, AdvertisementData]] = asyncio.Queue()

        def callback(device: BLEDevice, adv_data: AdvertisementData) -> None:
            queue.put_nowait((device, adv_data))

        scanner = BleakScanner(
            detection_callback=callback,
            adapter=self._adapter,
            scanning_mode="active" if active else "passive",
        )

        async with scanner:
            end_time = asyncio.get_event_loop().time() + timeout
            while True:
                remaining = end_time - asyncio.get_event_loop().time()
                if remaining <= 0:
                    break

                try:
                    device, adv_data = await asyncio.wait_for(
                        queue.get(),
                        timeout=min(remaining, 1.0),
                    )
                except TimeoutError:
                    continue

                adv_record = _bleak_to_adv_record(device, adv_data)
                if self._recorder:
                    self._recorder.record_advertisement(adv_record)
                yield adv_record

    async def connect(
        self,
        address: str,
        timeout: float = 10.0,
    ) -> Connection:
        if self._recorder:
            self._recorder.record_connect(address)

        client = BleakClient(address, adapter=self._adapter, timeout=timeout)
        await client.connect()

        if self._recorder:
            self._recorder.record_connected(address)

        return BlueZConnection(client, self._recorder)


class BlueZConnection:
    """BlueZ connection via bleak."""

    def __init__(
        self,
        client: BleakClient,
        recorder: SessionRecorder | None = None,
    ) -> None:
        self._client = client
        self._recorder = recorder
        self._services: list[Service] | None = None

    @property
    def address(self) -> str:
        return self._client.address

    @property
    def connected(self) -> bool:
        return self._client.is_connected

    async def disconnect(self) -> None:
        if self._recorder:
            self._recorder.record_disconnect(self.address)
        await self._client.disconnect()

    async def discover_services(self) -> list[Service]:
        if self._services is not None:
            return self._services

        services: list[Service] = []

        for bleak_service in self._client.services:
            chars: list[Characteristic] = []

            for bleak_char in bleak_service.characteristics:
                descs: list[Descriptor] = []

                for bleak_desc in bleak_char.descriptors:
                    descs.append(
                        Descriptor(
                            uuid=bleak_desc.uuid,
                            handle=bleak_desc.handle,
                        )
                    )

                chars.append(
                    Characteristic(
                        uuid=bleak_char.uuid,
                        handle=bleak_char.handle,
                        properties=_bleak_props_to_flags(bleak_char),
                        descriptors=descs,
                    )
                )

            services.append(
                Service(
                    uuid=bleak_service.uuid,
                    handle=bleak_service.handle,
                    characteristics=chars,
                )
            )

        self._services = services

        if self._recorder:
            self._recorder.record_services(services)

        return services

    async def read_characteristic(
        self,
        char: Characteristic | str,
    ) -> bytes:
        uuid = char.uuid if isinstance(char, Characteristic) else char
        value = await self._client.read_gatt_char(uuid)

        if self._recorder:
            self._recorder.record_read(uuid, bytes(value))

        return bytes(value)

    async def write_characteristic(
        self,
        char: Characteristic | str,
        value: bytes,
        response: bool = True,
    ) -> None:
        uuid = char.uuid if isinstance(char, Characteristic) else char

        if self._recorder:
            self._recorder.record_write(uuid, value, response)

        await self._client.write_gatt_char(uuid, value, response=response)

    async def subscribe(
        self,
        char: Characteristic | str,
    ) -> AsyncGenerator[bytes, None]:
        uuid = char.uuid if isinstance(char, Characteristic) else char
        queue: asyncio.Queue[bytes] = asyncio.Queue()

        def callback(_sender: BleakGATTCharacteristic, data: bytearray) -> None:
            queue.put_nowait(bytes(data))

        await self._client.start_notify(uuid, callback)
        try:
            while self.connected:
                try:
                    value = await asyncio.wait_for(queue.get(), timeout=1.0)
                    if self._recorder:
                        self._recorder.record_notification(uuid, value)
                    yield value
                except TimeoutError:
                    continue
        finally:
            if self.connected:
                await self._client.stop_notify(uuid)

    async def read_descriptor(
        self,
        desc: Descriptor | str,
    ) -> bytes:
        handle: int
        if isinstance(desc, Descriptor):
            if desc.handle is None:
                raise ValueError(f"Descriptor {desc.uuid} has no handle")
            handle = desc.handle
        else:
            handle = int(desc)

        value = await self._client.read_gatt_descriptor(handle)
        return bytes(value)


def _bleak_to_adv_record(device: BLEDevice, adv_data: AdvertisementData) -> AdvRecord:
    """Convert bleak device/advertisement to AdvRecord."""
    return AdvRecord(
        address=BdAddr(
            value=device.address.upper(),
            type=AddressType.UNKNOWN,
        ),
        rssi=adv_data.rssi,
        name=adv_data.local_name,
        manufacturer_data={k: bytes(v) for k, v in adv_data.manufacturer_data.items()},
        service_uuids=list(adv_data.service_uuids),
        service_data={k: bytes(v) for k, v in adv_data.service_data.items()},
        tx_power=adv_data.tx_power,
        connectable=device.details.get("props", {}).get("Connectable", True)
        if hasattr(device, "details") and device.details
        else True,
    )


def _bleak_props_to_flags(char: BleakGATTCharacteristic) -> CharProps:
    """Convert bleak characteristic properties to CharProps flags."""
    props = CharProps(0)
    prop_strings = char.properties

    if "read" in prop_strings:
        props |= CharProps.READ
    if "write" in prop_strings:
        props |= CharProps.WRITE
    if "write-without-response" in prop_strings:
        props |= CharProps.WRITE_NO_RESPONSE
    if "notify" in prop_strings:
        props |= CharProps.NOTIFY
    if "indicate" in prop_strings:
        props |= CharProps.INDICATE
    if "broadcast" in prop_strings:
        props |= CharProps.BROADCAST
    if "authenticated-signed-writes" in prop_strings:
        props |= CharProps.AUTH_SIGNED_WRITE
    if "extended-properties" in prop_strings:
        props |= CharProps.EXTENDED

    return props
