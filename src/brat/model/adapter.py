"""Bluetooth adapter information model."""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from .address import BdAddr


class AdapterRole(StrEnum):
    """BLE roles an adapter can perform."""

    CENTRAL = "central"
    PERIPHERAL = "peripheral"
    OBSERVER = "observer"
    BROADCASTER = "broadcaster"


class AdapterInfo(BaseModel):
    """Information about one Bluetooth adapter.

    The `stable_id` is the key for configuration and adapter selection.
    The `index` (hciN) is informational only - it can change between boots.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    index: Annotated[str, Field(description="HCI index, e.g. 'hci0' - informational only")]
    stable_id: Annotated[
        str,
        Field(
            description="Stable identifier: usb:<VID>:<PID>:<serial> or usb-path:<sysfs path>"
        ),
    ]
    address: BdAddr | None = None
    address_problem: Annotated[
        str | None,
        Field(description="e.g. 'zero_public_address' for Zephyr hci_usb"),
    ] = None

    bus: Literal["usb", "uart", "sdio", "pci", "virtual", "unknown"] = "unknown"
    usb_vid_pid: Annotated[str | None, Field(description="e.g. '2fe3:000b'")] = None
    manufacturer: str | None = None
    chipset_guess: Annotated[
        str | None,
        Field(description="e.g. 'nRF52840 (Zephyr hci_usb)', 'RTL8761B'"),
    ] = None

    powered: bool = False
    roles: set[AdapterRole] = Field(default_factory=set)
    le_features: Annotated[
        list[str],
        Field(description="e.g. ['extended_advertising', 'le_2m_phy']"),
    ] = Field(default_factory=list)

    owner: Literal["bluez", "bumble", "none"] = "none"

    # Additional metadata
    shares_radio_with_wifi: bool = False
    ble_unreliable: bool = False

    @property
    def has_zero_address(self) -> bool:
        """True if the adapter has the Zephyr hci_usb zero-address problem."""
        if self.address is None:
            return True
        return self.address.value == "00:00:00:00:00:00"

    @property
    def can_central(self) -> bool:
        """True if this adapter can act as a BLE central."""
        return AdapterRole.CENTRAL in self.roles

    @property
    def can_peripheral(self) -> bool:
        """True if this adapter can act as a BLE peripheral."""
        return AdapterRole.PERIPHERAL in self.roles

    @property
    def is_usable(self) -> bool:
        """True if this adapter can be used for basic BLE operations."""
        return self.powered and not self.has_zero_address and self.can_central
