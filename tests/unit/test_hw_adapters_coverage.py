"""Comprehensive tests for hw/adapters.py using fake sysfs.

Uses SysfsBuilder to test adapter discovery without real hardware.
Target: ≥85% coverage.
"""

from __future__ import annotations

from pathlib import Path
from unittest import mock

import pytest

from brat.hw.adapters import (
    _detect_bus,
    _discover_bluez_adapters,
    _find_usb_info,
    _hci_sort_key,
    _read_sysfs,
    _stable_id_for_hci,
    discover_adapters,
    get_adapter_by_id,
    wait_for_adapter,
)
from brat.model.address import AddressType


class TestReadSysfs:
    """Tests for _read_sysfs helper."""

    def test_reads_existing_file(self, tmp_path: Path) -> None:
        """Read existing file returns stripped content."""
        path = tmp_path / "test"
        path.write_text("hello\n")
        assert _read_sysfs(path) == "hello"

    def test_nonexistent_returns_none(self, tmp_path: Path) -> None:
        """Missing file returns None."""
        path = tmp_path / "nonexistent"
        assert _read_sysfs(path) is None

    def test_permission_error_returns_none(self, tmp_path: Path) -> None:
        """Permission error returns None."""
        path = tmp_path / "noperm"
        path.write_text("secret")
        path.chmod(0o000)
        try:
            result = _read_sysfs(path)
            assert result is None
        finally:
            path.chmod(0o644)


class TestHciSortKey:
    """Tests for _hci_sort_key helper."""

    def test_hci0_is_zero(self) -> None:
        assert _hci_sort_key("hci0") == 0

    def test_hci10_is_ten(self) -> None:
        assert _hci_sort_key("hci10") == 10

    def test_invalid_returns_999(self) -> None:
        assert _hci_sort_key("invalid") == 999

    def test_empty_returns_999(self) -> None:
        assert _hci_sort_key("") == 999


class TestDetectBus:
    """Tests for _detect_bus helper."""

    def test_no_device_path_is_virtual(self, tmp_path: Path) -> None:
        """Missing device path means virtual adapter."""
        hci_dir = tmp_path / "hci0"
        hci_dir.mkdir()
        assert _detect_bus(hci_dir) == "virtual"

    def test_usb_path(self, tmp_path: Path) -> None:
        """USB path in symlink target."""
        hci_dir = tmp_path / "hci0"
        hci_dir.mkdir()
        usb_target = tmp_path / "devices" / "usb1" / "1-2" / "device"
        usb_target.mkdir(parents=True)
        (hci_dir / "device").symlink_to(usb_target)
        assert _detect_bus(hci_dir) == "usb"

    def test_uart_path(self, tmp_path: Path) -> None:
        """UART path in symlink target."""
        hci_dir = tmp_path / "hci0"
        hci_dir.mkdir()
        uart_target = tmp_path / "devices" / "serial" / "ttyS0" / "device"
        uart_target.mkdir(parents=True)
        (hci_dir / "device").symlink_to(uart_target)
        assert _detect_bus(hci_dir) == "uart"

    def test_sdio_path(self, tmp_path: Path) -> None:
        """SDIO path in symlink target."""
        hci_dir = tmp_path / "hci0"
        hci_dir.mkdir()
        sdio_target = tmp_path / "devices" / "mmc0" / "sdio" / "device"
        sdio_target.mkdir(parents=True)
        (hci_dir / "device").symlink_to(sdio_target)
        assert _detect_bus(hci_dir) == "sdio"

    def test_pci_path(self, tmp_path: Path) -> None:
        """PCI path in symlink target."""
        hci_dir = tmp_path / "hci0"
        hci_dir.mkdir()
        pci_target = tmp_path / "devices" / "pci0000:00" / "0000:00:14.0" / "device"
        pci_target.mkdir(parents=True)
        (hci_dir / "device").symlink_to(pci_target)
        assert _detect_bus(hci_dir) == "pci"

    def test_unknown_path(self, tmp_path: Path) -> None:
        """Unknown path in symlink target."""
        hci_dir = tmp_path / "hci0"
        hci_dir.mkdir()
        unknown_target = tmp_path / "devices" / "unknown" / "device"
        unknown_target.mkdir(parents=True)
        (hci_dir / "device").symlink_to(unknown_target)
        assert _detect_bus(hci_dir) == "unknown"


