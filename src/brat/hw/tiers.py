"""Adapter capability tiers and hardware quirks.

SPEC-00 §7.3 (updated): Tiers depend ONLY on hardware.
- Tier 0: No adapter
- Tier 1: ≥1 working LE adapter → all commands ready
- Tier 2: ≥2 adapters with distinct stable_ids → adds relay

Missing Python extras (bless, learn deps) show in ready-for list as
"blocked: run uv sync --extra peripheral", never as a lower tier.

§7.3: Known hardware quirks:
- Zephyr hci_usb: zero public address until static-addr set
- CSR8510: BLE unreliable, prefer BR/EDR only
- Intel: often shares radio with WiFi, may have interference

§7.3.1: Relay checks from controller-reported data:
- le_multi_role: from LE supported states
- ext_adv: from LE features
- adv_set_random_addr: from supported commands
- max_adv_sets: from controller info

Never decide from chip names. "unknown" only when value can't be read.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import IntEnum
from typing import Literal

from ..model.adapter import AdapterInfo, AdapterRole


class Tier(IntEnum):
    """Adapter capability tier (hardware only)."""

    TIER_0 = 0  # No adapter
    TIER_1 = 1  # ≥1 working LE adapter: all commands ready
    TIER_2 = 2  # ≥2 adapters with distinct stable_ids: adds relay


# Commands available at each tier (hardware capability only)
TIER_1_COMMANDS = frozenset({"scan", "enum", "posture", "clone", "drive", "impersonate", "inject"})
TIER_2_COMMANDS = TIER_1_COMMANDS | frozenset({"relay"})


@dataclass
class CommandReadiness:
    """Readiness status for a command."""

    command: str
    ready: bool
    blocked_by: str | None = None  # e.g., "run uv sync --extra peripheral"


@dataclass
class RelayCheck:
    """Single relay capability check from controller-reported data."""

    name: str  # e.g., "le_multi_role", "ext_adv"
    value: str | int | bool | None  # Actual value from controller
    source: str  # Where the value came from (mgmt/D-Bus/HCI)
    supports_relay: bool | None  # True/False/None if unknown


@dataclass
class TierAssessment:
    """Result of assessing adapter tier and capabilities."""

    tier: Tier
    adapters: list[AdapterInfo]

    # Ready-for list with blockers
    ready_for: list[CommandReadiness] = field(default_factory=list)

    # Relay checks from controller data (not chip names)
    relay_checks: list[RelayCheck] = field(default_factory=list)
    single_adapter_relay: Literal["supported", "unlikely", "unknown"] = "unknown"
    relay_reason: str = ""

    # Issues/warnings
    issues: list[str] = field(default_factory=list)


def _check_extra_available(extra: str) -> tuple[bool, str]:
    """Check if a Python extra is available.

    Returns (available, install_hint).
    """
    if extra == "peripheral":
        try:
            import bless  # noqa: F401

            return True, ""
        except ImportError:
            return False, "run uv sync --extra peripheral"
    elif extra == "learn":
        try:
            import anthropic  # noqa: F401

            return True, ""
        except ImportError:
            return False, "run uv sync --extra learn"
    return True, ""


def assess_tier(adapters: list[AdapterInfo]) -> TierAssessment:
    """Assess capability tier from available adapters.

    Tiers depend ONLY on hardware. Missing Python extras show as
    "blocked" in ready_for, never as a lower tier.

    Args:
        adapters: List of discovered adapters

    Returns:
        TierAssessment with tier level and ready-for list
    """
    # Filter to usable adapters (powered, not zero-address, can central)
    usable = [a for a in adapters if a.is_usable]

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

    # Determine tier based ONLY on hardware
    if not usable:
        tier = Tier.TIER_0
        issues.append("No usable adapters found")
    elif len(usable) >= 2:
        # Check distinct stable_ids
        stable_ids = {a.stable_id for a in usable}
        if len(stable_ids) >= 2:
            tier = Tier.TIER_2
        else:
            tier = Tier.TIER_1
            issues.append("Multiple adapters but same stable_id (duplicates?)")
    else:
        tier = Tier.TIER_1

    # Build ready-for list
    ready_for: list[CommandReadiness] = []

    # Check Python extras
    bless_ok, bless_hint = _check_extra_available("peripheral")

    if tier >= Tier.TIER_1:
        # All Tier 1 commands
        for cmd in ["scan", "enum", "posture", "clone", "drive"]:
            ready_for.append(CommandReadiness(command=cmd, ready=True))

        # impersonate/inject need bless
        for cmd in ["impersonate", "inject"]:
            if bless_ok:
                ready_for.append(CommandReadiness(command=cmd, ready=True))
            else:
                ready_for.append(CommandReadiness(command=cmd, ready=False, blocked_by=bless_hint))

    if tier >= Tier.TIER_2:
        # Relay needs bless
        if bless_ok:
            ready_for.append(CommandReadiness(command="relay", ready=True))
        else:
            ready_for.append(CommandReadiness(command="relay", ready=False, blocked_by=bless_hint))

    # Assess single-adapter relay from controller data
    relay_checks: list[RelayCheck] = []
    single_relay: Literal["supported", "unlikely", "unknown"] = "unknown"
    relay_reason = "no adapters"

    if usable:
        relay_checks, single_relay, relay_reason = _assess_relay_from_controller(usable)

    return TierAssessment(
        tier=tier,
        adapters=adapters,
        ready_for=ready_for,
        relay_checks=relay_checks,
        single_adapter_relay=single_relay,
        relay_reason=relay_reason,
        issues=issues,
    )


def _assess_relay_from_controller(
    adapters: list[AdapterInfo],
) -> tuple[list[RelayCheck], Literal["supported", "unlikely", "unknown"], str]:
    """Assess single-adapter relay from controller-reported data.

    Per §7.3.1: Check le_multi_role, ext_adv, adv_set_random_addr, max_adv_sets.
    Never decide from chip names.

    Returns:
        (relay_checks, status, reason)
    """
    checks: list[RelayCheck] = []

    for adapter in adapters:
        # Check adapter.roles for multi-role capability (CENTRAL + PERIPHERAL)
        has_peripheral = AdapterRole.PERIPHERAL in adapter.roles
        has_central = AdapterRole.CENTRAL in adapter.roles
        multi_role = has_peripheral and has_central

        checks.append(
            RelayCheck(
                name="le_multi_role",
                value=multi_role,
                source="Adapter roles (D-Bus Adapter1.Roles or btmgmt info)",
                supports_relay=multi_role,
            )
        )

        # Check extended advertising from le_features
        ext_adv = "extended_advertising" in adapter.le_features
        checks.append(
            RelayCheck(
                name="ext_adv",
                value=ext_adv if adapter.le_features else None,
                source="LE features (D-Bus LEAdvertisingManager1.SupportedFeatures)",
                supports_relay=ext_adv if adapter.le_features else None,
            )
        )

        # Check 3: Max Advertising Sets (>1 needed for relay)
        # This would come from LEAdvertisingManager1.SupportedInstances
        max_adv_sets = None  # Would need to read from controller
        checks.append(
            RelayCheck(
                name="max_adv_sets",
                value=max_adv_sets,
                source="LEAdvertisingManager1.SupportedInstances (D-Bus)",
                supports_relay=max_adv_sets > 1 if max_adv_sets is not None else None,
            )
        )

        # Check 4: Set Random Address command support
        # Would need to read from HCI supported commands
        adv_set_random = None
        checks.append(
            RelayCheck(
                name="adv_set_random_addr",
                value=adv_set_random,
                source="HCI supported commands (requires detaching from BlueZ)",
                supports_relay=adv_set_random if adv_set_random is not None else None,
            )
        )

        # Determine status based on what we can observe
        # Multi-role + extended advertising → supported
        # Multi-role but no extended advertising → unlikely
        # No multi-role capability → unknown (can't determine)
        if multi_role and ext_adv:
            return checks, "supported", "controller reports multi-role and extended advertising"
        elif multi_role and not ext_adv:
            return checks, "unlikely", "multi-role capable but no extended advertising"
        # else continue checking other adapters

    # No adapter showed multi-role capability
    return checks, "unknown", "multi-role capability unknown from controller data"


def apply_quirks(adapter: AdapterInfo, vid_pid: str | None = None) -> AdapterInfo:
    """Apply known quirks to an adapter based on its USB VID:PID.

    Uses hw/known_adapters.toml for quirks data.

    Args:
        adapter: Base adapter info
        vid_pid: USB VID:PID (e.g., '2fe3:000b') - overrides adapter.usb_vid_pid

    Returns:
        Updated AdapterInfo with quirks applied
    """
    vid_pid = vid_pid or adapter.usb_vid_pid
    if not vid_pid:
        return adapter

    known = get_known_adapter(vid_pid)
    if not known:
        return adapter

    chipset = str(known.get("chipset", ""))
    quirks_raw = known.get("quirks")
    quirks: dict[str, bool] = quirks_raw if isinstance(quirks_raw, dict) else {}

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


def get_known_adapter(vid_pid: str) -> dict[str, object] | None:
    """Get known adapter info from hw/known_adapters.toml."""
    import tomllib
    from pathlib import Path

    toml_path = Path(__file__).parent / "known_adapters.toml"
    if not toml_path.exists():
        return None

    try:
        with open(toml_path, "rb") as f:
            data = tomllib.load(f)
        result = data.get("adapters", {}).get(vid_pid.lower())
        return dict(result) if isinstance(result, dict) else None
    except Exception:
        return None


def get_chipset_name(vid_pid: str) -> str | None:
    """Get chipset name for a USB VID:PID."""
    known = get_known_adapter(vid_pid)
    if not known:
        return None
    chipset = known.get("chipset")
    return str(chipset) if chipset else None
