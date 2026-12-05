"""Tests for hw/adapters.py with mocked sysfs/D-Bus/btmgmt.

These tests run without real hardware by mocking:
- /sys/class/bluetooth filesystem
- subprocess calls to btmgmt
- D-Bus connections
"""

from __future__ import annotations

from pathlib import Path
from unittest import mock

import pytest

from brat.hw.adapters import (
    discover_adapters,
)
from brat.hw.mgmt import (
    btmgmt_info,
    btmgmt_power,
    btmgmt_static_addr,
    parse_btmgmt_info,
)
from brat.hw.setup import generate_static_addr, setup_adapter
from brat.hw.tiers import (
    Tier,
    apply_quirks,
    assess_tier,
)
from brat.model.adapter import AdapterInfo, AdapterRole
from brat.model.address import AddressType, BdAddr

# =============================================================================
# Fixtures for mocked sysfs
# =============================================================================


@pytest.fixture
def mock_sysfs(tmp_path: Path):
    """Create a mock /sys/class/bluetooth structure."""

    def _create(adapters: list[dict]) -> Path:
        bt_path = tmp_path / "sys" / "class" / "bluetooth"
        bt_path.mkdir(parents=True)

        for adapter in adapters:
            hci = adapter.get("index", "hci0")
            hci_path = bt_path / hci
            hci_path.mkdir()

            # Write address file
            if "address" in adapter:
                (hci_path / "address").write_text(adapter["address"] + "\n")

            # Write other sysfs attributes
            for attr in ["manufacturer", "type"]:
                if attr in adapter:
                    (hci_path / attr).write_text(str(adapter[attr]) + "\n")

            # Create device symlink for USB detection
            if "device_path" in adapter:
                device_target = tmp_path / adapter["device_path"]
                device_target.mkdir(parents=True, exist_ok=True)
                (hci_path / "device").symlink_to(device_target)

                # Add USB info if specified
                if "vid" in adapter and "pid" in adapter:
                    (device_target / "idVendor").write_text(adapter["vid"])
                    (device_target / "idProduct").write_text(adapter["pid"])
                if "serial" in adapter:
                    (device_target / "serial").write_text(adapter["serial"])

        return bt_path

    return _create


@pytest.fixture
def mock_btmgmt():
    """Mock btmgmt subprocess calls."""

    def _mock(responses: dict[tuple[str, ...], tuple[int, str, str]]):
        """Create mock that returns specific responses for argument patterns.

        Args:
            responses: Dict mapping arg tuple to (returncode, stdout, stderr)
        """

        def mock_run(cmd, **kwargs):
            # Find matching response
            args = tuple(cmd[1:]) if cmd and cmd[0].endswith("btmgmt") else tuple(cmd)

            for pattern, (rc, stdout, stderr) in responses.items():
                if args == pattern or (len(pattern) == 1 and pattern[0] in args):
                    result = mock.MagicMock()
                    result.returncode = rc
                    result.stdout = stdout
                    result.stderr = stderr
                    return result

            # Default: command not found
            result = mock.MagicMock()
            result.returncode = 1
            result.stdout = ""
            result.stderr = "Unknown command"
            return result

        return mock.patch("subprocess.run", side_effect=mock_run)

    return _mock


# =============================================================================
# Test: No adapter
# =============================================================================


@pytest.mark.asyncio
async def test_no_adapter_returns_empty_list(tmp_path: Path):
    """No adapters: discover_adapters returns empty list."""
    bt_path = tmp_path / "sys" / "class" / "bluetooth"
    bt_path.mkdir(parents=True)

    with (
        mock.patch("brat.hw.adapters.os.path.exists", return_value=True),
        mock.patch("brat.hw.adapters.Path") as mock_path,
        mock.patch("brat.hw.adapters._discover_bluez_adapters", return_value=[]),
    ):
        mock_path.return_value.exists.return_value = True
        mock_path.return_value.iterdir.return_value = []
        adapters = await discover_adapters()

    assert adapters == []


# =============================================================================
# Test: bluetoothd down
# =============================================================================


def test_bluetoothd_down_btmgmt_fails():
    """bluetoothd down: btmgmt info returns error."""
    with (
        mock.patch("shutil.which", return_value="/usr/bin/btmgmt"),
        mock.patch("subprocess.run") as mock_run,
    ):
        mock_run.return_value.returncode = 1
        mock_run.return_value.stdout = ""
        mock_run.return_value.stderr = "Failed to open management socket"

        result = btmgmt_info()

        assert not result.success
        assert "socket" in result.stderr.lower() or result.returncode != 0


# =============================================================================
# Test: rfkill blocked
# =============================================================================


