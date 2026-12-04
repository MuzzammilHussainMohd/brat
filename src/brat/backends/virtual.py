"""Virtual backend using Bumble for hardware-free testing.

Bumble provides a full BLE stack that can run without hardware,
using a virtual controller. This enables:
- CI testing without BLE adapters
- Development on machines without BLE
- Simulated device interactions
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator
from typing import TYPE_CHECKING, Any

from ..model.address import AddressType, BdAddr
from ..model.device import AdvRecord
from ..model.gatt import Characteristic, CharProps, Descriptor, Service
from .base import Capability, Connection

if TYPE_CHECKING:
    from ..model.adapter import AdapterInfo


class VirtualBackend:
    """Virtual BLE backend using Bumble.

    Uses Bumble's virtual transport to simulate BLE operations
    without real hardware.
    """

    def __init__(self) -> None:
        self._device: Any = None
        self._controller: Any = None
        self._link: Any = None
        self._scan_results: list[AdvRecord] = []

    @property
    def capabilities(self) -> Capability:
        return (
            Capability.SCAN_ACTIVE
            | Capability.SCAN_PASSIVE
            | Capability.CONNECT
            | Capability.GATT_CLIENT
            | Capability.ADVERTISE
            | Capability.GATT_SERVER
        )

    @property
    def name(self) -> str:
        return "virtual"

    async def open(self, adapter: AdapterInfo | None = None) -> None:
        try:
            from bumble.controller import Controller
            from bumble.device import Device
            from bumble.host import Host
            from bumble.link import LocalLink
            from bumble.transport import (  # type: ignore[attr-defined]
                AsyncPipeSink,
                AsyncPipeSource,
            )
        except ImportError as e:
            raise ImportError(
                "Bumble is required for the virtual backend. Install with: pip install bumble"
            ) from e

        self._link = LocalLink()  # type: ignore[no-untyped-call]  # bumble API

        self._controller = Controller(
            "brat-controller",
            host_source=AsyncPipeSource(),
            host_sink=AsyncPipeSink(),
            link=self._link,
        )

        host = Host(  # type: ignore[call-arg]  # bumble API
            self._controller,
            self._controller.host_source,
            self._controller.host_sink,
        )

        self._device = Device(
            name="BRAT Virtual",
            host=host,
        )

        await self._device.power_on()

    async def close(self) -> None:
        if self._device:
            await self._device.power_off()
            self._device = None
        self._controller = None
        self._link = None

    def add_simulated_device(
        self,
        address: str,
        name: str | None = None,
        rssi: int = -50,
        service_uuids: list[str] | None = None,
        manufacturer_data: dict[int, bytes] | None = None,
    ) -> None:
        """Add a simulated device that will appear in scans.

        This is useful for testing without real devices.
        """
        self._scan_results.append(
            AdvRecord(
                address=BdAddr(value=address.upper(), type=AddressType.RANDOM_STATIC),
                rssi=rssi,
                name=name,
                service_uuids=service_uuids or [],
                manufacturer_data=manufacturer_data or {},
                service_data={},
                tx_power=None,
                connectable=True,
            )
        )

    async def scan(
        self,
        timeout: float = 10.0,
        active: bool = True,
    ) -> AsyncGenerator[AdvRecord, None]:
        for adv in self._scan_results:
            yield adv
            await asyncio.sleep(0.01)

        if self._device is None:
            return

        try:
            await self._device.start_scanning()

            end_time = asyncio.get_event_loop().time() + timeout
            while asyncio.get_event_loop().time() < end_time:
                await asyncio.sleep(0.1)

            await self._device.stop_scanning()
        except Exception:
            pass

    async def connect(
        self,
        address: str,
        timeout: float = 10.0,
    ) -> Connection:
        if self._device is None:
            raise RuntimeError("Backend not opened")

        try:
            connection = await asyncio.wait_for(
                self._device.connect(address),
                timeout=timeout,
            )
            return VirtualConnection(connection)
        except TimeoutError as err:
            raise TimeoutError(f"Connection to {address} timed out") from err


class VirtualConnection:
    """Virtual connection via Bumble."""

    def __init__(self, connection: Any) -> None:
        self._connection = connection
        self._peer: Any = None
        self._services: list[Service] | None = None

    @property
    def address(self) -> str:
        return str(self._connection.peer_address)

    @property
    def connected(self) -> bool:
        return self._connection.is_connected if self._connection else False

    async def disconnect(self) -> None:
        if self._connection:
            await self._connection.disconnect()

    async def discover_services(self) -> list[Service]:
        if self._services is not None:
            return self._services

        if self._peer is None:
            from bumble.gatt import Client as GattClient  # type: ignore[attr-defined]  # bumble API

            self._peer = GattClient(self._connection)
            await self._peer.discover_services()

        services: list[Service] = []

        for bumble_service in self._peer.services:
            chars: list[Characteristic] = []

            for bumble_char in bumble_service.characteristics:
                descs: list[Descriptor] = []

                for bumble_desc in bumble_char.descriptors:
                    descs.append(
                        Descriptor(
                            uuid=str(bumble_desc.type),
                            handle=bumble_desc.handle,
                        )
                    )

                chars.append(
                    Characteristic(
                        uuid=str(bumble_char.uuid),
                        handle=bumble_char.handle,
                        properties=CharProps(bumble_char.properties),
                        descriptors=descs,
                    )
                )

            services.append(
                Service(
                    uuid=str(bumble_service.uuid),
                    handle=bumble_service.handle,
                    characteristics=chars,
                )
            )

        self._services = services
        return services

    async def read_characteristic(
        self,
        char: Characteristic | str,
    ) -> bytes:
        if self._peer is None:
            await self.discover_services()

        uuid = char.uuid if isinstance(char, Characteristic) else char

        for service in self._peer.services:
            for c in service.characteristics:
                if str(c.uuid) == uuid:
                    value = await self._peer.read_value(c)
                    return bytes(value)

        return b""

    async def write_characteristic(
        self,
        char: Characteristic | str,
        value: bytes,
        response: bool = True,
    ) -> None:
        if self._peer is None:
            await self.discover_services()

        uuid = char.uuid if isinstance(char, Characteristic) else char

        for service in self._peer.services:
            for c in service.characteristics:
                if str(c.uuid) == uuid:
                    if response:
                        await self._peer.write_value(c, value)
                    else:
                        await self._peer.write_value(c, value, with_response=False)
                    return

    async def subscribe(
        self,
        char: Characteristic | str,
    ) -> AsyncGenerator[bytes, None]:
        if self._peer is None:
            await self.discover_services()

        uuid = char.uuid if isinstance(char, Characteristic) else char
        queue: asyncio.Queue[bytes] = asyncio.Queue()

        def handler(value: bytes) -> None:
            queue.put_nowait(value)

        for service in self._peer.services:
            for c in service.characteristics:
                if str(c.uuid) == uuid:
                    await self._peer.subscribe(c, handler)
                    try:
                        while self.connected:
                            try:
                                value = await asyncio.wait_for(queue.get(), timeout=1.0)
                                yield value
                            except TimeoutError:
                                continue
                    finally:
                        await self._peer.unsubscribe(c, handler)
                    return

    async def read_descriptor(
        self,
        desc: Descriptor | str,
    ) -> bytes:
        return b""
