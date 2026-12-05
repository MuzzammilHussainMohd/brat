"""Tests for score command.

Runs for real using bundled profiles and fixtures.
"""

from pathlib import Path

import pytest

import brat.api as api
from brat.commands.legacy.score import ScoreRequest
from brat.core.context import RunContext

FIXTURES = Path(__file__).parent.parent / "fixtures"


class TestScoreCommand:
    """Tests for score command."""

    @pytest.mark.asyncio
    async def test_score_with_fixture_profiles(self) -> None:
        """Score command should work with fixture profiles that have messages."""
        truth_path = FIXTURES / "glucosense_truth.yaml"
        if not truth_path.exists():
            pytest.skip("glucosense_truth.yaml fixture not found")

        ctx = RunContext()
        req = ScoreRequest(
            inferred=str(truth_path),
            truth=str(truth_path),
        )

        envelope = await api.run("score", req, ctx)

        assert envelope.command == "score"
        assert envelope.status.value == "ok"
        assert envelope.data is not None
        assert envelope.data.scores is not None

    @pytest.mark.asyncio
    async def test_score_with_truth_fixture(self) -> None:
        """Score command should work with truth fixture."""
        truth_path = FIXTURES / "glucosense_truth.yaml"
        if not truth_path.exists():
            pytest.skip("glucosense_truth.yaml fixture not found")

        ctx = RunContext()
        req = ScoreRequest(
            inferred=str(truth_path),
            truth=str(truth_path),
        )

        envelope = await api.run("score", req, ctx)

        assert envelope.command == "score"
        assert envelope.status.value == "ok"
        assert envelope.data is not None

    @pytest.mark.asyncio
    async def test_score_with_vitalpatch_fixture(self) -> None:
        """Score command should work with VitalPatch fixture."""
        truth_path = FIXTURES / "vitalpatch_truth.yaml"
        if not truth_path.exists():
            pytest.skip("vitalpatch_truth.yaml fixture not found")

        ctx = RunContext()
        req = ScoreRequest(
            inferred=str(truth_path),
            truth=str(truth_path),
        )

        envelope = await api.run("score", req, ctx)

        assert envelope.command == "score"
        assert envelope.status.value == "ok"
        assert envelope.data is not None
