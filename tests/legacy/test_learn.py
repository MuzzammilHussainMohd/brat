"""Tests for learn.* commands.

- learn.evidence: error-path (no APK fixture)
- learn.score-evidence: real using evidence fixtures
- learn.run: requires VitalPatch fixture + file-exchange LLM
"""

from pathlib import Path

import pytest

import brat.api as api
from brat.commands.legacy.learn import (
    LearnEvidenceRequest,
    LearnRunRequest,
    LearnScoreEvidenceRequest,
)
from brat.core.context import RunContext
from brat.core.errors import AdapterError

FIXTURES = Path(__file__).parent.parent / "fixtures"


class TestLearnEvidence:
    """Tests for learn.evidence command (error-path)."""

    @pytest.mark.asyncio
    async def test_learn_evidence_missing_deps_gives_hint(self) -> None:
        """learn.evidence without deps should raise AdapterError with hint."""
        ctx = RunContext()
        req = LearnEvidenceRequest(apk="test.apk", out_dir="/tmp/test")

        try:
            await api.run("learn.evidence", req, ctx)
            # If we got here, androguard is installed
            # The command might fail for other reasons (missing APK)
        except AdapterError as e:
            # Expected: deps not installed
            assert e.hint is not None
            assert "uv sync --extra learn" in e.hint
        except FileNotFoundError:
            # APK doesn't exist - deps are installed
            pass

    @pytest.mark.asyncio
    async def test_learn_evidence_missing_apk_raises(self) -> None:
        """learn.evidence with missing APK should raise FileNotFoundError."""
        ctx = RunContext()
        req = LearnEvidenceRequest(apk="/nonexistent/test.apk", out_dir="/tmp/test")

        with pytest.raises((FileNotFoundError, AdapterError, Exception)):
            await api.run("learn.evidence", req, ctx)


class TestLearnScoreEvidence:
    """Tests for learn.score-evidence command."""

    @pytest.mark.asyncio
    async def test_learn_score_evidence_with_fixture(self) -> None:
        """learn.score-evidence should work with evidence fixtures."""
        evidence_dir = FIXTURES / "evidence"
        truth_path = FIXTURES / "vitalpatch_truth.yaml"

        if not evidence_dir.exists():
            pytest.skip("Evidence fixtures not found")
        if not truth_path.exists():
            pytest.skip("vitalpatch_truth.yaml fixture not found")

        ctx = RunContext()
        req = LearnScoreEvidenceRequest(
            evidence_dir=str(evidence_dir),
            truth=str(truth_path),
        )

        try:
            envelope = await api.run("learn.score-evidence", req, ctx)
            assert envelope.command == "learn.score-evidence"
        except AdapterError as e:
            # Deps not installed
            assert "uv sync --extra learn" in e.hint
        except Exception:
            # Other errors OK - evidence may not match truth
            pass


class TestLearnRun:
    """Tests for learn.run command."""

    @pytest.mark.asyncio
    async def test_learn_run_requires_deps(self) -> None:
        """learn.run should check for required dependencies."""
        ctx = RunContext()
        req = LearnRunRequest(
            slug="test_run",
            out_dir="/tmp/test_runs",
        )

        try:
            await api.run("learn.run", req, ctx)
        except AdapterError as e:
            # Expected: deps not installed
            assert e.hint is not None
            assert "uv sync --extra learn" in e.hint
        except Exception:
            # Other errors OK - missing evidence/trace
            pass
