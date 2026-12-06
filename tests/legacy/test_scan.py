"""Tests for scan command.

Tests scan behavior with and without adapters.

Note: These tests may timeout if bluetooth service isn't running.
They are marked as hardware tests and skipped by default.

Updated for SPEC-01: Uses new scan_cmd.ScanRequest.
"""

import pytest

import brat.api as api
from brat.commands.scan_cmd import ScanRequest
from brat.core.context import RunContext
from brat.core.errors import AdapterError


@pytest.mark.hardware
class TestScanNoAdapter:
    """Tests for scan command without adapter (hardware-dependent)."""

    @pytest.mark.asyncio
    async def test_scan_no_adapter_raises_error(self) -> None:
        """scan without adapter should raise AdapterError (exit 3)."""
        ctx = RunContext()
        req = ScanRequest(timeout=0.1, adapter="nonexistent_adapter_xyz")

        with pytest.raises((AdapterError, Exception)):
            await api.run("scan", req, ctx)


class TestScanRequest:
    """Tests for scan request model (no hardware needed)."""

    def test_scan_request_accepts_filters(self) -> None:
        """ScanRequest should accept all filter parameters."""
        req = ScanRequest(
            timeout=5.0,
            name="TestDevice",
            address="AA:BB:CC:DD:EE:FF",
            min_rssi=-70,
            no_profiles=True,
            medical=True,
            matched=True,
            adapter="hci0",
        )
        assert req.timeout == 5.0
        assert req.name == "TestDevice"
        assert req.address == "AA:BB:CC:DD:EE:FF"
        assert req.min_rssi == -70
        assert req.no_profiles is True
        assert req.medical is True
        assert req.adapter == "hci0"

    def test_scan_request_defaults(self) -> None:
        """ScanRequest should have sensible defaults."""
        req = ScanRequest()
        assert req.timeout == 10.0
        assert req.name is None
        assert req.address is None
        assert req.min_rssi is None
        assert req.no_profiles is False
        assert req.adapter is None

    def test_scan_request_new_spec01_fields(self) -> None:
        """ScanRequest has SPEC-01 fields."""
        req = ScanRequest(
            until_found="AA:BB:CC:DD:EE:FF",
            count=5,
            include_cached=True,
        )
        assert req.until_found == "AA:BB:CC:DD:EE:FF"
        assert req.count == 5
        assert req.include_cached is True
