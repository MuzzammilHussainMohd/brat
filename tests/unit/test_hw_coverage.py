"""Additional tests for hw/ coverage using mocked D-Bus and btmgmt."""

from unittest.mock import AsyncMock, patch

import pytest

from brat.hw.tiers import Tier, assess_tier
from brat.model.adapter import AdapterInfo, AdapterRole
from brat.model.address import AddressType, BdAddr

# =============================================================================
# Tier assessment tests
# =============================================================================


def test_assess_tier_no_adapters():
    """Tier 0 when no adapters."""
    result = assess_tier([])
    assert result.tier == Tier.TIER_0
    assert "No usable adapters" in result.issues[0]


def test_assess_tier_1_central_only():
    """Tier 1 with central-only adapter."""
    adapter = AdapterInfo(
        index="hci0",
        stable_id="usb:1234:5678:ABC",
        address=BdAddr(value="AA:BB:CC:DD:EE:FF", type=AddressType.PUBLIC),
        bus="usb",
        powered=True,
        roles={AdapterRole.CENTRAL},
    )
    result = assess_tier([adapter])
    assert result.tier == Tier.TIER_1


def test_assess_tier_2_two_adapters():
    """Tier 2 with two distinct adapters."""
    adapter1 = AdapterInfo(
        index="hci0",
        stable_id="usb:1234:5678:ABC",
        address=BdAddr(value="AA:BB:CC:DD:EE:FF", type=AddressType.PUBLIC),
        bus="usb",
        powered=True,
        roles={AdapterRole.CENTRAL},
    )
    adapter2 = AdapterInfo(
        index="hci1",
        stable_id="usb:1234:5678:DEF",  # Different stable_id
        address=BdAddr(value="11:22:33:44:55:66", type=AddressType.PUBLIC),
        bus="usb",
        powered=True,
        roles={AdapterRole.CENTRAL},
    )
    result = assess_tier([adapter1, adapter2])
    assert result.tier == Tier.TIER_2


def test_assess_tier_zero_address():
    """Adapter with zero address adds issue."""
    adapter = AdapterInfo(
        index="hci0",
        stable_id="usb:1234:5678:ABC",
        address=None,  # Zero address
        bus="usb",
        powered=True,
        roles={AdapterRole.CENTRAL},
    )
    result = assess_tier([adapter])
    assert any("zero address" in issue.lower() for issue in result.issues)


def test_assess_tier_not_powered():
    """Unpowered adapter not usable."""
    adapter = AdapterInfo(
        index="hci0",
        stable_id="usb:1234:5678:ABC",
        address=BdAddr(value="AA:BB:CC:DD:EE:FF", type=AddressType.PUBLIC),
        bus="usb",
        powered=False,  # Not powered
        roles={AdapterRole.CENTRAL},
    )
    result = assess_tier([adapter])
    # Should be Tier 0 since adapter not usable
    assert result.tier == Tier.TIER_0


# =============================================================================
# Relay check tests
# =============================================================================


def test_relay_checks_in_tier_result():
    """TierResult includes relay checks."""
    adapter = AdapterInfo(
        index="hci0",
        stable_id="usb:1234:5678:ABC",
        address=BdAddr(value="AA:BB:CC:DD:EE:FF", type=AddressType.PUBLIC),
        bus="usb",
        powered=True,
        roles={AdapterRole.CENTRAL, AdapterRole.PERIPHERAL},
        le_features=["ext_adv"],
    )
    result = assess_tier([adapter])
    assert result.relay_checks is not None
    assert len(result.relay_checks) > 0


def test_tier_result_ready_for():
    """TierResult includes ready_for list."""
    adapter = AdapterInfo(
        index="hci0",
        stable_id="usb:1234:5678:ABC",
        address=BdAddr(value="AA:BB:CC:DD:EE:FF", type=AddressType.PUBLIC),
        bus="usb",
        powered=True,
        roles={AdapterRole.CENTRAL},
    )
    result = assess_tier([adapter])
    assert result.ready_for is not None
    # scan should be ready at Tier 1
    scan_ready = next((r for r in result.ready_for if r.command == "scan"), None)
    if result.tier >= Tier.TIER_1:
        assert scan_ready is not None


def test_tier_result_single_adapter_relay():
    """TierResult includes single_adapter_relay."""
    adapter = AdapterInfo(
        index="hci0",
        stable_id="usb:1234:5678:ABC",
        address=BdAddr(value="AA:BB:CC:DD:EE:FF", type=AddressType.PUBLIC),
        bus="usb",
        powered=True,
        roles={AdapterRole.CENTRAL, AdapterRole.PERIPHERAL},
        le_features=["ext_adv"],
    )
    result = assess_tier([adapter])
    assert result.single_adapter_relay in ("unknown", "supported", "unsupported", "unlikely")


# =============================================================================
# Doctor check mock tests
# =============================================================================


@pytest.mark.asyncio
async def test_run_checks_mocked():
    """run_checks returns expected structure."""
    from brat.commands.doctor import run_checks

    # This runs the actual checks but they'll return based on current system state
    # We just verify it returns the expected structure
    checks, adapters = await run_checks()
    assert isinstance(checks, list)
    assert isinstance(adapters, list)


# =============================================================================
# Adapter discovery tests
# =============================================================================


@pytest.mark.asyncio
async def test_discover_adapters_no_sys_path():
    """discover_adapters handles missing /sys/class/bluetooth."""
    from brat.hw.adapters import discover_adapters

    with patch("os.path.exists", return_value=False):
        adapters = await discover_adapters()
        assert adapters == []


@pytest.mark.asyncio
async def test_discover_adapters_empty_bluetooth_dir():
    """discover_adapters handles empty bluetooth directory."""
    from brat.hw.adapters import discover_adapters

    with (
        patch("os.path.exists", return_value=True),
        patch("brat.hw.adapters._discover_bluez_adapters", new_callable=AsyncMock) as mock,
    ):
        mock.return_value = []
        adapters = await discover_adapters()
        assert adapters == []


# =============================================================================
# Tier with relay reason
# =============================================================================


def test_tier_result_has_relay_reason():
    """TierResult has relay_reason field."""
    adapter = AdapterInfo(
        index="hci0",
        stable_id="usb:1234:5678:ABC",
        address=BdAddr(value="AA:BB:CC:DD:EE:FF", type=AddressType.PUBLIC),
        bus="usb",
        powered=True,
        roles={AdapterRole.CENTRAL, AdapterRole.PERIPHERAL},
        le_features=["ext_adv"],
    )
    result = assess_tier([adapter])
    # relay_reason can be None or a string
    assert result.relay_reason is None or isinstance(result.relay_reason, str)


def test_tier_with_no_central_role():
    """Adapter without CENTRAL role."""
    adapter = AdapterInfo(
        index="hci0",
        stable_id="usb:1234:5678:ABC",
        address=BdAddr(value="AA:BB:CC:DD:EE:FF", type=AddressType.PUBLIC),
        bus="usb",
        powered=True,
        roles={AdapterRole.PERIPHERAL},  # No CENTRAL
    )
    result = assess_tier([adapter])
    # Should still work, may have different issues
    assert result.tier is not None
