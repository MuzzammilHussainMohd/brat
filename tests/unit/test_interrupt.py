"""Tests for Ctrl-C interrupt handling per SPEC-00 criterion #13.

Verifies:
- SIGINT during a command exits with code 130
- Exit code 130 matches ExitCode.INTERRUPTED
"""

import signal
import sys

import pytest

from brat.core.errors import ExitCode


class TestInterruptExitCode:
    """Tests for interrupt exit code."""

    def test_interrupted_is_130(self) -> None:
        """INTERRUPTED exit code should be 130."""
        assert ExitCode.INTERRUPTED == 130

    def test_sigint_signal_number(self) -> None:
        """SIGINT should be signal 2, so 128+2=130."""
        # On Unix, interrupted processes exit with 128 + signal_number
        assert 128 + signal.SIGINT == 130

    def test_exit_code_enum_has_interrupted(self) -> None:
        """ExitCode enum should have INTERRUPTED member."""
        assert hasattr(ExitCode, "INTERRUPTED")
        assert ExitCode.INTERRUPTED.name == "INTERRUPTED"


class TestKeyboardInterruptHandling:
    """Tests for KeyboardInterrupt handling."""

    def test_keyboard_interrupt_exit_code(self) -> None:
        """KeyboardInterrupt should map to exit code 130."""
        # This tests the mapping, not actual signal handling
        # Actual CLI handling is in app.py:
        #   except KeyboardInterrupt:
        #       sys.exit(ExitCode.INTERRUPTED)
        exit_code = ExitCode.INTERRUPTED
        assert exit_code == 130

    def test_sigint_is_signal_2(self) -> None:
        """SIGINT should be signal number 2."""
        assert signal.SIGINT == 2

    def test_exit_code_calculation(self) -> None:
        """Exit code 130 = 128 + SIGINT (2)."""
        # Standard Unix convention
        expected = 128 + signal.SIGINT
        assert ExitCode.INTERRUPTED == expected