def test_rfkill_blocked_btmgmt_power_fails():
    """rfkill blocked: btmgmt power on fails."""
    with (
        mock.patch("shutil.which", return_value="/usr/bin/btmgmt"),
        mock.patch("subprocess.run") as mock_run,
    ):
        mock_run.return_value.returncode = 1
        mock_run.return_value.stdout = ""
        mock_run.return_value.stderr = "Blocked through rfkill"

        result = btmgmt_power("hci0", on=True)

        assert not result.success
        assert "rfkill" in result.stderr.lower()


# =============================================================================
# Test: powered off
# =============================================================================


def test_adapter_powered_off_in_btmgmt_info():
    """Adapter powered off is detected from btmgmt info."""
    info_output = """hci0:   Primary controller
        addr 00:11:22:33:44:55 version 10 manufacturer 2
        supported settings: powered le bredr
        current settings: le bredr
        name test-adapter
"""
    parsed = parse_btmgmt_info(info_output)

    # 'powered' not in current_settings means powered off
    assert "powered" not in parsed.get("current_settings", [])
    assert "le" in parsed.get("current_settings", [])


# =============================================================================
# Test: permission denied
# =============================================================================


def test_permission_denied_raises_with_sudo_hint():
    """Permission denied: raises PermissionError with sudo command."""
    from brat.core.errors import PermissionError

    with (
        mock.patch("shutil.which", return_value="/usr/bin/btmgmt"),
        mock.patch("subprocess.run") as mock_run,
    ):
        mock_run.return_value.returncode = 1
        mock_run.return_value.stdout = ""
        mock_run.return_value.stderr = "Permission denied"

        with pytest.raises(PermissionError) as exc_info:
            btmgmt_power("hci0", on=True)

        assert "sudo" in exc_info.value.hint.lower()
        assert "btmgmt" in exc_info.value.hint


# =============================================================================
# Test: Tiers (SPEC-00 §7.3 updated)
# Tier 0 = no adapter
# Tier 1 = ≥1 working LE adapter → all commands ready
# Tier 2 = ≥2 adapters with distinct stable_ids → adds relay
# Tiers depend ONLY on hardware. Missing Python extras show as "blocked".
# =============================================================================


def test_one_working_adapter_tier1():
    """One working adapter: Tier 1 - all commands ready (hardware)."""
    adapter = AdapterInfo(
        index="hci0",
        stable_id="usb:1234:5678:ABC",
        address=BdAddr(value="00:11:22:33:44:55", type=AddressType.PUBLIC),
        bus="usb",
        powered=True,
        roles={AdapterRole.CENTRAL},
    )

    assessment = assess_tier([adapter])

    # Tier depends ONLY on hardware
    assert assessment.tier == Tier.TIER_1

    # Check ready_for list - all commands should be listed
    cmd_names = {r.command for r in assessment.ready_for}
    assert cmd_names >= {"scan", "enum", "posture", "clone", "drive"}

    # impersonate/inject may be blocked by missing bless (Python extra)
    # but that's in ready_for, not a lower tier
    imp = next((r for r in assessment.ready_for if r.command == "impersonate"), None)
    assert imp is not None  # Command is listed regardless of bless


def test_one_working_adapter_bless_blocked_not_lower_tier():
    """Missing bless shows as 'blocked' in ready_for, not lower tier."""
    adapter = AdapterInfo(
        index="hci0",
        stable_id="usb:1234:5678:ABC",
        address=BdAddr(value="00:11:22:33:44:55", type=AddressType.PUBLIC),
        bus="usb",
        powered=True,
        roles={AdapterRole.CENTRAL},
    )

    # Mock bless as unavailable
    with mock.patch("brat.hw.tiers._check_extra_available") as mock_check:
        mock_check.return_value = (False, "run uv sync --extra peripheral")
        assessment = assess_tier([adapter])

    # Tier is still 1 (hardware-only)
    assert assessment.tier == Tier.TIER_1

    # impersonate shows as blocked, not missing
    imp = next((r for r in assessment.ready_for if r.command == "impersonate"), None)
    assert imp is not None
    assert imp.ready is False
    assert "uv sync" in imp.blocked_by


