"""GATT (Generic Attribute Profile) models."""

from __future__ import annotations

from enum import Flag, auto
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, field_serializer


class CharProps(Flag):
    """Characteristic property flags (matches BLE spec)."""

    NONE = 0
    BROADCAST = auto()
    READ = auto()
    WRITE_NO_RESPONSE = auto()
    WRITE = auto()
    NOTIFY = auto()
    INDICATE = auto()
    AUTH_SIGNED_WRITE = auto()
    EXTENDED = auto()

    def to_strings(self) -> list[str]:
        """Convert flags to list of property strings."""
        result = []
        if self & CharProps.BROADCAST:
            result.append("broadcast")
        if self & CharProps.READ:
            result.append("read")
        if self & CharProps.WRITE_NO_RESPONSE:
            result.append("write-without-response")
        if self & CharProps.WRITE:
            result.append("write")
        if self & CharProps.NOTIFY:
            result.append("notify")
        if self & CharProps.INDICATE:
            result.append("indicate")
        if self & CharProps.AUTH_SIGNED_WRITE:
            result.append("authenticated-signed-writes")
        if self & CharProps.EXTENDED:
            result.append("extended-properties")
        return result

    @classmethod
    def from_strings(cls, props: list[str]) -> "CharProps":
        """Create flags from list of property strings."""
        result = cls.NONE
        for prop in props:
            match prop.lower():
                case "broadcast":
                    result |= cls.BROADCAST
                case "read":
                    result |= cls.READ
                case "write-without-response":
                    result |= cls.WRITE_NO_RESPONSE
                case "write":
                    result |= cls.WRITE
                case "notify":
                    result |= cls.NOTIFY
                case "indicate":
                    result |= cls.INDICATE
                case "authenticated-signed-writes":
                    result |= cls.AUTH_SIGNED_WRITE
                case "extended-properties":
                    result |= cls.EXTENDED
        return result


class Descriptor(BaseModel):
    """GATT descriptor."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    uuid: str
    handle: int | None = None
    value: bytes | None = None

    @field_serializer("value")
    def serialize_value(self, v: bytes | None) -> str | None:
        return v.hex() if v else None


class Characteristic(BaseModel):
    """GATT characteristic with properties and optional value."""

    model_config = ConfigDict(extra="forbid")

    uuid: str
    handle: int | None = None
    properties: CharProps = CharProps.NONE
    value: bytes | None = None
    value_handle: int | None = None

    descriptors: list[Descriptor] = Field(default_factory=list)

    # Read result tracking (for posture checks)
    read_error: str | None = None
    read_error_code: str | None = None

    @field_serializer("value")
    def serialize_value(self, v: bytes | None) -> str | None:
        return v.hex() if v else None

    @field_serializer("properties")
    def serialize_properties(self, v: CharProps) -> list[str]:
        return v.to_strings()

    @property
    def readable(self) -> bool:
        return bool(self.properties & CharProps.READ)

    @property
    def writable(self) -> bool:
        return bool(self.properties & (CharProps.WRITE | CharProps.WRITE_NO_RESPONSE))

    @property
    def subscribable(self) -> bool:
        return bool(self.properties & (CharProps.NOTIFY | CharProps.INDICATE))


class Service(BaseModel):
    """GATT service containing characteristics."""

    model_config = ConfigDict(extra="forbid")

    uuid: str
    handle: int | None = None
    primary: bool = True
    characteristics: list[Characteristic] = Field(default_factory=list)

    def find_characteristic(self, uuid: str) -> Characteristic | None:
        """Find a characteristic by UUID."""
        uuid_lower = uuid.lower()
        for char in self.characteristics:
            if char.uuid.lower() == uuid_lower:
                return char
        return None
