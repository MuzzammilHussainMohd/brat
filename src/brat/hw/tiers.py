"""Adapter capability tiers and hardware quirks.

SPEC-00 §7.2: Three-tier capability model:
- Tier 1: Central only (scan, enum, posture, clone) - most USB BLE adapters
- Tier 2: Central + Peripheral (impersonate, inject) - requires bless + peripheral-capable
- Tier 3: Relay (simultaneous central + peripheral) - two adapters OR multi-role chipset

§7.3: Known hardware quirks:
- Zephyr hci_usb: zero public address until static-addr set
- CSR8510: BLE unreliable, prefer BR/EDR only
- Intel: often shares radio with WiFi, may have interference
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum
from typing import Literal

from ..model.adapter import AdapterInfo, AdapterRole


class Tier(IntEnum):
    """Adapter capability tier."""

    TIER_0 = 0  # Not usable (no adapter, blocked, error)
    TIER_1 = 1  # Central only: scan, enum, posture, clone
    TIER_2 = 2  # Central + Peripheral: impersonate, inject
    TIER_3 = 3  # Relay: simultaneous central + peripheral


# Known USB VID:PID pairs and their quirks
# Format: (VID:PID) -> (chipset_guess, quirks dict)
KNOWN_USB_DEVICES: dict[str, tuple[str, dict[str, bool]]] = {
    # Nordic nRF52840 (Zephyr hci_usb)
    "2fe3:000b": ("nRF52840 (Zephyr hci_usb)", {"zero_address": True, "peripheral_capable": True}),
    "1915:521f": ("nRF52840 (Nordic DK)", {"zero_address": True, "peripheral_capable": True}),
    # CSR8510
    "0a12:0001": ("CSR8510", {"ble_unreliable": True}),
    # Intel
    "8087:0a2a": ("Intel 7260", {"shares_radio_with_wifi": True}),
    "8087:0a2b": ("Intel 7265", {"shares_radio_with_wifi": True}),
    "8087:0aaa": ("Intel AX200", {"shares_radio_with_wifi": True, "peripheral_capable": True}),
    "8087:0026": ("Intel AX201", {"shares_radio_with_wifi": True, "peripheral_capable": True}),
    # Realtek
    "0bda:8771": ("RTL8761B", {"peripheral_capable": True}),
    "0bda:b00c": ("RTL8821C", {"peripheral_capable": True}),
}


@dataclass
class TierAssessment:
    """Result of assessing adapter tier and capabilities."""

    tier: Tier
    adapters: list[AdapterInfo]

    # Capability flags
    can_scan: bool = False
    can_enum: bool = False
    can_posture: bool = False
    can_clone: bool = False
    can_impersonate: bool = False
    can_inject: bool = False
    can_relay: bool = False

    # Relay assessment
    single_adapter_relay: Literal["supported", "unlikely", "unknown"] = "unknown"
    relay_reason: str = ""

    # Issues
    issues: list[str] = None  # type: ignore[assignment]

    def __post_init__(self) -> None:
        if self.issues is None:
            self.issues = []


def assess_tier(adapters: list[AdapterInfo], bless_available: bool = False) -> TierAssessment:
    """Assess capability tier from available adapters.

    Args:
        adapters: List of discovered adapters
        bless_available: Whether bless library is importable

    Returns:
        TierAssessment with tier level and capability flags
    """
    # Filter to usable adapters
    usable = [a for a in adapters if a.is_usable]
    peripheral_capable = [a for a in usable if a.can_peripheral]

    issues: list[str] = []

    # Check for zero-address adapters
    zero_addr = [a for a in adapters if a.has_zero_address and a.powered]
    if zero_addr:
        indices = ", ".join(a.index for a in zero_addr)
        issues.append(f"Adapter(s) with zero address need setup: {indices}")

    # Check for unreliable adapters
    unreliable = [a for a in adapters if a.ble_unreliable]
    if unreliable:
        indices = ", ".join(a.index for a in unreliable)
        issues.append(f"Adapter(s) flagged as BLE-unreliable: {indices}")

    # Check for WiFi-sharing adapters
    wifi_share = [a for a in adapters if a.shares_radio_with_wifi]
    if wifi_share:
        indices = ", ".join(a.index for a in wifi_share)
        issues.append(f"Adapter(s) share radio with WiFi (may have interference): {indices}")

    # Tier 0: No usable adapters
    if not usable:
        return TierAssessment(
            tier=Tier.TIER_0,
            adapters=adapters,
            issues=issues + ["No usable adapters found"],
        )

    # Tier 1: At least one usable adapter for central operations
    result = TierAssessment(
        tier=Tier.TIER_1,
        adapters=adapters,
        can_scan=True,
        can_enum=True,
        can_posture=True,
        can_clone=True,
        issues=issues,
    )

    # Tier 2: Peripheral capability (requires bless + peripheral-capable adapter)
    if bless_available and peripheral_capable:
        result.tier = Tier.TIER_2
        result.can_impersonate = True
        result.can_inject = True

    # Tier 3: Relay capability (two adapters OR multi-role chipset)
    result.single_adapter_relay, result.relay_reason = _assess_single_adapter_relay(usable)

    if len(usable) >= 2 and bless_available:
        # Two adapters: one central, one peripheral
        result.tier = Tier.TIER_3
        result.can_relay = True
    elif result.single_adapter_relay == "supported":
        result.tier = Tier.TIER_3
        result.can_relay = True

    return result


def _assess_single_adapter_relay(
    adapters: list[AdapterInfo],
) -> tuple[Literal["supported", "unlikely", "unknown"], str]:
    """Assess whether single-adapter relay is possible.

    Returns:
        (status, reason) tuple
    """
    if not adapters:
        return "unknown", "no adapters"

    # Check for known multi-role chipsets
    for adapter in adapters:
        if adapter.usb_vid_pid:
            known = KNOWN_USB_DEVICES.get(adapter.usb_vid_pid)
            if known:
                chipset, quirks = known
                if quirks.get("peripheral_capable") and adapter.can_central:
                    # Check if this chipset supports simultaneous central/peripheral
                    # Most BLE 5.0+ chipsets do
                    if "extended_advertising" in adapter.le_features:
                        return (
                            "supported",
                            f"{chipset} supports multi-role with extended advertising",
                        )
                    return "unlikely", f"{chipset} peripheral-capable but no extended advertising"

    # Check LE features for multi-role hints
    for adapter in adapters:
        if "extended_advertising" in adapter.le_features and adapter.can_peripheral:
            return "supported", f"{adapter.index} has extended advertising + peripheral role"

    # Unknown - would need testing
    return "unknown", "single-adapter relay capability unknown (needs testing)"


def apply_quirks(adapter: AdapterInfo, vid_pid: str | None = None) -> AdapterInfo:
    """Apply known quirks to an adapter based on its USB VID:PID.

    Args:
        adapter: Base adapter info
        vid_pid: USB VID:PID (e.g., '2fe3:000b') - overrides adapter.usb_vid_pid

    Returns:
        Updated AdapterInfo with quirks applied
    """
    vid_pid = vid_pid or adapter.usb_vid_pid
    if not vid_pid:
        return adapter

    known = KNOWN_USB_DEVICES.get(vid_pid.lower())
    if not known:
        return adapter

    chipset, quirks = known

    # Build updated adapter
    updates: dict[str, str | bool | set[AdapterRole]] = {
        "chipset_guess": chipset,
        "usb_vid_pid": vid_pid,
    }

    if quirks.get("ble_unreliable"):
        updates["ble_unreliable"] = True

    if quirks.get("shares_radio_with_wifi"):
        updates["shares_radio_with_wifi"] = True

    if quirks.get("zero_address") and adapter.has_zero_address:
        updates["address_problem"] = "zero_public_address"

    if quirks.get("peripheral_capable"):
        roles = set(adapter.roles)
        roles.add(AdapterRole.PERIPHERAL)
        updates["roles"] = roles

    # Create new adapter with updates (AdapterInfo is frozen)
    return adapter.model_copy(update=updates)


def get_chipset_name(vid_pid: str) -> str | None:
    """Get chipset name for a USB VID:PID."""
    known = KNOWN_USB_DEVICES.get(vid_pid.lower())
    return known[0] if known else None
