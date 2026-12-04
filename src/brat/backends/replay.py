"""Replay backend for recorded sessions.

Replays recorded JSONL session files for testing without hardware.
Session format matches what SessionWriter produces.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncGenerator
from pathlib import Path
from typing import TYPE_CHECKING, Any

from ..core.errors import REPLAY_DIVERGED
from ..model.address import AddressType, BdAddr
from ..model.device import AdvRecord
from ..model.gatt import Characteristic, CharProps, Descriptor, Service
from .base import Capability, Connection

if TYPE_CHECKING:
    from ..model.adapter import AdapterInfo


class ReplayDivergedError(Exception):
    """Raised when replay diverges from recorded session."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.exit_code = REPLAY_DIVERGED.exit_code


class ReplayBackend:
    """Backend that replays recorded sessions."""

    def __init__(self, session_path: Path) -> None:
        self._path = session_path
        self._events: list[dict[str, Any]] = []
        self._event_index = 0
        self._started_at: float = 0.0

    @property
    def capabilities(self) -> Capability:
        return (
            Capability.REPLAY
            | Capability.SCAN_PASSIVE
            | Capability.CONNECT
            | Capability.GATT_CLIENT
        )

    @property
    def name(self) -> str:
        return "replay"

    async def open(self, adapter: AdapterInfo | None = None) -> None:
        with self._path.open() as f:
            for line in f:
                line = line.strip()
                if line:
                    self._events.append(json.loads(line))
        self._event_index = 0
        self._started_at = asyncio.get_event_loop().time()

    async def close(self) -> None:
        self._events = []
        self._event_index = 0

    def _get_events(self, op: str) -> list[dict[str, Any]]:
        """Get all events of a given type from current position."""
        events = []
        for event in self._events[self._event_index :]:
            if event.get("op") == op:
                events.append(event)
        return events

    def _advance_to(self, op: str) -> dict[str, Any] | None:
        """Advance to the next event of given type."""
        while self._event_index < len(self._events):
            event = self._events[self._event_index]
            self._event_index += 1
            if event.get("op") == op:
                return event
        return None

    async def _wait_for_time(self, event_time: float) -> None:
        """Wait until the event's timestamp is reached (relative to start)."""
        elapsed = asyncio.get_event_loop().time() - self._started_at
        wait_time = event_time - elapsed
        if wait_time > 0:
            await asyncio.sleep(min(wait_time, 0.1))

    async def scan(
        self,
        timeout: float = 10.0,
        active: bool = True,
    ) -> AsyncGenerator[AdvRecord, None]:
        adv_events = self._get_events("advertisement")

        for event in adv_events:
            event_time = event.get("t", 0)
            if event_time > timeout:
                break

            await self._wait_for_time(event_time)

            # Get data from top level (SessionWriter format) or data subfield
            adv_data = event if "address" in event else event.get("data", {})
            yield AdvRecord(
                address=BdAddr(
                    value=adv_data.get("address", "00:00:00:00:00:00").upper(),
                    type=AddressType(adv_data.get("address_type", "unknown")),
                ),
                rssi=adv_data.get("rssi", -100),
                name=adv_data.get("name"),
                manufacturer_data={
                    int(k): bytes.fromhex(v) if isinstance(v, str) else v
                    for k, v in adv_data.get("manufacturer_data", {}).items()
                },
                service_uuids=adv_data.get("service_uuids", []),
                service_data={
                    k: bytes.fromhex(v) if isinstance(v, str) else v
                    for k, v in adv_data.get("service_data", {}).items()
                },
                tx_power=adv_data.get("tx_power"),
                connectable=adv_data.get("connectable", True),
            )

    async def connect(
        self,
        address: str,
        timeout: float = 10.0,
    ) -> Connection:
        return ReplayConnection(address, self._events, self._event_index)


class ReplayConnection:
    """Replayed connection from a session."""

    def __init__(
        self,
        address: str,
        events: list[dict[str, Any]],
        start_index: int,
    ) -> None:
        self._address = address
        self._events = events
        self._event_index = start_index
        self._connected = True
        self._services: list[Service] | None = None

    @property
    def address(self) -> str:
        return self._address

    @property
    def connected(self) -> bool:
        return self._connected

    async def disconnect(self) -> None:
        self._connected = False

    def _find_event(self, op: str, **match: Any) -> dict[str, Any] | None:
        """Find an event matching op and optional data fields.

        Looks for matching fields at top level (SessionWriter format)
        and in data subfield (alternative format).
        """
        for event in self._events[self._event_index :]:
            if event.get("op") != op:
                continue
            # Check top-level fields first (SessionWriter format)
            if all(event.get(k) == v for k, v in match.items()):
                return event
            # Check data subfield (alternative format)
            data = event.get("data", {})
            if all(data.get(k) == v for k, v in match.items()):
                return event
        return None

    async def discover_services(self) -> list[Service]:
        if self._services is not None:
            return self._services

        event = self._find_event("services")
        if not event:
            return []

        services_data = event.get("data", {}).get("services", [])
        services: list[Service] = []

        for svc_data in services_data:
            chars: list[Characteristic] = []

            for char_data in svc_data.get("characteristics", []):
                descs: list[Descriptor] = []

                for desc_data in char_data.get("descriptors", []):
                    descs.append(
                        Descriptor(
                            uuid=desc_data.get("uuid", ""),
                            handle=desc_data.get("handle", 0),
                        )
                    )

                chars.append(
                    Characteristic(
                        uuid=char_data.get("uuid", ""),
                        handle=char_data.get("handle", 0),
                        properties=CharProps(char_data.get("properties", 0)),
                        descriptors=descs,
                    )
                )

            services.append(
                Service(
                    uuid=svc_data.get("uuid", ""),
                    handle=svc_data.get("handle", 0),
                    characteristics=chars,
                )
            )

        self._services = services
        return services

    async def read_characteristic(
        self,
        char: Characteristic | str,
    ) -> bytes:
        uuid = char.uuid if isinstance(char, Characteristic) else char
        event = self._find_event("read", uuid=uuid)

        if event:
            # Get value from top level (SessionWriter format) or data subfield
            value_hex = event.get("value") or event.get("data", {}).get("value", "")
            return bytes.fromhex(value_hex)
        return b""

    async def write_characteristic(
        self,
        char: Characteristic | str,
        value: bytes,
        response: bool = True,
    ) -> None:
        uuid = char.uuid if isinstance(char, Characteristic) else char

        # Find the recorded write event
        event = self._find_event("write", uuid=uuid)
        if event is None:
            return

        # Get recorded value (may be at top level or in data subfield)
        recorded_value_hex = event.get("value") or event.get("data", {}).get("value", "")
        actual_value_hex = value.hex()

        if recorded_value_hex != actual_value_hex:
            raise ReplayDivergedError(
                f"Write diverged for {uuid}: expected {recorded_value_hex}, got {actual_value_hex}"
            )

    async def subscribe(
        self,
        char: Characteristic | str,
    ) -> AsyncGenerator[bytes, None]:
        uuid = char.uuid if isinstance(char, Characteristic) else char

        for event in self._events[self._event_index :]:
            if not self._connected:
                break
            if event.get("op") != "notification":
                continue
            if event.get("data", {}).get("uuid") != uuid:
                continue

            value_hex = event.get("data", {}).get("value", "")
            yield bytes.fromhex(value_hex)

    async def read_descriptor(
        self,
        desc: Descriptor | str,
    ) -> bytes:
        return b""
