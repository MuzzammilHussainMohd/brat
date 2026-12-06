"""BLE device and advertisement models."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_serializer

from .address import BdAddr


def _utcnow() -> datetime:
    return datetime.now(UTC)


class AdvRecord(BaseModel):
    """One advertisement/scan response from a device.

    Captures everything visible in one advertising event.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    address: BdAddr
    ts: datetime = Field(default_factory=_utcnow)
    rssi: int | None = None
    tx_power: int | None = None
    connectable: bool | None = None
    legacy: bool | None = None

    name: str | None = None
    service_uuids: list[str] = Field(default_factory=list)
    service_data: Annotated[
        dict[str, bytes],
        Field(description="UUID -> data, bytes serialized as lowercase hex"),
    ] = Field(default_factory=dict)
    manufacturer_data: Annotated[
        dict[int, bytes],
        Field(description="Company ID -> data, bytes serialized as lowercase hex"),
    ] = Field(default_factory=dict)

    raw: Annotated[
        bytes | None,
        Field(description="Raw AD structures when backend provides them"),
    ] = None

    # Extended fields (SPEC-01 §4.1)
    source: Annotated[
        Literal["live", "cache", "replay", "virtual"] | None,
        Field(description="Where this record came from"),
    ] = None
    appearance: Annotated[
        int | None,
        Field(description="GAP Appearance value when backend exposes it"),
    ] = None
    flags: Annotated[
        int | None,
        Field(description="AD flags (only when raw AD is available)"),
    ] = None

    @field_serializer("service_data", "manufacturer_data")
    def serialize_bytes_dict(self, v: dict[str | int, bytes]) -> dict[str | int, str]:
        """Serialize bytes values to lowercase hex strings."""
        return {k: val.hex() for k, val in v.items()}

    @field_serializer("raw")
    def serialize_raw(self, v: bytes | None) -> str | None:
        """Serialize raw bytes to lowercase hex."""
        return v.hex() if v else None


class Device(BaseModel):
    """A discovered BLE device with its advertisement history.

    Collects multiple AdvRecords from the same address over time.
    """

    model_config = ConfigDict(extra="forbid")

    address: BdAddr
    first_seen: datetime = Field(default_factory=_utcnow)
    last_seen: datetime = Field(default_factory=_utcnow)
    adv: Annotated[
        list[AdvRecord],
        Field(description="Advertisement records, may be capped per scan spec"),
    ] = Field(default_factory=list)

    @property
    def latest_name(self) -> str | None:
        """Most recent advertised name, if any."""
        for record in reversed(self.adv):
            if record.name:
                return record.name
        return None

    @property
    def rssi(self) -> int | None:
        """Most recent RSSI value."""
        for record in reversed(self.adv):
            if record.rssi is not None:
                return record.rssi
        return None

    @property
    def all_service_uuids(self) -> set[str]:
        """All service UUIDs ever advertised by this device."""
        uuids: set[str] = set()
        for record in self.adv:
            uuids.update(record.service_uuids)
        return uuids

    @property
    def all_manufacturer_ids(self) -> set[int]:
        """All manufacturer IDs ever seen in advertising data."""
        ids: set[int] = set()
        for record in self.adv:
            ids.update(record.manufacturer_data.keys())
        return ids

    def add_advertisement(self, record: AdvRecord) -> None:
        """Add a new advertisement record and update timestamps."""
        self.adv.append(record)
        self.last_seen = record.ts
