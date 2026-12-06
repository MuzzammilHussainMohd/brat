"""Tests for model/scan.py scan result models.

Target: ≥90% coverage on scan models.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from brat.model.address import AddressType, BdAddr
from brat.model.device import AdvRecord
from brat.model.scan import (
    MedicalReason,
    MedicalTag,
    ProfileMatch,
    RssiStats,
    ScanDevice,
    ScanFilters,
    ScanResult,
    ScanTotals,
)


class TestRssiStats:
    """Tests for RssiStats model."""

    def test_basic_creation(self) -> None:
        """Create RssiStats with all fields."""
        stats = RssiStats(
            last=-50,
            min=-70,
            max=-40,
            avg=-55.5,
            samples=10,
        )
        assert stats.last == -50
        assert stats.min == -70
        assert stats.max == -40
        assert stats.avg == -55.5
        assert stats.samples == 10

    def test_frozen(self) -> None:
        """RssiStats is frozen."""
        stats = RssiStats(last=-50, min=-70, max=-40, avg=-55.5, samples=10)
        with pytest.raises(ValidationError):
            stats.last = -60  # type: ignore[misc]


class TestMedicalReason:
    """Tests for MedicalReason model."""

    def test_sig_health_service(self) -> None:
        """Create sig_health_service reason."""
        reason = MedicalReason(
            kind="sig_health_service",
            detail="advertises Glucose (00001808...)",
        )
        assert reason.kind == "sig_health_service"

    def test_profile_medical(self) -> None:
        """Create profile_medical reason."""
        reason = MedicalReason(
            kind="profile_medical",
            detail="matches profile 'glucosense' (medical: true)",
        )
        assert reason.kind == "profile_medical"

    def test_name_hint(self) -> None:
        """Create name_hint reason."""
        reason = MedicalReason(
            kind="name_hint",
            detail="name contains 'glucose'",
        )
        assert reason.kind == "name_hint"

    def test_vendor_uuid(self) -> None:
        """Create vendor_uuid reason."""
        reason = MedicalReason(
            kind="vendor_uuid",
            detail="vendor UUID 12345678... from medical profile",
        )
        assert reason.kind == "vendor_uuid"

    def test_invalid_kind(self) -> None:
        """Invalid kind raises ValidationError."""
        with pytest.raises(ValidationError):
            MedicalReason(kind="invalid", detail="test")  # type: ignore[arg-type]


class TestMedicalTag:
    """Tests for MedicalTag model."""

    def test_high_confidence(self) -> None:
        """Create high confidence tag."""
        tag = MedicalTag(
            confidence="high",
            reasons=[MedicalReason(kind="sig_health_service", detail="test")],
        )
        assert tag.confidence == "high"

    def test_low_confidence(self) -> None:
        """Create low confidence tag."""
        tag = MedicalTag(
            confidence="low",
            reasons=[MedicalReason(kind="name_hint", detail="test")],
        )
        assert tag.confidence == "low"

    def test_multiple_reasons(self) -> None:
        """Tag can have multiple reasons."""
        tag = MedicalTag(
            confidence="high",
            reasons=[
                MedicalReason(kind="sig_health_service", detail="test1"),
                MedicalReason(kind="name_hint", detail="test2"),
            ],
        )
        assert len(tag.reasons) == 2

    def test_invalid_confidence(self) -> None:
        """Invalid confidence raises ValidationError."""
        with pytest.raises(ValidationError):
            MedicalTag(
                confidence="invalid",  # type: ignore[arg-type]
                reasons=[],
            )


class TestProfileMatch:
    """Tests for ProfileMatch model."""

    def test_basic_match(self) -> None:
        """Create basic profile match."""
        match = ProfileMatch(
            profile="glucosense",
            score=0.75,
            reasons=["name", "service_uuid:00001808"],
        )
        assert match.profile == "glucosense"
        assert match.score == 0.75
        assert len(match.reasons) == 2

    def test_score_range(self) -> None:
        """Score must be 0-1."""
        # Valid scores
        ProfileMatch(profile="test", score=0.0, reasons=[])
        ProfileMatch(profile="test", score=1.0, reasons=[])
        ProfileMatch(profile="test", score=0.5, reasons=[])

        # Invalid scores
        with pytest.raises(ValidationError):
            ProfileMatch(profile="test", score=-0.1, reasons=[])
        with pytest.raises(ValidationError):
            ProfileMatch(profile="test", score=1.1, reasons=[])


class TestScanFilters:
    """Tests for ScanFilters model."""

    def test_empty_filters(self) -> None:
        """Empty filters are valid."""
        filters = ScanFilters()
        assert filters.name is None
        assert filters.addresses == []
        assert filters.medical is False

    def test_all_filters(self) -> None:
        """All filter fields can be set."""
        filters = ScanFilters(
            name="Device",
            name_re="^Dev.*",
            addresses=["AA:BB:CC:DD:EE:FF"],
            service_uuids=["0x1808"],
            manufacturers=[0x004C, "Apple"],
            min_rssi=-70,
            connectable=True,
            medical=True,
            matched=True,
            profile="glucosense",
            include_cached=True,
        )
        assert filters.name == "Device"
        assert filters.min_rssi == -70
        assert filters.medical is True


class TestScanTotals:
    """Tests for ScanTotals model."""

    def test_creation(self) -> None:
        """Create scan totals."""
        totals = ScanTotals(
            devices=10,
            live=8,
            cached_only=2,
            medical=3,
            matched=1,
        )
        assert totals.devices == 10
        assert totals.live == 8
        assert totals.medical == 3


class TestScanDevice:
    """Tests for ScanDevice model."""

    def test_minimal_device(self) -> None:
        """Create minimal scan device."""
        now = datetime.now(UTC)
        device = ScanDevice(
            address=BdAddr(value="AA:BB:CC:DD:EE:FF", type=AddressType.PUBLIC),
            rotating=False,
            names=[],
            name=None,
            first_seen=now,
            last_seen=now,
            updates=1,
            interval_ms_est=None,
            interval_approx=False,
            rssi=RssiStats(last=-50, min=-50, max=-50, avg=-50.0, samples=1),
            tx_power=None,
            connectable=True,
            service_uuids=[],
            service_names={},
            service_data={},
            manufacturer_data={},
            manufacturers={},
            medical=None,
            matches=[],
            seen_live=True,
            source="live",
            recent=[],
        )
        assert device.address.value == "AA:BB:CC:DD:EE:FF"
        assert device.rotating is False

    def test_full_device(self) -> None:
        """Create fully populated scan device."""
        now = datetime.now(UTC)
        device = ScanDevice(
            address=BdAddr(value="AA:BB:CC:DD:EE:FF", type=AddressType.RANDOM_RPA),
            rotating=True,
            names=["Device-1234", "Device"],
            name="Device-1234",
            first_seen=now,
            last_seen=now,
            updates=50,
            interval_ms_est=100.5,
            interval_approx=True,
            rssi=RssiStats(last=-50, min=-70, max=-40, avg=-55.0, samples=50),
            tx_power=-10,
            connectable=True,
            service_uuids=["00001808-0000-1000-8000-00805f9b34fb"],
            service_names={"00001808-0000-1000-8000-00805f9b34fb": "Glucose"},
            service_data={"00001808-0000-1000-8000-00805f9b34fb": "0102"},
            manufacturer_data={0x0059: "0102abcd"},
            manufacturers={0x0059: "Nordic Semiconductor ASA"},
            medical=MedicalTag(
                confidence="high",
                reasons=[MedicalReason(kind="sig_health_service", detail="Glucose")],
            ),
            matches=[ProfileMatch(profile="glucosense", score=0.8, reasons=["name"])],
            seen_live=True,
            source="live",
            recent=[
                AdvRecord(
                    address=BdAddr(value="AA:BB:CC:DD:EE:FF", type=AddressType.RANDOM_RPA),
                    rssi=-50,
                )
            ],
        )
        assert device.rotating is True
        assert device.medical is not None
        assert len(device.matches) == 1


class TestScanResult:
    """Tests for ScanResult model."""

    def test_minimal_result(self) -> None:
        """Create minimal scan result."""
        result = ScanResult(
            mode="active",
            duration_s=10.0,
            stopped_by="duration",
            filters=ScanFilters(),
            devices=[],
            totals=ScanTotals(devices=0, live=0, cached_only=0, medical=0, matched=0),
            backend_limits=[],
        )
        assert result.mode == "active"
        assert result.duration_s == 10.0

    def test_with_devices(self) -> None:
        """Create result with devices."""
        now = datetime.now(UTC)
        device = ScanDevice(
            address=BdAddr(value="AA:BB:CC:DD:EE:FF", type=AddressType.PUBLIC),
            rotating=False,
            names=[],
            name=None,
            first_seen=now,
            last_seen=now,
            updates=1,
            interval_ms_est=None,
            interval_approx=False,
            rssi=RssiStats(last=-50, min=-50, max=-50, avg=-50.0, samples=1),
            tx_power=None,
            connectable=True,
            service_uuids=[],
            service_names={},
            service_data={},
            manufacturer_data={},
            manufacturers={},
            medical=None,
            matches=[],
            seen_live=True,
            source="live",
            recent=[],
        )
        result = ScanResult(
            mode="active",
            duration_s=10.0,
            stopped_by="duration",
            filters=ScanFilters(),
            devices=[device],
            totals=ScanTotals(devices=1, live=1, cached_only=0, medical=0, matched=0),
            backend_limits=["raw advertising bytes unavailable on bluez"],
        )
        assert len(result.devices) == 1
        assert len(result.backend_limits) == 1

    def test_all_stop_reasons(self) -> None:
        """All stop reasons are valid."""
        for reason in ["duration", "until_found", "count", "interrupt", "error"]:
            result = ScanResult(
                mode="active",
                duration_s=1.0,
                stopped_by=reason,  # type: ignore[arg-type]
                filters=ScanFilters(),
                devices=[],
                totals=ScanTotals(devices=0, live=0, cached_only=0, medical=0, matched=0),
                backend_limits=[],
            )
            assert result.stopped_by == reason

    def test_passive_mode(self) -> None:
        """Passive mode is valid."""
        result = ScanResult(
            mode="passive",
            duration_s=5.0,
            stopped_by="duration",
            filters=ScanFilters(),
            devices=[],
            totals=ScanTotals(devices=0, live=0, cached_only=0, medical=0, matched=0),
            backend_limits=[],
        )
        assert result.mode == "passive"