def test_two_adapters_tier2_relay_ready():
    """Two adapters with distinct stable_ids: Tier 2 (adds relay)."""
    adapter1 = AdapterInfo(
        index="hci0",
        stable_id="usb:1234:5678:A",
        address=BdAddr(value="00:11:22:33:44:55", type=AddressType.PUBLIC),
        bus="usb",
        powered=True,
        roles={AdapterRole.CENTRAL},
    )
    adapter2 = AdapterInfo(
        index="hci1",
        stable_id="usb:1234:5678:B",
        address=BdAddr(value="00:11:22:33:44:66", type=AddressType.PUBLIC),
        bus="usb",
        powered=True,
        roles={AdapterRole.CENTRAL},
    )

    assessment = assess_tier([adapter1, adapter2])

    assert assessment.tier == Tier.TIER_2  # Two adapters = Tier 2

    # relay should be in ready_for
    relay = next((r for r in assessment.ready_for if r.command == "relay"), None)
    assert relay is not None


def test_two_adapters_same_stable_id_stays_tier1():
    """Two adapters with SAME stable_id: stays Tier 1 (duplicates?)."""
    adapter1 = AdapterInfo(
        index="hci0",
        stable_id="usb:1234:5678:SAME",
        address=BdAddr(value="00:11:22:33:44:55", type=AddressType.PUBLIC),
        bus="usb",
        powered=True,
        roles={AdapterRole.CENTRAL},
    )
    adapter2 = AdapterInfo(
        index="hci1",
        stable_id="usb:1234:5678:SAME",  # Same stable_id
        address=BdAddr(value="00:11:22:33:44:66", type=AddressType.PUBLIC),
        bus="usb",
        powered=True,
        roles={AdapterRole.CENTRAL},
    )

    assessment = assess_tier([adapter1, adapter2])

    assert assessment.tier == Tier.TIER_1  # Same stable_id = not distinct
    assert any("same stable_id" in issue.lower() for issue in assessment.issues)


# =============================================================================
# Test: Zephyr nRF52840 with zero address
# =============================================================================


def test_zephyr_nrf52840_zero_address():
    """Zephyr nRF52840 dongle: flagged with zero address problem."""
    adapter = AdapterInfo(
        index="hci0",
        stable_id="usb:2fe3:000b:ABC",
        address=BdAddr(value="00:00:00:00:00:00", type=AddressType.PUBLIC),
        bus="usb",
        usb_vid_pid="2fe3:000b",
        powered=True,
        roles={AdapterRole.CENTRAL},
    )

    # Apply quirks
    updated = apply_quirks(adapter)

    assert updated.chipset_guess == "nRF52840 (Zephyr hci_usb)"
    assert updated.address_problem == "zero_public_address"
    assert updated.has_zero_address is True

    # Zero address means not usable
    assert updated.is_usable is False


def test_zephyr_needs_setup_message():
    """Zephyr adapter needs setup shows in assessment issues."""
    adapter = AdapterInfo(
        index="hci0",
        stable_id="usb:2fe3:000b:ABC",
        address=BdAddr(value="00:00:00:00:00:00", type=AddressType.PUBLIC),
        bus="usb",
        powered=True,
        roles={AdapterRole.CENTRAL},
    )

    assessment = assess_tier([adapter])

    assert assessment.tier == Tier.TIER_0  # Not usable (zero address)
    assert any("zero address" in issue.lower() for issue in assessment.issues)


# =============================================================================
# Test: CSR8510 flagged ble_unreliable
# =============================================================================


def test_csr8510_flagged_ble_unreliable():
    """CSR8510 adapter: flagged as BLE unreliable."""
    adapter = AdapterInfo(
        index="hci0",
        stable_id="usb:0a12:0001:ABC",
        address=BdAddr(value="00:11:22:33:44:55", type=AddressType.PUBLIC),
        bus="usb",
        usb_vid_pid="0a12:0001",
        powered=True,
        roles={AdapterRole.CENTRAL},
    )

    updated = apply_quirks(adapter)

    assert updated.chipset_guess == "CSR8510"
    assert updated.ble_unreliable is True


def test_csr8510_warning_in_assessment():
    """CSR8510 shows warning in tier assessment."""
    adapter = AdapterInfo(
        index="hci0",
        stable_id="usb:0a12:0001:ABC",
        address=BdAddr(value="00:11:22:33:44:55", type=AddressType.PUBLIC),
        bus="usb",
        powered=True,
        roles={AdapterRole.CENTRAL},
        ble_unreliable=True,
    )

    assessment = assess_tier([adapter])

    assert any("unreliable" in issue.lower() for issue in assessment.issues)


# =============================================================================
# Test: Intel flagged shares_radio_with_wifi
# =============================================================================


def test_intel_flagged_shares_radio_with_wifi():
    """Intel adapter: flagged as sharing radio with WiFi."""
    adapter = AdapterInfo(
        index="hci0",
        stable_id="usb:8087:0a2a:ABC",
        address=BdAddr(value="00:11:22:33:44:55", type=AddressType.PUBLIC),
        bus="usb",
        usb_vid_pid="8087:0a2a",
        powered=True,
        roles={AdapterRole.CENTRAL},
    )

    updated = apply_quirks(adapter)

    assert "Intel" in updated.chipset_guess
    assert updated.shares_radio_with_wifi is True


