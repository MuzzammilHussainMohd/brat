"""Tests for replay divergence detection per SPEC-00 criterion #9.

Verifies:
- A changed write operation raises REPLAY_DIVERGED error
"""

import json
from pathlib import Path

import pytest

from brat.core.errors import REPLAY_DIVERGED, ExitCode
from brat.core.evidence import SessionWriter


class TestReplayDiverged:
    """Tests for replay divergence detection."""

    def test_replay_diverged_error_exists(self) -> None:
        """REPLAY_DIVERGED error should exist."""
        assert REPLAY_DIVERGED is not None
        assert REPLAY_DIVERGED.code == "REPLAY_DIVERGED"

    def test_replay_diverged_exit_code(self) -> None:
        """REPLAY_DIVERGED should have exit code 5 (target behaved differently)."""
        assert REPLAY_DIVERGED.exit_code == ExitCode.TARGET
        assert REPLAY_DIVERGED.exit_code == 5

    def test_replay_diverged_message(self) -> None:
        """REPLAY_DIVERGED should have descriptive message."""
        assert "diverged" in REPLAY_DIVERGED.message.lower()

    def test_replay_diverged_is_brat_error(self) -> None:
        """REPLAY_DIVERGED should be a BratError."""
        from brat.core.errors import BratError

        assert isinstance(REPLAY_DIVERGED, BratError)


class TestReplayDivergenceDetection:
    """Tests for actual replay divergence detection."""

    def test_edited_write_bytes_raises_diverged(self, tmp_path: Path) -> None:
        """Editing recorded write bytes should trigger REPLAY_DIVERGED on replay."""
        from brat.backends.replay import ReplayBackend, ReplayDivergedError

        # Record a session with a write
        session_path = tmp_path / "session.jsonl"
        writer = SessionWriter(session_path)
        writer.write("connect", address="AA:BB:CC:DD:EE:FF")
        writer.write("connected", address="AA:BB:CC:DD:EE:FF")
        writer.write(
            "write",
            uuid="12345678-1234-1234-1234-123456789abc",
            value=b"\x01\x02\x03\x04",
            response=True,
        )
        writer.write("disconnect", address="AA:BB:CC:DD:EE:FF")
        writer.close()

        # Tamper with the recorded write bytes
        content = session_path.read_text()
        lines = content.split("\n")
        tampered_lines = []
        for line in lines:
            if line.strip():
                data = json.loads(line)
                if data.get("op") == "write":
                    # Change the recorded value
                    data["value"] = "deadbeef"  # Different from original 01020304
                tampered_lines.append(json.dumps(data))
        session_path.write_text("\n".join(tampered_lines) + "\n")

        # Create replay backend and connection
        backend = ReplayBackend(session_path)
        import asyncio

        asyncio.run(backend.open())

        # Create connection
        conn = asyncio.run(backend.connect("AA:BB:CC:DD:EE:FF"))

        # Try to write with original bytes - should raise ReplayDivergedError
        with pytest.raises(ReplayDivergedError) as exc_info:
            asyncio.run(
                conn.write_characteristic(
                    "12345678-1234-1234-1234-123456789abc", b"\x01\x02\x03\x04"
                )
            )

        # Verify it's the right kind of error
        assert "diverged" in str(exc_info.value).lower() or exc_info.value.exit_code == 1

        asyncio.run(backend.close())

    def test_matching_write_bytes_succeeds(self, tmp_path: Path) -> None:
        """Matching write bytes should succeed on replay."""
        from brat.backends.replay import ReplayBackend

        # Record a session with a write
        session_path = tmp_path / "session.jsonl"
        writer = SessionWriter(session_path)
        writer.write("connect", address="AA:BB:CC:DD:EE:FF")
        writer.write("connected", address="AA:BB:CC:DD:EE:FF")
        writer.write(
            "write",
            uuid="12345678-1234-1234-1234-123456789abc",
            value=b"\x01\x02\x03\x04",
            response=True,
        )
        writer.write("disconnect", address="AA:BB:CC:DD:EE:FF")
        writer.close()

        # Create replay backend and verify it loads
        backend = ReplayBackend(session_path)
        import asyncio

        asyncio.run(backend.open())

        # Connect should work
        conn = asyncio.run(backend.connect("AA:BB:CC:DD:EE:FF"))
        assert conn.connected

        # Write with matching bytes should not raise
        asyncio.run(
            conn.write_characteristic("12345678-1234-1234-1234-123456789abc", b"\x01\x02\x03\x04")
        )

        asyncio.run(backend.close())
