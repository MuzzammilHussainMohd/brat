"""Tests for scan/matcher.py profile matching.

Target: ≥90% coverage on matcher module.
"""

from __future__ import annotations

from brat.scan.matcher import (
    DEFAULT_WEIGHTS,
    MatchBlock,
    ProfileMatcher,
    match_profile,
    validate_match_block,
)


class TestMatchBlock:
    """Tests for MatchBlock parsing."""

    def test_empty_dict(self) -> None:
        """Empty dict creates empty block."""
        block = MatchBlock.from_dict({})
        assert block.name == []
        assert block.name_re is None
        assert block.service_uuids == []
        assert block.manufacturer == []
        assert block.medical is False

    def test_none_input(self) -> None:
        """None input creates empty block."""
        block = MatchBlock.from_dict(None)
        assert block.name == []

    def test_name_as_string(self) -> None:
        """Single name string is wrapped in list."""
        block = MatchBlock.from_dict({"name": "Device"})
        assert block.name == ["Device"]

    def test_name_as_list(self) -> None:
        """Name list is preserved."""
        block = MatchBlock.from_dict({"name": ["A", "B"]})
        assert block.name == ["A", "B"]

    def test_service_uuids_as_string(self) -> None:
        """Single UUID string is wrapped in list."""
        block = MatchBlock.from_dict({"service_uuids": "0x1808"})
        assert block.service_uuids == ["0x1808"]

    def test_manufacturer_as_int(self) -> None:
        """Single manufacturer ID is wrapped in list of dicts."""
        block = MatchBlock.from_dict({"manufacturer": 0x0059})
        assert block.manufacturer == [{"id": 0x0059}]

    def test_manufacturer_as_dict(self) -> None:
        """Single manufacturer dict is wrapped in list."""
        block = MatchBlock.from_dict({"manufacturer": {"id": 0x0059, "prefix": "01"}})
        assert block.manufacturer == [{"id": 0x0059, "prefix": "01"}]

    def test_full_block(self) -> None:
        """Full block parses correctly."""
        block = MatchBlock.from_dict(
            {
                "medical": True,
                "name": ["GlucoSense"],
                "name_re": "^GS-[0-9]+$",
                "service_uuids": ["0x1808", "6e400001-b5a3-f393-e0a9-e50e24dcca9e"],
                "manufacturer": [{"id": 0x0059, "prefix": "0102"}],
                "weights": {"name": 0.4, "service_uuids": 0.6},
            }
        )
        assert block.medical is True
        assert block.name == ["GlucoSense"]
        assert block.name_re == "^GS-[0-9]+$"
        assert len(block.service_uuids) == 2
        assert len(block.manufacturer) == 1
        assert block.weights == {"name": 0.4, "service_uuids": 0.6}