def test_intel_wifi_warning_in_assessment():
    """Intel WiFi-sharing shows warning in tier assessment."""
    adapter = AdapterInfo(
        index="hci0",
        stable_id="usb:8087:0a2a:ABC",
        address=BdAddr(value="00:11:22:33:44:55", type=AddressType.PUBLIC),
        bus="usb",
        powered=True,
        roles={AdapterRole.CENTRAL},
        shares_radio_with_wifi=True,
    )

    assessment = assess_tier([adapter])

    assert any("wifi" in issue.lower() for issue in assessment.issues)


# =============================================================================
# Test: single_adapter_relay = supported / unlikely / unknown
# =============================================================================


def test_single_adapter_relay_supported():
    """Single adapter relay: supported with extended advertising."""
    adapter = AdapterInfo(
        index="hci0",
        stable_id="usb:0bda:8771:ABC",
        address=BdAddr(value="00:11:22:33:44:55", type=AddressType.PUBLIC),
        bus="usb",
        usb_vid_pid="0bda:8771",  # RTL8761B - peripheral capable
        powered=True,
        roles={AdapterRole.CENTRAL, AdapterRole.PERIPHERAL},
        le_features=["extended_advertising", "le_2m_phy"],
    )

    # Apply quirks to get peripheral capability
    updated = apply_quirks(adapter)
    assessment = assess_tier([updated])

    # Relay check from controller data, not chip names
    assert assessment.single_adapter_relay == "supported"
    assert (
        "multi-role" in assessment.relay_reason.lower()
        or "extended" in assessment.relay_reason.lower()
    )


def test_single_adapter_relay_unlikely():
    """Single adapter relay: unlikely without extended advertising."""
    adapter = AdapterInfo(
        index="hci0",
        stable_id="usb:0bda:8771:ABC",
        address=BdAddr(value="00:11:22:33:44:55", type=AddressType.PUBLIC),
        bus="usb",
        usb_vid_pid="0bda:8771",  # RTL8761B - peripheral capable
        powered=True,
        roles={AdapterRole.CENTRAL, AdapterRole.PERIPHERAL},
        le_features=[],  # No extended advertising
    )

    updated = apply_quirks(adapter)
    assessment = assess_tier([updated])

    assert assessment.single_adapter_relay == "unlikely"


def test_single_adapter_relay_unknown():
    """Single adapter relay: unknown for unrecognized hardware."""
    adapter = AdapterInfo(
        index="hci0",
        stable_id="usb:ffff:ffff:ABC",
        address=BdAddr(value="00:11:22:33:44:55", type=AddressType.PUBLIC),
        bus="usb",
        usb_vid_pid="ffff:ffff",  # Unknown
        powered=True,
        roles={AdapterRole.CENTRAL},
        le_features=[],
    )

    assessment = assess_tier([adapter])

    assert assessment.single_adapter_relay == "unknown"
    assert (
        "unknown" in assessment.relay_reason.lower()
        or "unreadable" in assessment.relay_reason.lower()
    )


# =============================================================================
# Test: Setup idempotency
# =============================================================================


def test_setup_idempotent_no_change_on_second_run():
    """adapter setup is idempotent: second run changes nothing."""
    adapter = AdapterInfo(
        index="hci0",
        stable_id="usb:1234:5678:ABC",
        address=BdAddr(value="C0:11:22:33:44:55", type=AddressType.RANDOM_STATIC),
        bus="usb",
        powered=True,
        roles={AdapterRole.CENTRAL},
    )

    # Mock btmgmt info to return already-configured state
    with (
        mock.patch("shutil.which", return_value="/usr/bin/btmgmt"),
        mock.patch("subprocess.run") as mock_run,
    ):
        # btmgmt info returns configured state
        mock_run.return_value.returncode = 0
        mock_run.return_value.stdout = """hci0:   Primary controller
        addr C0:11:22:33:44:55 version 10 manufacturer 2
        supported settings: powered le bredr static-addr
        current settings: powered le bredr
        name test-adapter
"""
        mock_run.return_value.stderr = ""

        result = setup_adapter(adapter)

        # Should not have changed anything
        assert result.success is True
        assert result.changed is False
        assert "already configured" in result.message.lower()


