"""RadioBackend Protocol and Capability enum.

Every backend implements RadioBackend. Capabilities declare what
operations a backend supports, so commands can check availability
before attempting an operation.
"""

from __future__ import annotations

from abc import abstractmethod
from enum import Flag, auto
from typing import TYPE_CHECKING, AsyncIterator, Protocol, runtime_checkable

if TYPE_CHECKING:
    from pathlib import Path

    from ..model.adapter import AdapterInfo
    from ..model.device import AdvRecord, Device
    from ..model.gatt import Characteristic, Descriptor, Service


class Capability(Flag):
    """Backend capabilities flag.

    Commands check capabilities before operations:
        if Capability.CONNECT not in backend.capabilities:
            raise ADAPTER_ERROR.with_hint("Backend does not support connections")
    """

    NONE = 0

    # Scanning
    SCAN_ACTIVE = auto()  # Active scan (sends SCAN_REQ)
    SCAN_PASSIVE = auto()  # Passive scan (listen only)

    # Connection
    CONNECT = auto()  # Initiate connections
    GATT_CLIENT = auto()  # Act as GATT client (read/write characteristics)

    # Peripheral mode
    ADVERTISE = auto()  # Transmit advertisements
    GATT_SERVER = auto()  # Act as GATT server

    # Advanced
    RAW_HCI = auto()  # Send raw HCI commands
    RECORD = auto()  # Can record sessions for replay
    REPLAY = auto()  # Can replay recorded sessions


@runtime_checkable
class RadioBackend(Protocol):
    """Protocol for all radio backends.

    Backends provide a consistent interface for BLE operations:
    - BlueZ: Real hardware via bleak (default)
    - Replay: Recorded sessions for testing
    - Virtual: Bumble virtual controller

    Lifecycle:
        backend = BlueZBackend()
        await backend.open(adapter)
        try:
            async for adv in backend.scan(timeout=10.0):
                ...
        finally:
            await backend.close()
    """

    @property
    @abstractmethod
    def capabilities(self) -> Capability:
        """Capabilities this backend supports."""
        ...

    @property
    @abstractmethod
    def name(self) -> str:
        """Backend name for identification."""
        ...

    @abstractmethod
    async def open(self, adapter: "AdapterInfo | None" = None) -> None:
        """Initialize the backend with the given adapter.

        For BlueZ: selects the BLE adapter
        For Replay: loads the session file
        For Virtual: starts the Bumble controller
        """
        ...

    @abstractmethod
    async def close(self) -> None:
        """Clean up backend resources."""
        ...

    @abstractmethod
    async def scan(
        self,
        timeout: float = 10.0,
        active: bool = True,
    ) -> AsyncIterator["AdvRecord"]:
        """Scan for BLE advertisements.

        Args:
            timeout: Scan duration in seconds
            active: Use active scanning (send SCAN_REQ) if supported

        Yields:
            AdvRecord for each advertisement received
        """
        ...

    @abstractmethod
    async def connect(
        self,
        address: str,
        timeout: float = 10.0,
    ) -> "Connection":
        """Connect to a device.

        Args:
            address: Device address (AA:BB:CC:DD:EE:FF)
            timeout: Connection timeout in seconds

        Returns:
            Connection handle for the established connection
        """
        ...


@runtime_checkable
class Connection(Protocol):
    """Protocol for an established BLE connection."""

    @property
    @abstractmethod
    def address(self) -> str:
        """Connected device address."""
        ...

    @property
    @abstractmethod
    def connected(self) -> bool:
        """True if connection is still active."""
        ...

    @abstractmethod
    async def disconnect(self) -> None:
        """Disconnect from the device."""
        ...

    @abstractmethod
    async def discover_services(self) -> list["Service"]:
        """Discover GATT services and characteristics.

        Returns:
            List of Service objects with their characteristics
        """
        ...

    @abstractmethod
    async def read_characteristic(
        self,
        char: "Characteristic | str",
    ) -> bytes:
        """Read a characteristic value.

        Args:
            char: Characteristic object or UUID string

        Returns:
            Characteristic value as bytes
        """
        ...

    @abstractmethod
    async def write_characteristic(
        self,
        char: "Characteristic | str",
        value: bytes,
        response: bool = True,
    ) -> None:
        """Write a characteristic value.

        Args:
            char: Characteristic object or UUID string
            value: Value to write
            response: Whether to wait for response (write with response)
        """
        ...

    @abstractmethod
    async def subscribe(
        self,
        char: "Characteristic | str",
    ) -> AsyncIterator[bytes]:
        """Subscribe to characteristic notifications/indications.

        Args:
            char: Characteristic object or UUID string

        Yields:
            Notification values as bytes
        """
        ...

    @abstractmethod
    async def read_descriptor(
        self,
        desc: "Descriptor | str",
    ) -> bytes:
        """Read a descriptor value.

        Args:
            desc: Descriptor object or UUID/handle string

        Returns:
            Descriptor value as bytes
        """
        ...


class SessionRecorder(Protocol):
    """Protocol for recording backend operations."""

    @abstractmethod
    def record_scan_start(self, active: bool, timeout: float) -> None:
        """Record scan start."""
        ...

    @abstractmethod
    def record_advertisement(self, adv: "AdvRecord") -> None:
        """Record a received advertisement."""
        ...

    @abstractmethod
    def record_connect(self, address: str) -> None:
        """Record connection attempt."""
        ...

    @abstractmethod
    def record_connected(self, address: str) -> None:
        """Record successful connection."""
        ...

    @abstractmethod
    def record_disconnect(self, address: str) -> None:
        """Record disconnection."""
        ...

    @abstractmethod
    def record_services(self, services: list["Service"]) -> None:
        """Record discovered services."""
        ...

    @abstractmethod
    def record_read(self, uuid: str, value: bytes) -> None:
        """Record characteristic read."""
        ...

    @abstractmethod
    def record_write(self, uuid: str, value: bytes, response: bool) -> None:
        """Record characteristic write."""
        ...

    @abstractmethod
    def record_notification(self, uuid: str, value: bytes) -> None:
        """Record notification received."""
        ...

    @abstractmethod
    def close(self) -> None:
        """Close the recording."""
        ...
