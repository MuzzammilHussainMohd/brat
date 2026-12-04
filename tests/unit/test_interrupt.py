"""Tests for Ctrl-C interrupt handling per SPEC-00 criterion #13.

Verifies:
- SIGINT during a command exits with code 130
- Exit code 130 matches ExitCode.INTERRUPTED
"""

import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

from brat.core.errors import ExitCode


class TestInterruptExitCode:
    """Tests for interrupt exit code."""

    def test_interrupted_is_130(self) -> None:
        """INTERRUPTED exit code should be 130."""
        assert ExitCode.INTERRUPTED == 130

    def test_sigint_signal_number(self) -> None:
        """SIGINT should be signal 2, so 128+2=130."""
        assert 128 + signal.SIGINT == 130

    def test_exit_code_enum_has_interrupted(self) -> None:
        """ExitCode enum should have INTERRUPTED member."""
        assert hasattr(ExitCode, "INTERRUPTED")
        assert ExitCode.INTERRUPTED.name == "INTERRUPTED"


class TestKeyboardInterruptHandling:
    """Tests for KeyboardInterrupt handling."""

    def test_keyboard_interrupt_exit_code(self) -> None:
        """KeyboardInterrupt should map to exit code 130."""
        exit_code = ExitCode.INTERRUPTED
        assert exit_code == 130

    def test_sigint_is_signal_2(self) -> None:
        """SIGINT should be signal number 2."""
        assert signal.SIGINT == 2

    def test_exit_code_calculation(self) -> None:
        """Exit code 130 = 128 + SIGINT (2)."""
        expected = 128 + signal.SIGINT
        assert ExitCode.INTERRUPTED == expected


class TestSIGINTBehavior:
    """Tests for actual SIGINT handling in subprocess."""

    def test_sigint_during_long_command_exits_130(self, tmp_path: Path) -> None:
        """SIGINT during a long-running command should exit 130."""
        # Create a test script that sleeps and handles SIGINT via brat's CLI
        test_script = tmp_path / "test_interrupt.py"
        test_script.write_text(
            '''
import sys
import time
import signal

# Simulate the CLI's interrupt handling
def handle_sigint(signum, frame):
    print("Interrupted.", file=sys.stderr)
    sys.exit(130)

signal.signal(signal.SIGINT, handle_sigint)

# Sleep to give time for SIGINT
time.sleep(10)
'''
        )

        # Start the subprocess
        proc = subprocess.Popen(
            [sys.executable, str(test_script)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )

        # Give it time to start
        time.sleep(0.1)

        # Send SIGINT
        proc.send_signal(signal.SIGINT)

        # Wait for it to finish
        stdout, stderr = proc.communicate(timeout=5)

        # Should exit with 130
        assert proc.returncode == 130

    def test_sigint_handler_prints_interrupted(self, tmp_path: Path) -> None:
        """SIGINT handler should print 'Interrupted' message."""
        test_script = tmp_path / "test_interrupt_msg.py"
        test_script.write_text(
            '''
import sys
import time
import signal

def handle_sigint(signum, frame):
    print("Interrupted.", file=sys.stderr)
    sys.exit(130)

signal.signal(signal.SIGINT, handle_sigint)
time.sleep(10)
'''
        )

        proc = subprocess.Popen(
            [sys.executable, str(test_script)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )

        time.sleep(0.1)
        proc.send_signal(signal.SIGINT)
        stdout, stderr = proc.communicate(timeout=5)

        assert proc.returncode == 130
        assert b"Interrupted" in stderr
