"""Tests for scan/medical.py medical device tagging.

Target: ≥90% coverage on medical module.
"""

from __future__ import annotations

import pytest

from brat.scan.medical import MedicalTagger, tag_medical


class TestMedicalTagger:
    """Tests for MedicalTagger class."""

    def test_empty_tagger_returns_none(self) -> None:
        """No reasons means no tag."""
        tagger = MedicalTagger()
        assert tagger.build() is None

    def test_health_service_uuid_high_confidence(self) -> None:
        """SIG health service UUID gives high confidence."""
        tagger = MedicalTagger()
        tagger.check_service_uuids(["00001808-0000-1000-8000-00805f9b34fb"])  # Glucose

        tag = tagger.build()
        assert tag is not None
        assert tag.confidence == "high"
        assert len(tag.reasons) == 1
        assert tag.reasons[0].kind == "sig_health_service"
        assert "Glucose" in tag.reasons[0].detail

    def test_multiple_health_services(self) -> None:
        """Multiple health services add multiple reasons."""
        tagger = MedicalTagger()
        tagger.check_service_uuids(
            [
                "00001808-0000-1000-8000-00805f9b34fb",  # Glucose
                "0000180d-0000-1000-8000-00805f9b34fb",  # Heart Rate
            ]
        )

        tag = tagger.build()
        assert tag is not None
        assert len(tag.reasons) == 2

    def test_non_health_service_no_tag(self) -> None:
        """Non-health service UUID doesn't add reason."""
        tagger = MedicalTagger()
        tagger.check_service_uuids(["00001800-0000-1000-8000-00805f9b34fb"])  # Generic Access

        assert tagger.build() is None

    def test_service_data_health_uuid(self) -> None:
        """Health service in service_data adds reason."""
        tagger = MedicalTagger()
        tagger.check_service_data({"00001808-0000-1000-8000-00805f9b34fb": "0102"})

        tag = tagger.build()
        assert tag is not None
        assert tag.confidence == "high"
        assert any("service data" in r.detail for r in tag.reasons)

    def test_name_hint_low_confidence(self) -> None:
        """Name hint alone gives low confidence."""
        tagger = MedicalTagger()
        tagger.check_name("GlucoMeter-123")

        tag = tagger.build()
        assert tag is not None
        assert tag.confidence == "low"
        assert len(tag.reasons) == 1
        assert tag.reasons[0].kind == "name_hint"
        assert "gluco" in tag.reasons[0].detail.lower()

    def test_name_hint_case_insensitive(self) -> None:
        """Name hint matching is case-insensitive."""
        tagger = MedicalTagger()
        tagger.check_name("INSULIN PUMP")

        tag = tagger.build()
        assert tag is not None
        assert tag.reasons[0].kind == "name_hint"

    def test_no_name_hint_match(self) -> None:
        """Non-medical name doesn't add reason."""
        tagger = MedicalTagger()
        tagger.check_name("My Speaker")

        assert tagger.build() is None

    def test_null_name_no_crash(self) -> None:
        """Null name doesn't crash."""
        tagger = MedicalTagger()
        tagger.check_name(None)
        assert tagger.build() is None

    def test_profile_medical_high_confidence(self) -> None:
        """Profile with medical: true gives high confidence."""
        tagger = MedicalTagger()
        tagger.add_profile_medical("glucosense")

        tag = tagger.build()
        assert tag is not None
        assert tag.confidence == "high"
        assert tag.reasons[0].kind == "profile_medical"
        assert "glucosense" in tag.reasons[0].detail

    def test_vendor_uuid_high_confidence(self) -> None:
        """Vendor UUID from medical profile gives high confidence."""
        tagger = MedicalTagger()
        tagger.add_vendor_uuid("glucosense", "12345678-1234-1234-1234-123456789abc")

        tag = tagger.build()
        assert tag is not None
        assert tag.confidence == "high"
        assert tag.reasons[0].kind == "vendor_uuid"

    def test_mixed_confidence_prefers_high(self) -> None:
        """High confidence reason overrides low confidence."""
        tagger = MedicalTagger()
        tagger.check_name("glucose meter")  # Low confidence
        tagger.check_service_uuids(["00001808-0000-1000-8000-00805f9b34fb"])  # High

        tag = tagger.build()
        assert tag is not None
        assert tag.confidence == "high"
        assert len(tag.reasons) == 2

    def test_clear_resets_tagger(self) -> None:
        """Clear removes all accumulated reasons."""
        tagger = MedicalTagger()
        tagger.check_service_uuids(["00001808-0000-1000-8000-00805f9b34fb"])
        assert tagger.build() is not None

        tagger.clear()
        assert tagger.build() is None