class TestProfileMatcher:
    """Tests for ProfileMatcher."""

    def test_no_matchers_returns_none(self) -> None:
        """Empty block returns None (nothing to match)."""
        block = MatchBlock()
        matcher = ProfileMatcher("test", block)
        result = matcher.match(device_name="Device")
        assert result is None

    def test_name_match(self) -> None:
        """Name substring match works."""
        block = MatchBlock(name=["GlucoSense"])
        matcher = ProfileMatcher("glucosense", block)

        result = matcher.match(device_name="GlucoSense-1234")
        assert result is not None
        assert result.profile == "glucosense"
        assert result.score == 1.0
        assert "name" in result.reasons

    def test_name_case_insensitive(self) -> None:
        """Name matching is case-insensitive."""
        block = MatchBlock(name=["GlucoSense"])
        matcher = ProfileMatcher("glucosense", block)

        result = matcher.match(device_name="GLUCOSENSE")
        assert result is not None

    def test_name_no_match(self) -> None:
        """Non-matching name returns None."""
        block = MatchBlock(name=["GlucoSense"])
        matcher = ProfileMatcher("glucosense", block)

        result = matcher.match(device_name="OtherDevice")
        assert result is None

    def test_name_re_match(self) -> None:
        """Regex name match works."""
        block = MatchBlock(name_re=r"^GS-[0-9A-F]{4}$")
        matcher = ProfileMatcher("glucosense", block)

        result = matcher.match(device_name="GS-1A2B")
        assert result is not None
        assert "name_re" in result.reasons

    def test_name_re_no_match(self) -> None:
        """Non-matching regex returns None."""
        block = MatchBlock(name_re=r"^GS-[0-9A-F]{4}$")
        matcher = ProfileMatcher("glucosense", block)

        result = matcher.match(device_name="GS-TOOLONG")
        assert result is None

    def test_name_re_invalid_regex(self) -> None:
        """Invalid regex doesn't crash, just doesn't match."""
        block = MatchBlock(name_re=r"[invalid")
        matcher = ProfileMatcher("test", block)

        result = matcher.match(device_name="anything")
        assert result is None

    def test_service_uuid_match(self) -> None:
        """Service UUID match works (non-generic UUID gets full weight)."""
        # Use a device-specific UUID (not in generic_uuids.yaml) to get full match
        device_uuid = "12345678-1234-5678-1234-567812345678"
        block = MatchBlock(service_uuids=[device_uuid])
        matcher = ProfileMatcher("custom", block)

        result = matcher.match(service_uuids=[device_uuid])
        assert result is not None
        assert any("service_uuid" in r for r in result.reasons)

    def test_service_uuid_16bit_match(self) -> None:
        """16-bit UUID matches 128-bit expansion."""
        block = MatchBlock(service_uuids=["0x1808"])
        matcher = ProfileMatcher("glucose", block)

        # Device advertises expanded 128-bit form
        result = matcher.match(service_uuids=["00001808-0000-1000-8000-00805f9b34fb"])
        assert result is not None

    def test_manufacturer_match(self) -> None:
        """Manufacturer ID match works."""
        block = MatchBlock(manufacturer=[{"id": 0x0059}])
        matcher = ProfileMatcher("nordic", block)

        result = matcher.match(manufacturer_data={0x0059: "0102abcd"})
        assert result is not None
        assert any("manufacturer" in r for r in result.reasons)

    def test_manufacturer_with_prefix(self) -> None:
        """Manufacturer match with data prefix."""
        block = MatchBlock(manufacturer=[{"id": 0x0059, "prefix": "0102"}])
        matcher = ProfileMatcher("nordic", block)

        # Matching prefix
        result = matcher.match(manufacturer_data={0x0059: "0102abcd"})
        assert result is not None

        # Non-matching prefix
        result = matcher.match(manufacturer_data={0x0059: "9999abcd"})
        assert result is None

    def test_manufacturer_hex_string_id(self) -> None:
        """Manufacturer ID as hex string."""
        block = MatchBlock(manufacturer=[{"id": "0x0059"}])
        matcher = ProfileMatcher("nordic", block)

        result = matcher.match(manufacturer_data={0x0059: "0102"})
        assert result is not None

    def test_combined_scoring(self) -> None:
        """Multiple matchers combine scores correctly."""
        block = MatchBlock(
            name=["GlucoSense"],
            service_uuids=["0x1808"],
            weights={"name": 0.4, "service_uuids": 0.6},
        )
        matcher = ProfileMatcher("glucosense", block)

        # Both match: score = 1.0
        result = matcher.match(
            device_name="GlucoSense",
            service_uuids=["00001808-0000-1000-8000-00805f9b34fb"],
        )
        assert result is not None
        assert result.score == 1.0

        # Only name matches: score = 0.4 / 1.0 = 0.4 (below threshold)
        result = matcher.match(device_name="GlucoSense", service_uuids=[])
        assert result is None  # Below 0.5 threshold

    def test_threshold(self) -> None:
        """Custom threshold affects matching."""
        block = MatchBlock(name=["Device"], service_uuids=["0x1808"])
        matcher = ProfileMatcher("test", block, threshold=0.3)

        # Only name matches, but threshold is low
        result = matcher.match(device_name="Device", service_uuids=[])
        assert result is not None  # 0.375 >= 0.3

    def test_default_weights(self) -> None:
        """Default weights are used when not specified."""
        block = MatchBlock(name=["Device"])
        matcher = ProfileMatcher("test", block)

        assert matcher._weight("name") == DEFAULT_WEIGHTS["name"]
        assert matcher._weight("unknown") == 0.3  # Fallback


class TestMatchProfile:
    """Tests for match_profile convenience function."""

    def test_basic_match(self) -> None:
        """match_profile works as a convenience wrapper."""
        result = match_profile(
            profile_slug="test",
            match_block={"name": "Device"},
            device_name="Device-123",
        )
        assert result is not None
        assert result.profile == "test"

    def test_no_match(self) -> None:
        """match_profile returns None when no match."""
        result = match_profile(
            profile_slug="test",
            match_block={"name": "Device"},
            device_name="Other",
        )
        assert result is None

    def test_custom_threshold(self) -> None:
        """match_profile respects threshold parameter."""
        result = match_profile(
            profile_slug="test",
            match_block={"name": "Device", "service_uuids": ["0x1808"]},
            device_name="Device",
            threshold=0.2,
        )
        assert result is not None


