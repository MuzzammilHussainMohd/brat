"""Coverage tests for brat/hw/setup.py.

Target: ≥85% coverage on setup module.
Uses btmgmt fixtures from M0.
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from brat.hw.setup import (
    SetupResult,
    check_setup_needed,
    generate_static_addr,
    setup_adapter,
    validate_static_addr,
)
from brat.model.adapter import AdapterInfo
from brat.model.address import AddressType, BdAddr


class TestGenerateStaticAddr:
    """Tests for generate_static_addr."""

    def test_generates_valid_format(self) -> None:
        """Generated address has valid format."""
        addr = generate_static_addr("test-seed")
        parts = addr.split(":")
        assert len(parts) == 6
        for part in parts:
            assert len(part) == 2
            int(part, 16)  # Should parse as hex

    def test_deterministic(self) -> None:
        """Same seed produces same address."""
        addr1 = generate_static_addr("test-seed-123")
        addr2 = generate_static_addr("test-seed-123")
        assert addr1 == addr2

    def test_different_seeds_different_addresses(self) -> None:
        """Different seeds produce different addresses."""
        addr1 = generate_static_addr("seed-a")
        addr2 = generate_static_addr("seed-b")
        assert addr1 != addr2

    def test_top_bits_are_11(self) -> None:
        """First byte has top two bits set to 11."""
        addr = generate_static_addr("any-seed")
        first_byte = int(addr.split(":")[0], 16)
        assert (first_byte & 0xC0) == 0xC0

    def test_all_ones_avoided(self) -> None:
        """All-ones address is avoided."""
        # This is hard to trigger naturally, but we can check the logic
        # by creating a hash that would result in all 0xFF bytes
        addr = generate_static_addr("any-seed")
        assert addr.upper() != "FF:FF:FF:FF:FF:FF"


class TestValidateStaticAddr:
    """Tests for validate_static_addr."""

    def test_valid_address(self) -> None:
        """Valid static random address."""
        # First byte must have top 2 bits = 11 (C0 or higher)
        valid, msg = validate_static_addr("C0:11:22:33:44:55")
        assert valid is True
        assert msg == ""

    def test_valid_uppercase(self) -> None:
        """Valid address in uppercase."""
        valid, msg = validate_static_addr("D5:AA:BB:CC:DD:EE")
        assert valid is True

    def test_valid_lowercase(self) -> None:
        """Valid address in lowercase."""
        valid, msg = validate_static_addr("c0:11:22:33:44:55")
        assert valid is True

    def test_invalid_format_too_short(self) -> None:
        """Invalid format - too short."""
        valid, msg = validate_static_addr("AA:BB:CC")
        assert valid is False
        assert "Invalid format" in msg

    def test_invalid_format_no_colons(self) -> None:
        """Invalid format - no colons."""
        valid, msg = validate_static_addr("AABBCCDDEEFF")
        assert valid is False
        assert "Invalid format" in msg

    def test_invalid_top_bits_00(self) -> None:
        """Invalid - top bits are 00."""
        valid, msg = validate_static_addr("00:11:22:33:44:55")
        assert valid is False
        assert "Top two bits" in msg

    def test_invalid_top_bits_01(self) -> None:
        """Invalid - top bits are 01."""
        valid, msg = validate_static_addr("40:11:22:33:44:55")
        assert valid is False
        assert "Top two bits" in msg

    def test_invalid_top_bits_10(self) -> None:
        """Invalid - top bits are 10."""
        valid, msg = validate_static_addr("80:11:22:33:44:55")
        assert valid is False
        assert "Top two bits" in msg

    def test_invalid_all_ones(self) -> None:
        """Invalid - all ones reserved."""
        valid, msg = validate_static_addr("FF:FF:FF:FF:FF:FF")
        assert valid is False
        assert "reserved" in msg


class TestCheckSetupNeeded:
    """Tests for check_setup_needed."""

    def test_zero_address_needs_setup(self) -> None:
        """Zero address adapter needs setup."""
        adapter = AdapterInfo(
            index="hci0",
            stable_id="usb:1234:5678:ABC",
            address=None,  # Zero address
            bus="usb",
            powered=True,
        )
        needs, reason = check_setup_needed(adapter)
        assert needs is True
        assert "zero" in reason.lower()

    def test_not_powered_needs_setup(self) -> None:
        """Unpowered adapter needs setup."""
        adapter = AdapterInfo(
            index="hci0",
            stable_id="usb:1234:5678:ABC",
            address=BdAddr(value="AA:BB:CC:DD:EE:FF", type=AddressType.PUBLIC),
            bus="usb",
            powered=False,
        )
        needs, reason = check_setup_needed(adapter)
        assert needs is True
        assert "powered" in reason.lower()

    def test_configured_no_setup_needed(self) -> None:
        """Configured adapter needs no setup."""
        adapter = AdapterInfo(
            index="hci0",
            stable_id="usb:1234:5678:ABC",
            address=BdAddr(value="AA:BB:CC:DD:EE:FF", type=AddressType.PUBLIC),
            bus="usb",
            powered=True,
        )
        needs, reason = check_setup_needed(adapter)
        assert needs is False
        assert "no setup needed" in reason.lower()


class TestSetupAdapter:
    """Tests for setup_adapter."""

    def _make_adapter(
        self,
        index: str = "hci0",
        address: str | None = "AA:BB:CC:DD:EE:FF",
        powered: bool = True,
    ) -> AdapterInfo:
        """Create a test adapter."""
        return AdapterInfo(
            index=index,
            stable_id=f"usb:1234:5678:{index}",
            address=BdAddr(value=address, type=AddressType.PUBLIC) if address else None,
            bus="usb",
            powered=powered,
        )

    def test_btmgmt_info_fails(self) -> None:
        """setup_adapter fails if btmgmt info fails."""
        adapter = self._make_adapter()

        with patch("brat.hw.setup.btmgmt_info") as mock_info:
            mock_info.return_value = MagicMock(
                success=False,
                stdout="",
                stderr="Permission denied",
            )

            result = setup_adapter(adapter)
            assert result.success is False
            assert "Permission denied" in result.errors[0]

    def test_already_configured(self) -> None:
        """Adapter already configured returns unchanged."""
        adapter = self._make_adapter(address="C0:11:22:33:44:55")

        with patch("brat.hw.setup.btmgmt_info") as mock_info:
            with patch("brat.hw.setup.parse_btmgmt_info") as mock_parse:
                mock_info.return_value = MagicMock(
                    success=True,
                    stdout="...",
                    stderr="",
                )
                mock_parse.return_value = {
                    "current_settings": ["powered"],
                    "supported_settings": ["static-addr"],
                    "addr": "C0:11:22:33:44:55",
                }

                result = setup_adapter(adapter)
                assert result.success is True
                # Already configured, so no change
                assert result.changed is False

    def test_zero_address_no_static_addr_support(self) -> None:
        """Zero address adapter without static-addr support fails."""
        adapter = AdapterInfo(
            index="hci0",
            stable_id="usb:1234:5678:ABC",
            address=None,  # This triggers has_zero_address
            bus="usb",
            powered=True,
        )

        with patch("brat.hw.setup.btmgmt_info") as mock_info:
            with patch("brat.hw.setup.parse_btmgmt_info") as mock_parse:
                mock_info.return_value = MagicMock(
                    success=True,
                    stdout="...",
                    stderr="",
                )
                mock_parse.return_value = {
                    "current_settings": ["powered"],
                    "supported_settings": [],  # No static-addr support
                    "addr": "00:00:00:00:00:00",
                }

                result = setup_adapter(adapter)
                assert result.success is False
                assert any("static-addr" in e for e in result.errors)

    def test_power_off_fails(self) -> None:
        """Setup fails if power off fails."""
        adapter = AdapterInfo(
            index="hci0",
            stable_id="usb:1234:5678:ABC",
            address=None,
            bus="usb",
            powered=True,
        )

        with patch("brat.hw.setup.btmgmt_info") as mock_info:
            with patch("brat.hw.setup.parse_btmgmt_info") as mock_parse:
                with patch("brat.hw.setup.btmgmt_power") as mock_power:
                    mock_info.return_value = MagicMock(
                        success=True,
                        stdout="...",
                        stderr="",
                    )
                    mock_parse.return_value = {
                        "current_settings": ["powered"],
                        "supported_settings": ["static-addr"],
                        "addr": "00:00:00:00:00:00",
                    }
                    mock_power.return_value = MagicMock(
                        success=False,
                        stdout="",
                        stderr="Device busy",
                    )

                    result = setup_adapter(adapter)
                    assert result.success is False
                    assert "power off" in result.message.lower()

    def test_set_static_addr_fails(self) -> None:
        """Setup fails if static-addr command fails."""
        adapter = AdapterInfo(
            index="hci0",
            stable_id="usb:1234:5678:ABC",
            address=None,
            bus="usb",
            powered=True,
        )

        with patch("brat.hw.setup.btmgmt_info") as mock_info:
            with patch("brat.hw.setup.parse_btmgmt_info") as mock_parse:
                with patch("brat.hw.setup.btmgmt_power") as mock_power:
                    with patch("brat.hw.setup.btmgmt_static_addr") as mock_addr:
                        mock_info.return_value = MagicMock(success=True, stdout="...", stderr="")
                        mock_parse.return_value = {
                            "current_settings": ["powered"],
                            "supported_settings": ["static-addr"],
                            "addr": "00:00:00:00:00:00",
                        }
                        mock_power.return_value = MagicMock(success=True, stdout="", stderr="")
                        mock_addr.return_value = MagicMock(
                            success=False, stdout="", stderr="Invalid address"
                        )

                        result = setup_adapter(adapter)
                        assert result.success is False
                        assert "static address" in result.message.lower()

    def test_successful_setup(self) -> None:
        """Successful adapter setup."""
        adapter = AdapterInfo(
            index="hci0",
            stable_id="usb:1234:5678:ABC",
            address=None,
            bus="usb",
            powered=True,
        )

        with patch("brat.hw.setup.btmgmt_info") as mock_info:
            with patch("brat.hw.setup.parse_btmgmt_info") as mock_parse:
                with patch("brat.hw.setup.btmgmt_power") as mock_power:
                    with patch("brat.hw.setup.btmgmt_static_addr") as mock_addr:
                        mock_info.return_value = MagicMock(success=True, stdout="...", stderr="")
                        mock_parse.return_value = {
                            "current_settings": ["powered"],
                            "supported_settings": ["static-addr"],
                            "addr": "00:00:00:00:00:00",
                        }
                        mock_power.return_value = MagicMock(success=True, stdout="", stderr="")
                        mock_addr.return_value = MagicMock(success=True, stdout="", stderr="")

                        result = setup_adapter(adapter)
                        assert result.success is True
                        assert result.changed is True
                        assert len(result.actions) >= 2  # Power off + set addr

    def test_power_on_warning_already_powered(self) -> None:
        """Power on failure with 'already powered' is a warning, not error."""
        adapter = AdapterInfo(
            index="hci0",
            stable_id="usb:1234:5678:ABC",
            address=None,
            bus="usb",
            powered=True,
        )

        with patch("brat.hw.setup.btmgmt_info") as mock_info:
            with patch("brat.hw.setup.parse_btmgmt_info") as mock_parse:
                with patch("brat.hw.setup.btmgmt_power") as mock_power:
                    with patch("brat.hw.setup.btmgmt_static_addr") as mock_addr:
                        mock_info.return_value = MagicMock(success=True, stdout="...", stderr="")
                        mock_parse.return_value = {
                            "current_settings": ["powered"],
                            "supported_settings": ["static-addr"],
                            "addr": "00:00:00:00:00:00",
                        }
                        # Power off succeeds, then power on fails with "already powered"
                        mock_power.side_effect = [
                            MagicMock(success=True, stdout="", stderr=""),
                            MagicMock(
                                success=False,
                                stdout="",
                                stderr="Already powered on",
                            ),
                        ]
                        mock_addr.return_value = MagicMock(success=True, stdout="", stderr="")

                        result = setup_adapter(adapter)
                        # Should still succeed even though power on failed
                        assert result.success is True

    def test_force_reconfigures(self) -> None:
        """Force flag reconfigures even if already configured."""
        adapter = AdapterInfo(
            index="hci0",
            stable_id="usb:1234:5678:ABC",
            address=BdAddr(value="C0:11:22:33:44:55", type=AddressType.PUBLIC),
            bus="usb",
            powered=True,
        )

        with patch("brat.hw.setup.btmgmt_info") as mock_info:
            with patch("brat.hw.setup.parse_btmgmt_info") as mock_parse:
                with patch("brat.hw.setup.btmgmt_power") as mock_power:
                    with patch("brat.hw.setup.btmgmt_static_addr") as mock_addr:
                        mock_info.return_value = MagicMock(success=True, stdout="...", stderr="")
                        mock_parse.return_value = {
                            "current_settings": ["powered"],
                            "supported_settings": ["static-addr"],
                            "addr": "C0:11:22:33:44:55",
                        }
                        mock_power.return_value = MagicMock(success=True, stdout="", stderr="")
                        mock_addr.return_value = MagicMock(success=True, stdout="", stderr="")

                        result = setup_adapter(adapter, force=True)
                        assert result.changed is True


class TestSetupResult:
    """Tests for SetupResult dataclass."""

    def test_setup_result_creation(self) -> None:
        """SetupResult can be created."""
        result = SetupResult(
            index="hci0",
            success=True,
            changed=True,
            message="Configured",
            actions=["action1", "action2"],
            errors=[],
        )
        assert result.index == "hci0"
        assert result.success is True
        assert len(result.actions) == 2

    def test_setup_result_defaults(self) -> None:
        """SetupResult has sensible defaults."""
        result = SetupResult(
            index="hci0",
            success=False,
            changed=False,
            message="Failed",
        )
        assert result.actions == []
        assert result.errors == []
