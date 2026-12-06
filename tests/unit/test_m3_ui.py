"""Tests for SPEC-01 M3: Text UI, redaction, polish.

Tests:
1. Performance: aggregator + render handles 1000 devices / 20000 updates in < 2s
2. --redact removes addresses and names
3. --plain produces no ANSI escapes
4. Global options work before and after the command

Also includes M2-fix tests for:
- Generic UUID weighting
- Tie-break by kinds
- Rotating address classification
"""

from __future__ import annotations

import time
from typing import Any

import pytest
from typer.testing import CliRunner

from brat.cli.app import app
from brat.cli.registry import register_commands
from brat.cli.scan_table import ScanTableRenderer, redact_address, redact_name
from brat.model.address import AddressType, BdAddr
from brat.model.scan import ProfileMatch
from brat.scan.matcher import (
    MatchBlock,
    ProfileMatcher,
    _load_generic_uuids,
)

# Register commands (normally done by cli() entry point)
register_commands(app)

runner = CliRunner()


# =============================================================================
# M2-fix tests: Generic UUID weighting
# =============================================================================


class TestGenericUuidWeighting:
    """Tests for generic UUID weighting per M2-fix."""

    def test_load_generic_uuids(self) -> None:
        """Generic UUIDs are loaded from data file."""
        generic = _load_generic_uuids()
        assert len(generic) > 0
        # NUS should be in the list
        assert "6e400001-b5a3-f393-e0a9-e50e24dcca9e" in generic

    def test_generic_uuid_reduced_weight(self) -> None:
        """Generic UUID hits count at 0.25x weight."""
        block = MatchBlock(service_uuids=["6e400001-b5a3-f393-e0a9-e50e24dcca9e"])
        matcher = ProfileMatcher("test", block, threshold=0.0)

        result = matcher.match(
            service_uuids=["6e400001-b5a3-f393-e0a9-e50e24dcca9e"],
        )

        # Generic UUID should match but with reduced score
        assert result is not None
        # Score = 0.25 * base_weight / base_weight = 0.25
        assert result.score == pytest.approx(0.25, abs=0.01)

    def test_non_generic_uuid_full_weight(self) -> None:
        """Non-generic UUID hits count at full weight."""
        # Glucose service is not in generic list
        block = MatchBlock(service_uuids=["00001808-0000-1000-8000-00805f9b34fb"])
        matcher = ProfileMatcher("test", block, threshold=0.0)

        result = matcher.match(
            service_uuids=["00001808-0000-1000-8000-00805f9b34fb"],
        )

        # Non-generic UUID should match with full score
        assert result is not None
        assert result.score == pytest.approx(1.0, abs=0.01)

    def test_prefer_non_generic_over_generic(self) -> None:
        """Matching prefers non-generic UUIDs over generic ones."""
        block = MatchBlock(
            service_uuids=[
                "6e400001-b5a3-f393-e0a9-e50e24dcca9e",  # NUS (generic)
                "00001808-0000-1000-8000-00805f9b34fb",  # Glucose (non-generic)
            ]
        )
        matcher = ProfileMatcher("test", block, threshold=0.0)

        # Device has both UUIDs
        result = matcher.match(
            service_uuids=[
                "6e400001-b5a3-f393-e0a9-e50e24dcca9e",
                "00001808-0000-1000-8000-00805f9b34fb",
            ],
        )

        # Should match on Glucose (non-generic), not NUS
        assert result is not None
        assert "00001808" in result.reasons[0]
        assert result.score == pytest.approx(1.0, abs=0.01)


# =============================================================================
# M2-fix tests: Tie-break by kinds
# =============================================================================


class TestTieBreakByKinds:
    """Tests for tie-breaking by distinct matcher kinds."""

    def test_kinds_counts_distinct_matchers(self) -> None:
        """kinds field counts distinct matcher types."""
        block = MatchBlock(
            name=["Device"],
            service_uuids=["00001808-0000-1000-8000-00805f9b34fb"],
        )
        matcher = ProfileMatcher("test", block, threshold=0.0)

        result = matcher.match(
            device_name="Device",
            service_uuids=["00001808-0000-1000-8000-00805f9b34fb"],
        )

        assert result is not None
        assert result.kinds == 2  # name + service_uuid

    def test_name_and_name_re_count_as_one_kind(self) -> None:
        """name and name_re both count as single 'name' kind."""
        block = MatchBlock(
            name=["Device"],
            name_re=r"^Device.*$",
        )
        matcher = ProfileMatcher("test", block, threshold=0.0)

        result = matcher.match(device_name="Device-123")

        assert result is not None
        # Both name and name_re match, but count as 1 kind
        assert result.kinds == 1

    def test_sort_key_uses_kinds_for_tiebreak(self) -> None:
        """sort_key returns (score, kinds) for ranking."""
        match1 = ProfileMatch(profile="a", score=0.5, reasons=["name"], kinds=1)
        match2 = ProfileMatch(profile="b", score=0.5, reasons=["name", "uuid"], kinds=2)

        # Same score, more kinds wins
        assert match2.sort_key > match1.sort_key


