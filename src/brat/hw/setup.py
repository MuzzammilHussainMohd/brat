"""Adapter setup and configuration.

SPEC-00 §7.4: `brat adapter setup` is idempotent - second run changes nothing.
Uses btmgmt static-addr for address assignment, NOT raw HCI.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field

from ..model.adapter import AdapterInfo
from .mgmt import btmgmt_info, btmgmt_power, btmgmt_static_addr, parse_btmgmt_info


@dataclass
class SetupResult:
    """Result of adapter setup."""

    index: str
    success: bool
    changed: bool  # False if already configured (idempotent)
    message: str
    actions: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


def generate_static_addr(seed: str) -> str:
    """Generate a static random address from a seed.

    Static random addresses have the two MSBs of the first byte set to 11.
    Format: XX:XX:XX:XX:XX:XX where first byte has bits 7:6 = 11.

    The remaining 46 bits cannot be all-ones (reserved).

    Args:
        seed: Seed string (e.g., USB serial, stable_id)

    Returns:
        Static random address

    DEVIATION: Uses deterministic SHA-256 instead of random generation.
    Override with --address or config [adapters.<alias>].address.
    """
    # Hash the seed to get reproducible bytes
    h = hashlib.sha256(seed.encode()).digest()

    # Take first 6 bytes
    addr_bytes = list(h[:6])

    # Set the two MSBs of first byte to 11 (static random)
    # First byte: bits 7:6 = 11, rest from hash
    addr_bytes[0] = (addr_bytes[0] & 0x3F) | 0xC0

    # Ensure remaining bits are not all-ones (reserved address)
    # If all remaining bits are 1, flip the LSB of byte 5
    if addr_bytes[0] == 0xFF and all(b == 0xFF for b in addr_bytes[1:]):
        addr_bytes[5] = 0xFE

    return ":".join(f"{b:02X}" for b in addr_bytes)


def validate_static_addr(addr: str) -> tuple[bool, str]:
    """Validate a static random address.

    Checks:
    - Format: XX:XX:XX:XX:XX:XX
    - Top two bits of first byte are 11
    - Remaining 46 bits are not all-ones

    Returns:
        (valid, error_message)
    """
    import re

    if not re.match(r"^([0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}$", addr):
        return False, "Invalid format (expected XX:XX:XX:XX:XX:XX)"

    bytes_ = [int(b, 16) for b in addr.split(":")]

    # Check top two bits are 11
    if (bytes_[0] & 0xC0) != 0xC0:
        return False, "Top two bits of first byte must be 11 (static random)"

    # Check not all-ones
    if bytes_[0] == 0xFF and all(b == 0xFF for b in bytes_[1:]):
        return False, "All-ones address is reserved"

    return True, ""


def setup_adapter(
    adapter: AdapterInfo,
    *,
    force: bool = False,
    static_addr: str | None = None,
) -> SetupResult:
    """Setup an adapter for BRAT use.

    This is idempotent - if the adapter is already configured correctly,
    no changes are made.

    Args:
        adapter: Adapter to setup
        force: Force reconfiguration even if already configured
        static_addr: Specific static address to use (or auto-generate)

    Returns:
        SetupResult with actions taken
    """
    index = adapter.index
    result = SetupResult(
        index=index,
        success=True,
        changed=False,
        message="",
    )

    # Get current state via btmgmt
    info_result = btmgmt_info(index)
    if not info_result.success:
        result.success = False
        result.errors.append(f"Failed to get adapter info: {info_result.stderr}")
        result.message = "Setup failed: cannot read adapter state"
        return result

    info = parse_btmgmt_info(info_result.stdout)
    current_settings_raw = info.get("current_settings", [])
    current_settings: set[str] = (
        set(current_settings_raw) if isinstance(current_settings_raw, list) else set()
    )

    # Check if adapter needs address setup (zero address problem)
    needs_addr = adapter.has_zero_address
    if needs_addr and not force:
        # Check if static-addr is already in supported settings
        supported_raw = info.get("supported_settings", [])
        supported: set[str] = set(supported_raw) if isinstance(supported_raw, list) else set()
        if "static-addr" not in supported:
            result.success = False
            result.errors.append("Adapter doesn't support static-addr command")
            result.message = "Setup failed: adapter doesn't support static address"
            return result

    # Generate or use provided static address
    if needs_addr or force:
        if static_addr is None:
            # Generate from stable_id for reproducibility
            static_addr = generate_static_addr(adapter.stable_id)

        # Check if already configured with this address
        addr_raw = info.get("addr", "")
        current_addr = addr_raw.upper() if isinstance(addr_raw, str) else ""
        if current_addr == static_addr.upper() and not force:
            result.message = "Adapter already configured correctly"
            return result

        # Power off before changing address
        if "powered" in current_settings:
            power_result = btmgmt_power(index, on=False)
            if not power_result.success:
                result.success = False
                result.errors.append(f"Failed to power off: {power_result.stderr}")
                result.message = "Setup failed: cannot power off adapter"
                return result
            result.actions.append(f"Powered off {index}")

        # Set static address
        addr_result = btmgmt_static_addr(index, static_addr)
        if not addr_result.success:
            result.success = False
            result.errors.append(f"Failed to set static address: {addr_result.stderr}")
            result.message = "Setup failed: cannot set static address"
            return result
        result.actions.append(f"Set static address: {static_addr}")
        result.changed = True

    # Power on if not already powered
    if "powered" not in current_settings or result.changed:
        power_result = btmgmt_power(index, on=True)
        if not power_result.success:
            # Non-fatal if adapter was already on
            if "already powered on" not in power_result.stderr.lower():
                result.errors.append(f"Warning: failed to power on: {power_result.stderr}")
        else:
            result.actions.append(f"Powered on {index}")
            result.changed = True

    if result.changed:
        result.message = f"Adapter {index} configured: {', '.join(result.actions)}"
    else:
        result.message = f"Adapter {index} already configured correctly"

    return result


def check_setup_needed(adapter: AdapterInfo) -> tuple[bool, str]:
    """Check if an adapter needs setup.

    Returns:
        (needs_setup, reason)
    """
    if adapter.has_zero_address:
        return True, "zero public address - needs static address"

    if not adapter.powered:
        return True, "adapter not powered on"

    return False, "no setup needed"