class TestFindUsbInfo:
    """Tests for _find_usb_info helper."""

    def test_finds_usb_device_with_serial(self, tmp_path: Path) -> None:
        """Find USB device with VID, PID, serial."""
        usb_device = tmp_path / "devices" / "usb1" / "1-2" / "1-2.3"
        usb_device.mkdir(parents=True)
        (usb_device / "idVendor").write_text("0bda")
        (usb_device / "idProduct").write_text("8771")
        (usb_device / "serial").write_text("BRAT001")

        result = _find_usb_info(usb_device)
        assert result is not None
        vid, pid, serial, usb_path = result
        assert vid == "0bda"
        assert pid == "8771"
        assert serial == "BRAT001"

    def test_finds_usb_device_without_serial(self, tmp_path: Path) -> None:
        """Find USB device without serial number."""
        usb_device = tmp_path / "devices" / "usb1" / "1-2"
        usb_device.mkdir(parents=True)
        (usb_device / "idVendor").write_text("0bda")
        (usb_device / "idProduct").write_text("8771")

        result = _find_usb_info(usb_device)
        assert result is not None
        vid, pid, serial, usb_path = result
        assert vid == "0bda"
        assert pid == "8771"
        assert serial is None

    def test_non_usb_returns_none(self, tmp_path: Path) -> None:
        """Non-USB path returns None."""
        non_usb = tmp_path / "devices" / "platform" / "device"
        non_usb.mkdir(parents=True)
        result = _find_usb_info(non_usb)
        assert result is None


class TestStableIdForHci:
    """Tests for _stable_id_for_hci helper."""

    @pytest.mark.asyncio
    async def test_usb_with_serial(self, tmp_path: Path) -> None:
        """USB device with serial uses usb:<VID>:<PID>:<serial>."""
        hci_dir = tmp_path / "hci0"
        hci_dir.mkdir()
        (hci_dir / "address").write_text("00:11:22:33:44:55")

        usb_device = tmp_path / "devices" / "usb1" / "1-2"
        usb_device.mkdir(parents=True)
        (usb_device / "idVendor").write_text("0bda")
        (usb_device / "idProduct").write_text("8771")
        (usb_device / "serial").write_text("BRAT001")
        (hci_dir / "device").symlink_to(usb_device)

        stable_id = await _stable_id_for_hci(hci_dir)
        assert stable_id == "usb:0bda:8771:BRAT001"

    @pytest.mark.asyncio
    async def test_usb_without_serial(self, tmp_path: Path) -> None:
        """USB device without serial uses usb-path:<path>."""
        hci_dir = tmp_path / "hci0"
        hci_dir.mkdir()
        (hci_dir / "address").write_text("00:11:22:33:44:55")

        usb_device = tmp_path / "devices" / "usb1" / "1-2"
        usb_device.mkdir(parents=True)
        (usb_device / "idVendor").write_text("0bda")
        (usb_device / "idProduct").write_text("8771")
        (hci_dir / "device").symlink_to(usb_device)

        stable_id = await _stable_id_for_hci(hci_dir)
        assert stable_id.startswith("usb-path:")

    @pytest.mark.asyncio
    async def test_fallback_to_hci_address(self, tmp_path: Path) -> None:
        """Non-USB adapter falls back to hci<N>-<address>."""
        hci_dir = tmp_path / "hci0"
        hci_dir.mkdir()
        (hci_dir / "address").write_text("00:11:22:33:44:55")

        stable_id = await _stable_id_for_hci(hci_dir)
        assert stable_id == "hci0-001122334455"

    @pytest.mark.asyncio
    async def test_fallback_no_address(self, tmp_path: Path) -> None:
        """Missing address falls back to hci<N>."""
        hci_dir = tmp_path / "hci0"
        hci_dir.mkdir()

        stable_id = await _stable_id_for_hci(hci_dir)
        assert stable_id == "hci0"


