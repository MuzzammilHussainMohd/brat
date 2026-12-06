"""Tests for simulated BLE devices (BRAT-Beacon, rotating RPA).

SPEC-01 §7.3: Virtual backend simulated devices.
"""

from __future__ import annotations

import json
from pathlib import Path

from brat.backends.simulated_devices import (
    BRATBeaconSim,
    RotatingRPASim,
    create_virtual_scan_fixture,
)


class TestBRATBeaconSim:
    """Tests for BRAT-Beacon simulator."""

    def test_address_property(self) -> None:
        """BRATBeaconSim has correct address."""
        from unittest.mock import MagicMock

        link = MagicMock()
        beacon = BRATBeaconSim(link, address="BE:AC:01:02:03:04")
        assert beacon.address == "BE:AC:01:02:03:04"

    def test_build_mfr_data(self) -> None:
        """_build_mfr_data produces valid manufacturer data."""
        from unittest.mock import MagicMock

        link = MagicMock()
        beacon = BRATBeaconSim(link)

        mfr_data = beacon._build_mfr_data()

        # Company ID (2 bytes) + counter (2 bytes) + random (4 bytes) = 8 bytes
        assert len(mfr_data) == 8
        # Company ID is 0xFFFF (little-endian)
        assert mfr_data[0:2] == b"\xff\xff"


class TestRotatingRPASim:
    """Tests for rotating RPA simulator."""

    def test_generate_rpa_format(self) -> None:
        """_generate_rpa produces valid RPA address."""
        from unittest.mock import MagicMock

        link = MagicMock()
        rpa_sim = RotatingRPASim(link)

        address = rpa_sim._generate_rpa()

        # Should be a valid MAC format
        parts = address.split(":")
        assert len(parts) == 6
        for part in parts:
            assert len(part) == 2
            int(part, 16)  # Should be valid hex

        # First byte should have upper 2 bits = 01 (RPA indicator)
        first_byte = int(parts[0], 16)
        assert (first_byte & 0xC0) == 0x40  # Upper 2 bits are 01

    def test_address_changes_on_generate(self) -> None:
        """Multiple calls to _generate_rpa produce different addresses."""
        from unittest.mock import MagicMock

        link = MagicMock()
        rpa_sim = RotatingRPASim(link)

        addresses = {rpa_sim._generate_rpa() for _ in range(10)}
        # Should have multiple unique addresses (statistically)
        assert len(addresses) > 1


class TestVirtualScanFixture:
    """Tests for the virtual scan fixture generator."""

    def test_creates_scan_start_event(self) -> None:
        """Fixture includes scan_start event."""
        events = create_virtual_scan_fixture()

        scan_start = events[0]
        assert scan_start["event"] == "scan_start"
        assert scan_start["backend"] == "virtual"
        assert scan_start["mode"] == "active"

    def test_creates_three_advertisements(self) -> None:
        """Fixture includes 3 device advertisements."""
        events = create_virtual_scan_fixture()

        adverts = [e for e in events if e["event"] == "advertisement"]
        assert len(adverts) == 3

    def test_includes_glucosense(self) -> None:
        """Fixture includes GlucoSense device."""
        events = create_virtual_scan_fixture()

        adverts = [e for e in events if e["event"] == "advertisement"]
        glucosense = next((a for a in adverts if a["name"] == "GlucoSense"), None)

        assert glucosense is not None
        assert glucosense["connectable"] is True
        assert "00001808-0000-1000-8000-00805f9b34fb" in glucosense["service_uuids"]

    def test_includes_brat_beacon(self) -> None:
        """Fixture includes BRAT-Beacon device."""
        events = create_virtual_scan_fixture()

        adverts = [e for e in events if e["event"] == "advertisement"]
        beacon = next((a for a in adverts if a["name"] == "BRAT-Beacon"), None)

        assert beacon is not None
        assert beacon["connectable"] is False
        assert beacon["address_type"] == "public"
        assert "65535" in beacon["manufacturer_data"]  # Company ID 0xFFFF

    def test_includes_rotating_rpa(self) -> None:
        """Fixture includes rotating RPA device."""
        events = create_virtual_scan_fixture()

        adverts = [e for e in events if e["event"] == "advertisement"]
        rpa_device = next((a for a in adverts if a["name"] == "RPA-Device"), None)

        assert rpa_device is not None
        assert rpa_device["address_type"] == "random_rpa"
        assert rpa_device.get("rotating") is True

    def test_creates_scan_complete_event(self) -> None:
        """Fixture includes scan_complete event."""
        events = create_virtual_scan_fixture()

        scan_complete = events[-1]
        assert scan_complete["event"] == "scan_complete"
        assert scan_complete["stopped_by"] == "duration"
        assert scan_complete["device_count"] == 3

    def test_events_are_ordered(self) -> None:
        """Events are in SPEC-01 §4.6 order."""
        events = create_virtual_scan_fixture()

        # First should be scan_start
        assert events[0]["event"] == "scan_start"

        # Last should be scan_complete
        assert events[-1]["event"] == "scan_complete"

        # Middle should be advertisements
        middle = events[1:-1]
        assert all(e["event"] == "advertisement" for e in middle)


class TestReplayFixture:
    """Tests for the generated replay fixture file."""

    def test_fixture_file_exists(self) -> None:
        """scan_virtual_3dev.jsonl fixture file exists."""
        fixture_path = (
            Path(__file__).parent.parent / "fixtures" / "sessions" / "scan_virtual_3dev.jsonl"
        )
        assert fixture_path.exists(), f"Fixture not found at {fixture_path}"

    def test_fixture_is_valid_jsonl(self) -> None:
        """Fixture file contains valid JSONL."""
        fixture_path = (
            Path(__file__).parent.parent / "fixtures" / "sessions" / "scan_virtual_3dev.jsonl"
        )

        with fixture_path.open() as f:
            lines = [line.strip() for line in f if line.strip()]

        for line in lines:
            parsed = json.loads(line)
            assert "event" in parsed

    def test_fixture_has_expected_events(self) -> None:
        """Fixture contains all expected event types."""
        fixture_path = (
            Path(__file__).parent.parent / "fixtures" / "sessions" / "scan_virtual_3dev.jsonl"
        )

        events = []
        with fixture_path.open() as f:
            for line in f:
                if line.strip():
                    events.append(json.loads(line))

        event_types = [e["event"] for e in events]

        assert event_types[0] == "scan_start"
        assert event_types[-1] == "scan_complete"
        assert event_types.count("advertisement") == 3