class TestTagMedical:
    """Tests for tag_medical convenience function."""

    def test_basic_service_uuid(self) -> None:
        """tag_medical works with service UUIDs."""
        tag = tag_medical(
            service_uuids=["00001808-0000-1000-8000-00805f9b34fb"],
        )
        assert tag is not None
        assert tag.confidence == "high"

    def test_with_service_data(self) -> None:
        """tag_medical checks service_data."""
        tag = tag_medical(
            service_uuids=[],
            service_data={"00001808-0000-1000-8000-00805f9b34fb": "0102"},
        )
        assert tag is not None

    def test_with_name(self) -> None:
        """tag_medical checks name hints."""
        tag = tag_medical(
            service_uuids=[],
            name="CGM Device",
        )
        assert tag is not None
        assert tag.confidence == "low"

    def test_with_profile_medical(self) -> None:
        """tag_medical adds profile_medical reason."""
        tag = tag_medical(
            service_uuids=[],
            matched_profile="glucosense",
            profile_is_medical=True,
        )
        assert tag is not None
        assert tag.confidence == "high"
        assert any(r.kind == "profile_medical" for r in tag.reasons)

    def test_with_vendor_uuid(self) -> None:
        """tag_medical adds vendor_uuid reason."""
        tag = tag_medical(
            service_uuids=[],
            matched_profile="glucosense",
            vendor_uuid_from_profile="12345678-1234-1234-1234-123456789abc",
        )
        assert tag is not None
        assert any(r.kind == "vendor_uuid" for r in tag.reasons)

    def test_no_medical_signals(self) -> None:
        """tag_medical returns None when no signals."""
        tag = tag_medical(
            service_uuids=["00001800-0000-1000-8000-00805f9b34fb"],  # Generic Access
            name="My Speaker",
        )
        assert tag is None


class TestHealthServiceCoverage:
    """Tests that health services are properly recognized."""

    @pytest.mark.parametrize(
        "uuid,expected_name",
        [
            ("0x1808", "Glucose"),
            ("0x1809", "Health Thermometer"),
            ("0x180D", "Heart Rate"),
            ("0x1810", "Blood Pressure"),
            ("0x181B", "Body Composition"),
            ("0x181D", "Weight Scale"),
            ("0x181F", "Continuous Glucose Monitoring"),
            ("0x1822", "Pulse Oximeter"),
            ("0x183A", "Insulin Delivery"),
        ],
    )
    def test_health_service_recognition(self, uuid: str, expected_name: str) -> None:
        """Each health service UUID is recognized."""
        from brat.data import is_health_service, normalize_uuid

        normalized = normalize_uuid(uuid)
        result = is_health_service(normalized)
        assert result is not None, f"{uuid} should be recognized as health service"
        assert expected_name in result["name"]


class TestNameHintCoverage:
    """Tests that medical name hints are properly matched."""

    @pytest.mark.parametrize(
        "name",
        [
            "GlucoMeter Pro",
            "My CGM Device",
            "InsulinPump-001",
            "PulseOximeter",
            "SPO2 Monitor",
            "Blood Pressure Cuff",
            "Digital Thermometer",
            "ECG Recorder",
            "Nebulizer Control",
            "HearingAid",
        ],
    )
    def test_medical_name_matched(self, name: str) -> None:
        """Medical names are matched."""
        tagger = MedicalTagger()
        tagger.check_name(name)
        tag = tagger.build()
        assert tag is not None, f"'{name}' should match a medical hint"
        assert tag.confidence == "low"

    @pytest.mark.parametrize(
        "name",
        [
            "Bluetooth Speaker",
            "Wireless Keyboard",
            "Smart Watch",
            "Fitness Band",
            "Headphones",
        ],
    )
    def test_non_medical_name_not_matched(self, name: str) -> None:
        """Non-medical names are not matched."""
        tagger = MedicalTagger()
        tagger.check_name(name)
        assert tagger.build() is None, f"'{name}' should not match a medical hint"