def test_setup_generates_consistent_static_addr():
    """Static address generation is consistent for same seed."""
    seed = "usb:1234:5678:ABC123"

    addr1 = generate_static_addr(seed)
    addr2 = generate_static_addr(seed)

    assert addr1 == addr2

    # Verify it's a valid static random address (first byte has bits 7:6 = 11)
    first_byte = int(addr1.split(":")[0], 16)
    assert (first_byte & 0xC0) == 0xC0


def test_static_addr_has_top_two_bits_11():
    """Generated static address has top two bits = 11."""
    # Test multiple seeds
    for seed in ["test1", "test2", "usb:ffff:ffff:serial", "some-long-stable-id"]:
        addr = generate_static_addr(seed)
        first_byte = int(addr.split(":")[0], 16)

        # Top two bits must be 11
        assert (first_byte & 0xC0) == 0xC0, f"seed={seed} addr={addr}"


def test_static_addr_not_all_ones():
    """Generated static address is not all-ones (reserved)."""
    from brat.hw.setup import validate_static_addr

    # Test many seeds to ensure none produce all-ones
    for i in range(100):
        seed = f"test-seed-{i}"
        addr = generate_static_addr(seed)
        bytes_ = [int(b, 16) for b in addr.split(":")]

        # Not all 0xFF
        assert not (bytes_[0] == 0xFF and all(b == 0xFF for b in bytes_[1:])), f"all-ones: {addr}"

        # Validation should pass
        valid, err = validate_static_addr(addr)
        assert valid, f"seed={seed} addr={addr} err={err}"


def test_validate_static_addr_rejects_invalid():
    """validate_static_addr rejects invalid addresses."""
    from brat.hw.setup import validate_static_addr

    # Invalid format
    valid, err = validate_static_addr("not-an-address")
    assert not valid
    assert "format" in err.lower()

    # Top two bits not 11
    valid, err = validate_static_addr("00:11:22:33:44:55")  # 00 = 00xxxxxx
    assert not valid
    assert "top two bits" in err.lower()

    # All-ones is reserved
    valid, err = validate_static_addr("FF:FF:FF:FF:FF:FF")
    assert not valid
    assert "reserved" in err.lower()

    # Valid static address
    valid, err = validate_static_addr("C0:11:22:33:44:55")  # C0 = 11xxxxxx
    assert valid


# =============================================================================
# Test: btmgmt argument validation
# =============================================================================


def test_btmgmt_rejects_invalid_hci_index():
    """btmgmt rejects invalid HCI index."""
    with pytest.raises(ValueError, match="Invalid HCI index"):
        btmgmt_power("hci-invalid", on=True)

    with pytest.raises(ValueError, match="Invalid HCI index"):
        btmgmt_power("../etc/passwd", on=True)


def test_btmgmt_rejects_invalid_bdaddr():
    """btmgmt rejects invalid BD_ADDR."""
    with mock.patch("shutil.which", return_value="/usr/bin/btmgmt"):
        with pytest.raises(ValueError, match="Invalid BD_ADDR"):
            btmgmt_static_addr("hci0", "not-an-address")

        with pytest.raises(ValueError, match="Invalid BD_ADDR"):
            btmgmt_static_addr("hci0", "00:11:22:33:44")  # Too short


def test_btmgmt_shell_false():
    """btmgmt always uses shell=False."""
    with (
        mock.patch("shutil.which", return_value="/usr/bin/btmgmt"),
        mock.patch("subprocess.run") as mock_run,
    ):
        mock_run.return_value.returncode = 0
        mock_run.return_value.stdout = "test"
        mock_run.return_value.stderr = ""

        btmgmt_info()

        # Verify shell=False was passed
        call_kwargs = mock_run.call_args.kwargs
        assert call_kwargs.get("shell") is False


# =============================================================================
# Test: parse_btmgmt_info
# =============================================================================


def test_parse_btmgmt_info_full():
    """parse_btmgmt_info extracts all fields."""
    output = """hci0:   Primary controller
        addr 00:11:22:33:44:55 version 10 manufacturer 2
        supported settings: powered connectable fast-connectable discoverable bondable link-security ssp br/edr hs le advertising secure-conn debug-keys privacy static-addr phy-configuration
        current settings: powered bondable ssp br/edr le secure-conn
        name test-adapter
        short name test
"""
    parsed = parse_btmgmt_info(output)

    assert parsed["index"] == "hci0"
    assert parsed["addr"] == "00:11:22:33:44:55"
    assert parsed["version"] == 10
    assert parsed["manufacturer"] == 2
    assert "powered" in parsed["supported_settings"]
    assert "powered" in parsed["current_settings"]
    assert parsed["name"] == "test-adapter"
    assert parsed["short_name"] == "test"