class TestValidateMatchBlock:
    """Tests for validate_match_block."""

    def test_empty_is_valid(self) -> None:
        """Empty block is valid."""
        errors = validate_match_block({})
        assert errors == []

    def test_none_is_valid(self) -> None:
        """None is treated as empty."""
        # This would need to be handled in caller, but function should not crash
        errors = validate_match_block(None)  # type: ignore[arg-type]
        assert errors == []

    def test_valid_full_block(self) -> None:
        """Full valid block passes validation."""
        errors = validate_match_block(
            {
                "medical": True,
                "name": ["GlucoSense"],
                "name_re": "^GS-[0-9]+$",
                "service_uuids": ["0x1808"],
                "manufacturer": [{"id": 0x0059}],
                "weights": {"name": 0.3, "service_uuids": 0.5},
            }
        )
        assert errors == []

    def test_empty_name_string(self) -> None:
        """Empty name string is invalid."""
        errors = validate_match_block({"name": ""})
        assert any("empty string" in e for e in errors)

    def test_empty_name_list(self) -> None:
        """Empty name list is invalid."""
        errors = validate_match_block({"name": []})
        assert any("empty list" in e for e in errors)

    def test_name_wrong_type(self) -> None:
        """Name as int is invalid."""
        errors = validate_match_block({"name": 123})
        assert any("must be string or list" in e for e in errors)

    def test_name_list_wrong_element_type(self) -> None:
        """Name list with non-string is invalid."""
        errors = validate_match_block({"name": ["valid", 123]})
        assert any("must be string" in e for e in errors)

    def test_invalid_regex(self) -> None:
        """Invalid regex is detected."""
        errors = validate_match_block({"name_re": "[invalid"})
        assert any("invalid regex" in e for e in errors)

    def test_service_uuids_wrong_type(self) -> None:
        """Service UUIDs as int is invalid."""
        errors = validate_match_block({"service_uuids": 123})
        assert any("must be string or list" in e for e in errors)

    def test_manufacturer_missing_id(self) -> None:
        """Manufacturer dict without id is invalid."""
        errors = validate_match_block({"manufacturer": {"prefix": "01"}})
        assert any("missing 'id'" in e for e in errors)

    def test_weights_wrong_type(self) -> None:
        """Weights as list is invalid."""
        errors = validate_match_block({"weights": ["name"]})
        assert any("must be dict" in e for e in errors)

    def test_weights_unknown_key(self) -> None:
        """Unknown weight key is flagged."""
        errors = validate_match_block({"weights": {"unknown": 0.5}})
        assert any("unknown key" in e for e in errors)

    def test_weights_out_of_range(self) -> None:
        """Weight > 1 is invalid."""
        errors = validate_match_block({"weights": {"name": 1.5}})
        assert any("must be 0-1" in e for e in errors)

    def test_weights_negative(self) -> None:
        """Negative weight is invalid."""
        errors = validate_match_block({"weights": {"name": -0.1}})
        assert any("must be 0-1" in e for e in errors)


class TestNameReWeight:
    """Tests for name_re weight handling."""

    def test_name_re_default_weight(self) -> None:
        """name_re uses default weight of 0.3 when not specified in weights."""
        block = MatchBlock(name_re="^GS-[0-9]+$")
        matcher = ProfileMatcher("test", block)

        # Default weight for name_re should be 0.3
        assert matcher._weight("name_re") == 0.3

    def test_name_re_custom_weight(self) -> None:
        """name_re uses custom weight when specified."""
        block = MatchBlock(name_re="^GS-[0-9]+$", weights={"name_re": 0.5})
        matcher = ProfileMatcher("test", block)

        assert matcher._weight("name_re") == 0.5


class TestGlucosenseOpenScoring:
    """Tests for glucosense_open.yaml profile scoring."""

    def test_glucosense_sim_full_match(self) -> None:
        """GlucoSense sim matches glucosense_open profile with high score."""
        from pathlib import Path

        import yaml

        profile_path = (
            Path(__file__).parent.parent.parent
            / "src"
            / "brat"
            / "profiles"
            / "glucosense_open.yaml"
        )
        if not profile_path.exists():
            import pytest

            pytest.skip("glucosense_open.yaml not found")

        with profile_path.open() as f:
            profile_data = yaml.safe_load(f)

        match_block = profile_data.get("match", {})
        block = MatchBlock.from_dict(match_block)
        matcher = ProfileMatcher("glucosense-open", block)

        # Match against GlucoSense sim device data
        result = matcher.match(
            device_name="GlucoSense",
            service_uuids=[
                "6e400001-b5a3-f393-e0a9-e50e24dcca9e",  # Nordic UART
                "00001808-0000-1000-8000-00805f9b34fb",  # Glucose
            ],
            manufacturer_data={0x0059: "0102abcd"},  # Nordic with prefix
        )

        assert result is not None
        assert result.profile == "glucosense-open"
        assert result.score >= 0.7  # Should have good score with all matches
        assert len(result.reasons) >= 3  # name, service_uuids, manufacturer

    def test_glucosense_name_regex_match(self) -> None:
        """GlucoSense name matching via regex with default weight."""
        # Test that name_re "^GS-[0-9A-F]{4}$" matches and uses default 0.3 weight
        block = MatchBlock(
            name_re="^GS-[0-9A-F]{4}$",
            # No explicit name_re weight - should use default 0.3
        )
        matcher = ProfileMatcher("glucosense-open", block, threshold=0.2)

        result = matcher.match(device_name="GS-7A21")

        assert result is not None
        assert any("name_re" in r for r in result.reasons)
