"""Tests for profile match block validation.

Verifies that Profile.validate() checks match blocks using
the SPEC-01 §6.2 validate_match_block function.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from brat.core.profile import Profile


class TestProfileMatchValidation:
    """Tests for match block validation in profiles."""

    def test_valid_match_block_passes(self, tmp_path: Path) -> None:
        """Profile with valid match block validates successfully."""
        profile_path = tmp_path / "valid.yaml"
        profile_path.write_text("""
brat_profile_version: 1
device:
  slug: test-valid
  name: Test Device
match:
  name: ["Device"]
  service_uuids: ["0x1808"]
  manufacturer:
    - {id: 0x0059}
  weights:
    name: 0.3
    service_uuids: 0.5
advertising:
  local_name: Device
gatt:
  services:
    - uuid: 00001808-0000-1000-8000-00805f9b34fb
      name: Glucose
      primary: true
      handle: 1
      characteristics:
        - uuid: 00002a18-0000-1000-8000-00805f9b34fb
          name: Glucose Measurement
          properties: [read]
          handle: 2
""")
        profile = Profile.load(profile_path)
        problems = profile.validate()
        # No match-related errors
        assert not any("match:" in p for p in problems)

    def test_invalid_regex_flagged(self, tmp_path: Path) -> None:
        """Profile with invalid regex in match block fails validation."""
        profile_path = tmp_path / "bad_regex.yaml"
        profile_path.write_text("""
brat_profile_version: 1
device:
  slug: test-bad-regex
  name: Test Device
match:
  name_re: "[invalid"
advertising:
  local_name: Device
gatt:
  services:
    - uuid: 00001808-0000-1000-8000-00805f9b34fb
      name: Test
      primary: true
      handle: 1
      characteristics:
        - uuid: 00002a18-0000-1000-8000-00805f9b34fb
          name: Test
          properties: [read]
          handle: 2
""")
        profile = Profile.load(profile_path)
        problems = profile.validate()
        # Should have an invalid regex error
        assert any("match:" in p and "invalid regex" in p for p in problems)

    def test_weight_out_of_range_flagged(self, tmp_path: Path) -> None:
        """Profile with weight > 1 fails validation."""
        profile_path = tmp_path / "bad_weight.yaml"
        profile_path.write_text("""
brat_profile_version: 1
device:
  slug: test-bad-weight
  name: Test Device
match:
  name: ["Device"]
  weights:
    name: 1.5
advertising:
  local_name: Device
gatt:
  services:
    - uuid: 00001808-0000-1000-8000-00805f9b34fb
      name: Test
      primary: true
      handle: 1
      characteristics:
        - uuid: 00002a18-0000-1000-8000-00805f9b34fb
          name: Test
          properties: [read]
          handle: 2
""")
        profile = Profile.load(profile_path)
        problems = profile.validate()
        # Should have a weight error
        assert any("match:" in p and "must be 0-1" in p for p in problems)

    def test_manufacturer_missing_id_flagged(self, tmp_path: Path) -> None:
        """Profile with manufacturer missing id fails validation."""
        profile_path = tmp_path / "bad_mfr.yaml"
        profile_path.write_text("""
brat_profile_version: 1
device:
  slug: test-bad-mfr
  name: Test Device
match:
  manufacturer:
    - {prefix: "0102"}
advertising:
  local_name: Device
gatt:
  services:
    - uuid: 00001808-0000-1000-8000-00805f9b34fb
      name: Test
      primary: true
      handle: 1
      characteristics:
        - uuid: 00002a18-0000-1000-8000-00805f9b34fb
          name: Test
          properties: [read]
          handle: 2
""")
        profile = Profile.load(profile_path)
        problems = profile.validate()
        # Should have a manufacturer error
        assert any("match:" in p and "missing 'id'" in p for p in problems)

    def test_glucosense_open_validates(self) -> None:
        """glucosense_open.yaml match block validates correctly."""
        # This tests the actual shipped profile
        profile_dir = Path(__file__).parent.parent.parent / "src" / "brat" / "profiles"
        profile_path = profile_dir / "glucosense_open.yaml"

        if not profile_path.exists():
            pytest.skip("glucosense_open.yaml not found")

        profile = Profile.load(profile_path)
        problems = profile.validate()
        # Should have no match-related errors
        assert not any("match:" in p for p in problems), (
            f"Match errors: {[p for p in problems if 'match:' in p]}"
        )


class TestBratProfilesValidateIntegration:
    """Integration test that Profile.validate() is used by profiles command."""

    def test_profile_validate_includes_match_errors(self, tmp_path: Path) -> None:
        """Profile.validate() includes match block validation errors."""
        profile_path = tmp_path / "profile_with_errors.yaml"
        profile_path.write_text("""
brat_profile_version: 1
device:
  slug: has-errors
  name: Profile With Errors
match:
  name_re: "[unclosed"
  weights:
    unknown_key: 0.5
advertising:
  local_name: Device
gatt:
  services:
    - uuid: 00001800-0000-1000-8000-00805f9b34fb
      name: Generic Access
      primary: true
      handle: 1
      characteristics:
        - uuid: 00002a00-0000-1000-8000-00805f9b34fb
          name: Device Name
          properties: [read]
          handle: 2
""")
        profile = Profile.load(profile_path)
        problems = profile.validate()

        # Should have match errors
        match_errors = [p for p in problems if p.startswith("match:")]
        assert len(match_errors) >= 2  # At least regex and unknown key errors
        assert any("invalid regex" in e for e in match_errors)
        assert any("unknown key" in e for e in match_errors)