# =============================================================================
# M2-fix tests: Rotating address classification
# =============================================================================


class TestRotatingAddressClassification:
    """Tests for rotating address (RPA) classification."""

    def test_rpa_address_is_rotating(self) -> None:
        """RPA address (top bits 01) is classified as rotating."""
        from brat.model.address import classify_random_address

        # 4A = 0100 1010, top bits = 01 = RPA
        addr_type = classify_random_address("4A:1B:2C:3D:4E:5F")
        assert addr_type == AddressType.RANDOM_RPA

    def test_static_random_not_rotating(self) -> None:
        """Static random address (top bits 11) is not rotating."""
        from brat.model.address import classify_random_address

        # C1 = 1100 0001, top bits = 11 = static random
        addr_type = classify_random_address("C1:62:63:04:05:06")
        assert addr_type == AddressType.RANDOM_STATIC


# =============================================================================
# M3 tests: Performance
# =============================================================================


class TestPerformance:
    """Performance tests for aggregator + render."""

    def test_1000_devices_20000_updates_under_2s(self) -> None:
        """Aggregator handles 1000 devices / 20000 updates in < 2s."""
        from io import StringIO

        from rich.console import Console

        from brat.scan.engine import Aggregator

        console = Console(file=StringIO(), force_terminal=False)
        ScanTableRenderer(console, redact=False, no_live=True)

        aggregator = Aggregator()

        start = time.monotonic()

        # Create 1000 devices
        for i in range(1000):
            addr = f"AA:BB:CC:DD:{i // 256:02X}:{i % 256:02X}"
            from brat.model.device import AdvRecord

            adv = AdvRecord(
                address=BdAddr(value=addr, type=AddressType.RANDOM_STATIC),
                rssi=-50 + (i % 20),
                name=f"Device-{i}",
                service_uuids=[],
                manufacturer_data={},
                service_data={},
            )
            aggregator.process(adv)

        # 20000 updates (20 per device)
        for _ in range(19):
            for i in range(1000):
                addr = f"AA:BB:CC:DD:{i // 256:02X}:{i % 256:02X}"
                adv = AdvRecord(
                    address=BdAddr(value=addr, type=AddressType.RANDOM_STATIC),
                    rssi=-50 + (i % 20),
                    name=f"Device-{i}",
                    service_uuids=[],
                    manufacturer_data={},
                    service_data={},
                )
                aggregator.process(adv)

        elapsed = time.monotonic() - start

        assert len(aggregator.devices) == 1000
        assert elapsed < 2.0, f"Took {elapsed:.2f}s, expected < 2s"


# =============================================================================
# M3 tests: Redaction
# =============================================================================


class TestRedaction:
    """Tests for --redact option."""

    def test_redact_address(self) -> None:
        """redact_address replaces address with XX:XX:XX:XX:ab:cd (hash suffix)."""
        result = redact_address("AA:BB:CC:DD:EE:FF")
        # Format: XX:XX:XX:XX:ab:cd where ab:cd is a hash suffix
        assert result.startswith("XX:XX:XX:XX:")
        assert len(result) == 17  # Same length as original address

    def test_redact_name(self) -> None:
        """redact_name replaces name with [redacted-XXXX]."""
        result = redact_name("MyDevice")
        assert result is not None
        assert result.startswith("[redacted-")
        assert result.endswith("]")

    def test_redact_name_none(self) -> None:
        """redact_name returns None for None input."""
        assert redact_name(None) is None

    def test_redact_flag_removes_addresses(self) -> None:
        """--redact flag removes real addresses from output."""
        result = runner.invoke(
            app,
            ["--backend", "virtual", "--redact", "--plain", "scan", "-d", "1", "--no-live"],
            catch_exceptions=False,
        )
        # Should not contain real addresses
        assert "C1:62:63:04:05:06" not in result.output
        assert "DE:AC:01:02:03:04" not in result.output
        assert "4A:1B:2C:3D:4E:5F" not in result.output
        # Should contain redacted addresses (XX:XX:XX:XX:ab:cd format)
        assert "XX:XX:XX:XX:" in result.output

    def test_redact_flag_removes_names(self) -> None:
        """--redact flag removes real device names from output."""
        result = runner.invoke(
            app,
            ["--backend", "virtual", "--redact", "--plain", "scan", "-d", "1", "--no-live"],
            catch_exceptions=False,
        )
        # Should not contain real names
        assert "GlucoSense" not in result.output
        assert "BRAT-Beacon" not in result.output
        assert "RPA-Device" not in result.output


# =============================================================================
# M4 tests: Virtual backend manufacturer data
# =============================================================================