class TestDiscoverBluezAdapters:
    """Tests for _discover_bluez_adapters."""

    @pytest.mark.asyncio
    async def test_no_bluetooth_path(self, tmp_path: Path) -> None:
        """Missing bluetooth path returns empty list."""
        with mock.patch(
            "brat.hw.adapters.Path",
            return_value=tmp_path / "nonexistent",
        ):
            adapters = await _discover_bluez_adapters()
            assert adapters == []

    @pytest.mark.asyncio
    async def test_discovers_single_adapter(self, tmp_path: Path) -> None:
        """Discovers a single adapter from sysfs."""
        bt_path = tmp_path / "sys" / "class" / "bluetooth"
        bt_path.mkdir(parents=True)

        hci_dir = bt_path / "hci0"
        hci_dir.mkdir()
        (hci_dir / "address").write_text("00:11:22:33:44:55")

        with mock.patch("brat.hw.adapters.Path", return_value=bt_path):
            adapters = await _discover_bluez_adapters()

        assert len(adapters) == 1
        assert adapters[0].index == "hci0"
        assert adapters[0].address.value == "00:11:22:33:44:55"

    @pytest.mark.asyncio
    async def test_skips_non_hci_entries(self, tmp_path: Path) -> None:
        """Skips non-hci entries in bluetooth directory."""
        bt_path = tmp_path / "sys" / "class" / "bluetooth"
        bt_path.mkdir(parents=True)

        hci_dir = bt_path / "hci0"
        hci_dir.mkdir()
        (hci_dir / "address").write_text("00:11:22:33:44:55")

        other_dir = bt_path / "other"
        other_dir.mkdir()

        with mock.patch("brat.hw.adapters.Path", return_value=bt_path):
            adapters = await _discover_bluez_adapters()

        assert len(adapters) == 1
        assert adapters[0].index == "hci0"

    @pytest.mark.asyncio
    async def test_detects_random_static_address(self, tmp_path: Path) -> None:
        """Detects random static address type from first byte."""
        bt_path = tmp_path / "sys" / "class" / "bluetooth"
        bt_path.mkdir(parents=True)

        hci_dir = bt_path / "hci0"
        hci_dir.mkdir()
        # C0 = 11000000, top two bits = 11 = static random
        (hci_dir / "address").write_text("C0:11:22:33:44:55")

        with mock.patch("brat.hw.adapters.Path", return_value=bt_path):
            adapters = await _discover_bluez_adapters()

        assert len(adapters) == 1
        assert adapters[0].address.type == AddressType.RANDOM_STATIC


