"""Virtual backend using Bumble for hardware-free testing.

Bumble provides a full BLE stack that can run without hardware,
using a virtual controller. This enables:
- CI testing without BLE adapters
- Development on machines without BLE
- Simulated device interactions

Requires bumble>=0.0.236
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator
from typing import TYPE_CHECKING, Any

from ..model.address import AddressType, BdAddr, classify_random_address
from ..model.device import AdvRecord
from ..model.gatt import Characteristic, CharProps, Descriptor, Service
from .base import Capability, Connection


def _uuid_matches(bumble_uuid: Any, target_uuid: str) -> bool:
    """Check if a Bumble UUID matches a target UUID string."""
    from bumble.core import UUID as BumbleUUID

    target = BumbleUUID(target_uuid.upper())
    return bool(bumble_uuid.uuid_128_bytes == target.uuid_128_bytes)


if TYPE_CHECKING:
    from bumble.device import Advertisement, Peer
    from bumble.device import Device as BumbleDevice
    from bumble.link import LocalLink

    from ..model.adapter import AdapterInfo


class VirtualBackend:
    """Virtual BLE backend using Bumble.

    Uses Bumble's virtual transport to simulate BLE operations
    without real hardware.
    """

    def __init__(self, link: LocalLink | None = None) -> None:
        """Initialize the virtual backend.

        Args:
            link: Optional LocalLink to share between multiple backends.
                  If not provided, a new link is created.
        """
        self._device: BumbleDevice | None = None
        self._controller: Any = None
        self._link: LocalLink | None = link
        self._owns_link = link is None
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

    @property
    def link(self) -> LocalLink | None:
        """The LocalLink for this backend (for multi-device testing)."""
        return self._link

    async def open(
        self,
        adapter: AdapterInfo | None = None,
        address: str = "C0:C1:C2:C3:C4:C5",
        device_name: str = "BRAT Virtual",
    ) -> None:
        """Open the virtual backend.

        Args:
            adapter: Ignored for virtual backend.
            address: BLE address for this virtual device.
            device_name: Name for this virtual device.
        """
        try:
            from bumble.controller import Controller
            from bumble.device import Device
            from bumble.host import Host
            from bumble.link import LocalLink
        except ImportError as e:
            raise ImportError(
                "Bumble is required for the virtual backend. Install with: uv sync --extra virtual"
            ) from e

        if self._link is None:
            self._link = LocalLink()  # type: ignore[no-untyped-call]

        self._controller = Controller(
            "brat-controller",
            link=self._link,
            public_address=address,
        )

        host = Host(
            controller_source=self._controller,
            controller_sink=self._controller,
        )

        self._device = Device(
            name=device_name,
            host=host,
        )

        await self._device.power_on()

    async def close(self) -> None:
        if self._device:
            await self._device.power_off()
            self._device = None
        self._controller = None
        if self._owns_link:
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

        This is useful for testing without real devices. For full
        simulation with GATT services, use GlucosenseSim instead.
        """
        # Classify address type based on top bits (RPA, static, etc.)
        addr_upper = address.upper()
        addr_type = classify_random_address(addr_upper)

        self._scan_results.append(
            AdvRecord(
                address=BdAddr(value=addr_upper, type=addr_type),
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
        """Scan for BLE devices.

        First yields any simulated devices added via add_simulated_device(),
        then periodically re-advertises them (simulating real BLE behavior),
        then yields real advertisements from devices on the shared LocalLink.
        """
        import random
        import time

        start_time = time.monotonic()

        # Initial advertisements
        for adv in self._scan_results:
            yield adv
            await asyncio.sleep(0.01)

        # Periodically re-advertise simulated devices (every ~1-2s with jitter)
        async def re_advertise() -> AsyncGenerator[AdvRecord, None]:
            while time.monotonic() - start_time < timeout:
                await asyncio.sleep(1.0 + random.random())
                if time.monotonic() - start_time >= timeout:
                    break
                for adv in self._scan_results:
                    # Slight RSSI variation to simulate real conditions
                    varied_adv = AdvRecord(
                        address=adv.address,
                        rssi=adv.rssi + random.randint(-3, 3) if adv.rssi else None,
                        name=adv.name,
                        service_uuids=adv.service_uuids,
                        manufacturer_data=adv.manufacturer_data,
                        service_data=adv.service_data,
                        tx_power=adv.tx_power,
                        connectable=adv.connectable,
                    )
                    yield varied_adv
                    await asyncio.sleep(0.01)

        # Yield re-advertisements in background while also listening for Bumble devices
        re_adv_gen = re_advertise()
        async for adv in re_adv_gen:
            yield adv

        if self._device is None:
            return

        advertisements: asyncio.Queue[AdvRecord] = asyncio.Queue()

        def on_advertisement(advertisement: Advertisement) -> None:
            # Convert Bumble advertisement to AdvRecord
            from bumble.core import AdvertisingData

            data = advertisement.data
            # Get complete local name (type 0x09) or shortened name (type 0x08)
            name_bytes = data.get(AdvertisingData.Type.COMPLETE_LOCAL_NAME, raw=True)
            if name_bytes is None:
                name_bytes = data.get(AdvertisingData.Type.SHORTENED_LOCAL_NAME, raw=True)
            name = name_bytes.decode("utf-8", errors="replace") if name_bytes else None

            adv_record = AdvRecord(
                address=BdAddr(
                    value=str(advertisement.address).split("/")[0],
                    type=AddressType.PUBLIC
                    if str(advertisement.address).endswith("/P")
                    else AddressType.RANDOM_STATIC,
                ),
                rssi=advertisement.rssi,
                name=name,
                service_uuids=[],
                manufacturer_data={},
                service_data={},
                tx_power=None,
                connectable=advertisement.is_connectable,
            )
            advertisements.put_nowait(adv_record)

        self._device.on("advertisement", on_advertisement)

        try:
            await self._device.start_scanning()

            end_time = asyncio.get_event_loop().time() + timeout
            while asyncio.get_event_loop().time() < end_time:
                try:
                    adv = await asyncio.wait_for(advertisements.get(), timeout=0.1)
                    yield adv
                except TimeoutError:
                    continue

            await self._device.stop_scanning()
        finally:
            self._device.remove_listener("advertisement", on_advertisement)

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
        self._peer: Peer | None = None
        self._services: list[Service] | None = None

    @property
    def address(self) -> str:
        return str(self._connection.peer_address).split("/")[0]

    @property
    def connected(self) -> bool:
        if self._connection is None:
            return False
        return not self._connection.is_incomplete

    async def disconnect(self) -> None:
        if self._connection:
            await self._connection.disconnect()

    async def discover_services(self) -> list[Service]:
        if self._services is not None:
            return self._services

        if self._peer is None:
            from bumble.device import Peer

            self._peer = Peer(self._connection)
            await self._peer.discover_services()
            await self._peer.discover_characteristics()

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
        assert self._peer is not None

        uuid = char.uuid if isinstance(char, Characteristic) else char

        for service in self._peer.services:
            for c in service.characteristics:
                if _uuid_matches(c.uuid, uuid):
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
        assert self._peer is not None

        uuid = char.uuid if isinstance(char, Characteristic) else char

        for service in self._peer.services:
            for c in service.characteristics:
                if _uuid_matches(c.uuid, uuid):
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
        assert self._peer is not None

        uuid = char.uuid if isinstance(char, Characteristic) else char
        queue: asyncio.Queue[bytes] = asyncio.Queue()

        def handler(value: bytes) -> None:
            queue.put_nowait(value)

        for service in self._peer.services:
            for c in service.characteristics:
                if _uuid_matches(c.uuid, uuid):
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
