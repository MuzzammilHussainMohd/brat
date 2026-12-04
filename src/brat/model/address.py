"""BLE address types and validation."""

from __future__ import annotations

import re
from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, field_validator


class AddressType(StrEnum):
    """BLE address type classification.

    - PUBLIC: IEEE-assigned, permanent, trackable
    - RANDOM_STATIC: Set at power-on, mostly trackable
    - RANDOM_RPA: Resolvable Private Address, rotates ~15 min
    - RANDOM_NRPA: Non-Resolvable Private Address, random
    - UNKNOWN: Cannot determine (e.g., no D-Bus info)
    """

    PUBLIC = "public"
    RANDOM_STATIC = "random_static"
    RANDOM_RPA = "random_rpa"
    RANDOM_NRPA = "random_nrpa"
    UNKNOWN = "unknown"

    @property
    def is_trackable(self) -> bool:
        """True if the address is stable enough to track a device over time."""
        return self in (AddressType.PUBLIC, AddressType.RANDOM_STATIC)


_BD_ADDR_PATTERN = re.compile(r"^([0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}$")


class BdAddr(BaseModel):
    """Bluetooth Device Address with type classification.

    Addresses are stored uppercase with colons: "AA:BB:CC:DD:EE:FF"
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    value: Annotated[str, Field(description="MAC address in AA:BB:CC:DD:EE:FF format")]
    type: AddressType = AddressType.UNKNOWN

    @field_validator("value", mode="before")
    @classmethod
    def normalize_address(cls, v: str) -> str:
        """Normalize address to uppercase with colons."""
        if not isinstance(v, str):
            raise ValueError("Address must be a string")
        v = v.strip().upper()
        if not _BD_ADDR_PATTERN.match(v):
            raise ValueError(f"Invalid BD_ADDR format: {v!r} (expected AA:BB:CC:DD:EE:FF)")
        return v

    def __str__(self) -> str:
        return self.value

    def __hash__(self) -> int:
        return hash((self.value, self.type))


def classify_random_address(address: str) -> AddressType:
    """Classify a random address by its top two bits.

    Per Bluetooth Core Spec Vol 6, Part B, 1.3.2:
    - 11: Static random
    - 01: Resolvable private (RPA)
    - 00: Non-resolvable private (NRPA)
    - 10: Reserved
    """
    try:
        msb = int(address.split(":")[0], 16)
    except (ValueError, IndexError):
        return AddressType.UNKNOWN

    top_bits = (msb >> 6) & 0b11
    return {
        0b11: AddressType.RANDOM_STATIC,
        0b01: AddressType.RANDOM_RPA,
        0b00: AddressType.RANDOM_NRPA,
    }.get(top_bits, AddressType.UNKNOWN)


def classify_address(address: str, is_random: bool | None = None) -> AddressType:
    """Classify a BLE address given optional D-Bus type info.

    Args:
        address: The BD_ADDR string
        is_random: True if BlueZ reported AddressType="random"
    """
    if is_random is False:
        return AddressType.PUBLIC
    if is_random is True:
        return classify_random_address(address)
    return AddressType.UNKNOWN
