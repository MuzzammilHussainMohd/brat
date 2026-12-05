"""Tests for profiles.* commands.

These run for real against the bundled profiles directory.
"""

import pytest

import brat.api as api
from brat.commands.base import EmptyRequest
from brat.commands.legacy.profiles import ProfilesShowRequest, ProfilesValidateRequest
from brat.core.context import RunContext
from brat.core.profile import available_profiles


class TestProfilesList:
    """Tests for profiles.list command."""

    @pytest.mark.asyncio
    async def test_profiles_list_finds_bundled_profiles(self) -> None:
        """profiles.list should find the bundled profiles."""
        ctx = RunContext()
        envelope = await api.run("profiles.list", EmptyRequest(), ctx)

        assert envelope.status.value == "ok"
        assert envelope.data is not None
        assert envelope.data.count > 0

        # Check glucosense is in the list
        profile_names = [p.get("name") for p in envelope.data.profiles]
        assert any("glucosense" in name.lower() for name in profile_names if name)


class TestProfilesShow:
    """Tests for profiles.show command."""

    @pytest.mark.asyncio
    async def test_profiles_show_glucosense(self) -> None:
        """profiles.show should return a full profile."""
        profiles = list(available_profiles())
        glucosense = next((p for p in profiles if "glucosense" in p.name.lower()), None)
        if not glucosense:
            pytest.skip("glucosense profile not found")

        ctx = RunContext()
        req = ProfilesShowRequest(name=glucosense.stem)
        envelope = await api.run("profiles.show", req, ctx)

        assert envelope.status.value == "ok"
        assert envelope.data is not None
        assert envelope.data.profile is not None


class TestProfilesValidate:
    """Tests for profiles.validate command."""

    @pytest.mark.asyncio
    async def test_profiles_validate_all(self) -> None:
        """profiles.validate should validate all profiles."""
        ctx = RunContext()
        req = ProfilesValidateRequest(name=None)
        envelope = await api.run("profiles.validate", req, ctx)

        assert envelope.status.value == "ok"
        assert envelope.data is not None
        assert isinstance(envelope.data.valid, list)
        assert isinstance(envelope.data.invalid, list)

    @pytest.mark.asyncio
    async def test_profiles_validate_single(self) -> None:
        """profiles.validate should validate a single profile."""
        profiles = list(available_profiles())
        if not profiles:
            pytest.skip("No profiles available")

        ctx = RunContext()
        req = ProfilesValidateRequest(name=profiles[0].stem)
        envelope = await api.run("profiles.validate", req, ctx)

        assert envelope.status.value == "ok"
        assert envelope.data is not None
