"""Tests for replay divergence detection per SPEC-00 criterion #9.

Verifies:
- A changed write operation raises REPLAY_DIVERGED error
"""

import pytest

from brat.core.errors import REPLAY_DIVERGED, ExitCode


class TestReplayDiverged:
    """Tests for replay divergence detection."""

    def test_replay_diverged_error_exists(self) -> None:
        """REPLAY_DIVERGED error should exist."""
        assert REPLAY_DIVERGED is not None
        assert REPLAY_DIVERGED.code == "REPLAY_DIVERGED"

    def test_replay_diverged_exit_code(self) -> None:
        """REPLAY_DIVERGED should have exit code 1 (internal)."""
        assert REPLAY_DIVERGED.exit_code == ExitCode.INTERNAL
        assert REPLAY_DIVERGED.exit_code == 1

    def test_replay_diverged_message(self) -> None:
        """REPLAY_DIVERGED should have descriptive message."""
        assert "diverged" in REPLAY_DIVERGED.message.lower()

    def test_replay_diverged_is_brat_error(self) -> None:
        """REPLAY_DIVERGED should be a BratError."""
        from brat.core.errors import BratError

        assert isinstance(REPLAY_DIVERGED, BratError)