class TestDiscoverAdapters:
    """Tests for discover_adapters."""

    @pytest.mark.asyncio
    async def test_no_sys_path(self) -> None:
        """No /sys/class/bluetooth returns empty list."""
        with mock.patch("os.path.exists", return_value=False):
            adapters = await discover_adapters()
            assert adapters == []

    @pytest.mark.asyncio
    async def test_calls_bluez_adapters(self) -> None:
        """Calls _discover_bluez_adapters when path exists."""
        fake_adapter = mock.MagicMock()
        fake_adapter.index = "hci0"

        with (
            mock.patch("os.path.exists", return_value=True),
            mock.patch(
                "brat.hw.adapters._discover_bluez_adapters",
                return_value=[fake_adapter],
            ) as mock_discover,
        ):
            adapters = await discover_adapters()

        mock_discover.assert_called_once()
        assert len(adapters) == 1

    @pytest.mark.asyncio
    async def test_sorts_by_hci_index(self) -> None:
        """Sorts adapters by HCI index."""
        fake_hci1 = mock.MagicMock()
        fake_hci1.index = "hci1"
        fake_hci0 = mock.MagicMock()
        fake_hci0.index = "hci0"
        fake_hci10 = mock.MagicMock()
        fake_hci10.index = "hci10"

        with (
            mock.patch("os.path.exists", return_value=True),
            mock.patch(
                "brat.hw.adapters._discover_bluez_adapters",
                return_value=[fake_hci1, fake_hci10, fake_hci0],
            ),
        ):
            adapters = await discover_adapters()

        assert [a.index for a in adapters] == ["hci0", "hci1", "hci10"]


class TestGetAdapterById:
    """Tests for get_adapter_by_id."""

    @pytest.mark.asyncio
    async def test_finds_by_stable_id(self) -> None:
        """Finds adapter by stable_id."""
        fake_adapter = mock.MagicMock()
        fake_adapter.stable_id = "usb:0bda:8771:BRAT001"
        fake_adapter.index = "hci0"

        with mock.patch(
            "brat.hw.adapters.discover_adapters",
            return_value=[fake_adapter],
        ):
            adapter = await get_adapter_by_id("usb:0bda:8771:BRAT001")

        assert adapter is not None
        assert adapter.stable_id == "usb:0bda:8771:BRAT001"

    @pytest.mark.asyncio
    async def test_finds_by_hci_index(self) -> None:
        """Finds adapter by hci index."""
        fake_adapter = mock.MagicMock()
        fake_adapter.stable_id = "usb:0bda:8771:BRAT001"
        fake_adapter.index = "hci0"

        with mock.patch(
            "brat.hw.adapters.discover_adapters",
            return_value=[fake_adapter],
        ):
            adapter = await get_adapter_by_id("hci0")

        assert adapter is not None
        assert adapter.index == "hci0"

    @pytest.mark.asyncio
    async def test_returns_none_not_found(self) -> None:
        """Returns None when adapter not found."""
        fake_adapter = mock.MagicMock()
        fake_adapter.stable_id = "usb:0bda:8771:BRAT001"
        fake_adapter.index = "hci0"

        with mock.patch(
            "brat.hw.adapters.discover_adapters",
            return_value=[fake_adapter],
        ):
            adapter = await get_adapter_by_id("hci5")

        assert adapter is None


class TestWaitForAdapter:
    """Tests for wait_for_adapter."""

    @pytest.mark.asyncio
    async def test_finds_any_adapter(self) -> None:
        """Finds any adapter when no ID specified."""
        fake_adapter = mock.MagicMock()
        fake_adapter.index = "hci0"

        with mock.patch(
            "brat.hw.adapters.discover_adapters",
            return_value=[fake_adapter],
        ):
            adapter = await wait_for_adapter(timeout=0.1)

        assert adapter is not None
        assert adapter.index == "hci0"

    @pytest.mark.asyncio
    async def test_finds_specific_adapter(self) -> None:
        """Finds specific adapter by ID."""
        fake_adapter = mock.MagicMock()
        fake_adapter.stable_id = "usb:0bda:8771:BRAT001"
        fake_adapter.index = "hci0"

        with mock.patch(
            "brat.hw.adapters.discover_adapters",
            return_value=[fake_adapter],
        ):
            adapter = await wait_for_adapter(adapter_id="hci0", timeout=0.1)

        assert adapter is not None

    @pytest.mark.asyncio
    async def test_timeout_returns_none(self) -> None:
        """Returns None on timeout."""
        with mock.patch(
            "brat.hw.adapters.discover_adapters",
            return_value=[],
        ):
            adapter = await wait_for_adapter(timeout=0.1)

        assert adapter is None
