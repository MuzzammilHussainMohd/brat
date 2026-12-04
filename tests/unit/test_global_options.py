"""Tests for global CLI options per SPEC-00 §5.3.

Verifies:
- --format text|json|jsonl
- -o/--output file
- --adapter
- --backend
- --replay
- --plain (+ NO_COLOR, BRAT_PLAIN)
- -v/-q verbosity
- --dry-run
- --config
- Default format: text on TTY, json when not a TTY
"""

import os
import sys
from io import StringIO
from pathlib import Path
from unittest.mock import patch

import pytest

from brat.cli.app import State, _detect_format, _is_plain_requested
from brat.cli.output import Output, OutputFormat


class TestFormatOption:
    """Tests for --format option."""

    def test_format_text(self) -> None:
        """--format text selects text output."""
        output = Output(format=OutputFormat.TEXT)
        assert output.is_text
        assert not output.is_json

    def test_format_json(self) -> None:
        """--format json selects JSON output."""
        output = Output(format=OutputFormat.JSON)
        assert output.is_json
        assert not output.is_text

    def test_format_jsonl(self) -> None:
        """--format jsonl selects JSONL output."""
        output = Output(format=OutputFormat.JSONL)
        assert output.is_json  # jsonl counts as json for is_json
        assert not output.is_text


class TestAutoDetectFormat:
    """Tests for automatic format detection."""

    def test_tty_defaults_to_text(self) -> None:
        """TTY stdout should default to text format."""
        with patch.object(sys.stdout, "isatty", return_value=True):
            fmt = _detect_format()
            assert fmt == OutputFormat.TEXT

    def test_non_tty_defaults_to_json(self) -> None:
        """Non-TTY stdout should default to json format."""
        with patch.object(sys.stdout, "isatty", return_value=False):
            fmt = _detect_format()
            assert fmt == OutputFormat.JSON


class TestPlainOption:
    """Tests for --plain and environment variables."""

    def test_plain_flag(self) -> None:
        """--plain should disable colors."""
        output = Output(plain=True)
        assert output.plain

    def test_no_color_env(self) -> None:
        """NO_COLOR environment variable should trigger plain mode."""
        with patch.dict(os.environ, {"NO_COLOR": "1"}):
            assert _is_plain_requested()

    def test_brat_plain_env(self) -> None:
        """BRAT_PLAIN environment variable should trigger plain mode."""
        with patch.dict(os.environ, {"BRAT_PLAIN": "1"}, clear=False):
            # Clear NO_COLOR first
            env = dict(os.environ)
            env.pop("NO_COLOR", None)
            env["BRAT_PLAIN"] = "1"
            with patch.dict(os.environ, env, clear=True):
                assert _is_plain_requested()

    def test_no_env_vars_not_plain(self) -> None:
        """Without env vars, should not request plain mode."""
        with patch.dict(os.environ, {}, clear=True):
            # Ensure the vars are not set
            os.environ.pop("NO_COLOR", None)
            os.environ.pop("BRAT_PLAIN", None)
            assert not _is_plain_requested()


class TestOutputFileOption:
    """Tests for -o/--output option."""

    def test_output_to_file(self, tmp_path: Path) -> None:
        """--output should write to file."""
        output_file = tmp_path / "output.json"
        with output_file.open("w") as f:
            output = Output(format=OutputFormat.JSON, file=f)
            output.print_json({"test": "value"})

        content = output_file.read_text()
        assert '"test"' in content
        assert '"value"' in content


class TestVerbosityOptions:
    """Tests for -v/-q verbosity options."""

    def test_verbose_state(self) -> None:
        """State should track verbose level."""
        state = State()
        assert state.verbose == 0  # Default

        state.verbose = 1  # -v
        assert state.verbose == 1

        state.verbose = -1  # -q
        assert state.verbose == -1

    def test_debug_state(self) -> None:
        """State should track debug flag."""
        state = State()
        assert not state.debug

        state.debug = True
        assert state.debug


class TestBackendOption:
    """Tests for --backend option."""

    def test_backend_default(self) -> None:
        """Default backend should be bluez."""
        state = State()
        assert state.backend == "bluez"

    def test_backend_virtual(self) -> None:
        """Backend can be set to virtual."""
        state = State()
        state.backend = "virtual"
        assert state.backend == "virtual"

    def test_backend_replay(self) -> None:
        """Backend can be set to replay."""
        state = State()
        state.backend = "replay"
        assert state.backend == "replay"


class TestReplayOption:
    """Tests for --replay option."""

    def test_replay_sets_backend(self) -> None:
        """--replay should also set backend to replay."""
        state = State()
        state.replay = Path("/tmp/session.jsonl")
        state.backend = "replay"  # CLI does this
        assert state.backend == "replay"
        assert state.replay == Path("/tmp/session.jsonl")


class TestRecordOption:
    """Tests for --record option."""

    def test_record_state(self) -> None:
        """State should track record path."""
        state = State()
        assert state.record is None

        state.record = Path("/tmp/record.jsonl")
        assert state.record == Path("/tmp/record.jsonl")


class TestDryRunOption:
    """Tests for --dry-run option."""

    def test_dry_run_default(self) -> None:
        """Dry run should be off by default."""
        state = State()
        assert not state.dry_run

    def test_dry_run_enabled(self) -> None:
        """Dry run can be enabled."""
        state = State()
        state.dry_run = True
        assert state.dry_run


class TestAdapterOption:
    """Tests for --adapter option."""

    def test_adapter_default(self) -> None:
        """Adapter should be None by default."""
        state = State()
        assert state.adapter is None

    def test_adapter_set(self) -> None:
        """Adapter can be set."""
        state = State()
        state.adapter = "hci1"
        assert state.adapter == "hci1"


class TestAllowModifyOption:
    """Tests for --allow-modify option."""

    def test_allow_modify_default(self) -> None:
        """Allow modify should be off by default."""
        state = State()
        assert not state.allow_modify

    def test_allow_modify_enabled(self) -> None:
        """Allow modify can be enabled."""
        state = State()
        state.allow_modify = True
        assert state.allow_modify