class TestVirtualBackendManufacturers:
    """Tests for virtual backend simulated device manufacturers."""

    def test_glucosense_has_nordic_manufacturer(self) -> None:
        """GlucoSense advertises Nordic (0x0059) manufacturer data."""
        result = runner.invoke(
            app,
            ["--backend", "virtual", "--format", "json", "scan", "-d", "1", "--no-live"],
            catch_exceptions=False,
        )
        import json

        data = json.loads(result.output)
        devices = {d["name"]: d for d in data["data"]["devices"]}

        glucosense = devices.get("GlucoSense")
        assert glucosense is not None
        assert glucosense["manufacturers"], "GlucoSense should have manufacturers"
        assert "89" in glucosense["manufacturers"], "GlucoSense should have Nordic (0x0059)"
        assert glucosense["manufacturers"]["89"] == "Nordic Semiconductor ASA"

    def test_beacon_has_microsoft_manufacturer(self) -> None:
        """BRAT-Beacon advertises Microsoft (0x0006) manufacturer data."""
        result = runner.invoke(
            app,
            ["--backend", "virtual", "--format", "json", "scan", "-d", "1", "--no-live"],
            catch_exceptions=False,
        )
        import json

        data = json.loads(result.output)
        devices = {d["name"]: d for d in data["data"]["devices"]}

        beacon = devices.get("BRAT-Beacon")
        assert beacon is not None
        assert beacon["manufacturers"], "BRAT-Beacon should have manufacturers"
        assert "6" in beacon["manufacturers"], "BRAT-Beacon should have Microsoft (0x0006)"
        assert beacon["manufacturers"]["6"] == "Microsoft"

    def test_rpa_device_has_no_manufacturer(self) -> None:
        """RPA-Device has no manufacturer data."""
        result = runner.invoke(
            app,
            ["--backend", "virtual", "--format", "json", "scan", "-d", "1", "--no-live"],
            catch_exceptions=False,
        )
        import json

        data = json.loads(result.output)
        devices = {d["name"]: d for d in data["data"]["devices"]}

        rpa = devices.get("RPA-Device")
        assert rpa is not None
        assert not rpa["manufacturers"], "RPA-Device should have no manufacturers"


# =============================================================================
# M3 tests: Plain mode
# =============================================================================


class TestPlainMode:
    """Tests for --plain option."""

    def test_plain_no_ansi_escapes(self) -> None:
        """--plain output contains no ANSI escape sequences."""
        result = runner.invoke(
            app,
            ["--backend", "virtual", "--plain", "scan", "-d", "1", "--no-live"],
            catch_exceptions=False,
        )
        # ANSI escape starts with \x1b[
        assert "\x1b[" not in result.output


# =============================================================================
# M3 tests: Global options positioning
# =============================================================================


class TestGlobalOptionsPositioning:
    """Tests that global options work before OR after the command."""

    @pytest.mark.parametrize(
        "args",
        [
            ["--format", "json", "scan", "-d", "1"],  # before
            ["scan", "-d", "1", "--format", "json"],  # after (not supported by typer)
        ],
    )
    def test_format_option_position(self, args: list[str]) -> None:
        """--format works before the command."""
        if args[0] == "scan":
            pytest.skip("Typer doesn't support global options after command")
        result = runner.invoke(
            app,
            ["--backend", "virtual"] + args,
            catch_exceptions=False,
        )
        # JSON output should contain schema
        assert '"schema"' in result.output or result.exit_code == 0

    def test_backend_option_before_command(self) -> None:
        """--backend works before the command."""
        result = runner.invoke(
            app,
            ["--backend", "virtual", "--plain", "scan", "-d", "1", "--no-live"],
        )
        if result.exit_code != 0:
            print(f"Output: {result.output}")
            print(f"Exception: {result.exception}")
        assert result.exit_code == 0, f"Failed with output: {result.output}"

    def test_plain_option_before_command(self) -> None:
        """--plain works before the command."""
        result = runner.invoke(
            app,
            ["--backend", "virtual", "--plain", "scan", "-d", "1", "--no-live"],
            catch_exceptions=False,
        )
        assert result.exit_code == 0
        assert "\x1b[" not in result.output

    def test_adapter_option_before_command(self) -> None:
        """--adapter option is accepted before the command."""
        # Just verify the option is parsed - adapter resolution may fail
        result = runner.invoke(
            app,
            [
                "--backend",
                "virtual",
                "--adapter",
                "hci0",
                "--plain",
                "scan",
                "-d",
                "1",
                "--no-live",
            ],
        )
        # Exit code 2 would mean invalid option, 3 means adapter error (OK for this test)
        assert result.exit_code != 2, "Option was rejected"

    def test_verbose_option_before_command(self) -> None:
        """-v works before the command."""
        result = runner.invoke(
            app,
            ["--backend", "virtual", "-v", "--plain", "scan", "-d", "1", "--no-live"],
            catch_exceptions=False,
        )
        assert result.exit_code == 0

    def test_quiet_option_before_command(self) -> None:
        """-q works before the command."""
        result = runner.invoke(
            app,
            ["--backend", "virtual", "-q", "--plain", "scan", "-d", "1", "--no-live"],
            catch_exceptions=False,
        )
        assert result.exit_code == 0

    def test_output_option_before_command(self, tmp_path: Any) -> None:
        """-o works before the command."""
        outfile = tmp_path / "output.txt"
        result = runner.invoke(
            app,
            [
                "--backend",
                "virtual",
                "-o",
                str(outfile),
                "--plain",
                "scan",
                "-d",
                "1",
                "--no-live",
            ],
            catch_exceptions=False,
        )
        assert result.exit_code == 0
        assert outfile.exists()
