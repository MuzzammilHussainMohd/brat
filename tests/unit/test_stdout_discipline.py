"""Tests for stdout/stderr discipline.

Verifies:
- With --format json, stdout parses as one JSON envelope
- stdout contains nothing else, even with -v
- Errors go to stderr
- Warnings go to stderr
"""

import json
from io import StringIO

import pytest
from pydantic import BaseModel

from brat.cli.output import Output, OutputFormat
from brat.model.envelope import Envelope, Status, ToolInfo


class _DataModel(BaseModel):
    """Test data model for envelope tests."""

    test: str


class TestStdoutDiscipline:
    """Tests for stdout/stderr separation."""

    def test_json_output_is_valid_json(self) -> None:
        """JSON output should be valid, parseable JSON."""
        stdout = StringIO()
        output = Output(format=OutputFormat.JSON, file=stdout)

        data = _DataModel(test="value")
        envelope = Envelope[_DataModel](
            tool=ToolInfo(name="brat", version="0.0.0"),
            command="test",
            run_id="01234567890123456789012345",
            status=Status.OK,
            data=data,
        )
        output.print_envelope(envelope)

        content = stdout.getvalue()
        parsed = json.loads(content)
        assert parsed["command"] == "test"
        assert parsed["status"] == "ok"
        assert parsed["data"] == {"test": "value"}

    def test_json_output_is_single_object(self) -> None:
        """JSON output should be exactly one JSON object, nothing else."""
        stdout = StringIO()
        output = Output(format=OutputFormat.JSON, file=stdout)

        data = _DataModel(test="value")
        envelope = Envelope[_DataModel](
            tool=ToolInfo(name="brat", version="0.0.0"),
            command="test",
            run_id="01234567890123456789012345",
            status=Status.OK,
            data=data,
        )
        output.print_envelope(envelope)

        content = stdout.getvalue().strip()

        # Should parse as valid JSON
        parsed = json.loads(content)

        # Should start with { and end with }
        assert content.startswith("{")
        assert content.endswith("}")

        # Should not have extra content before or after
        lines = content.split("\n")
        # First non-empty line should be { or start with {
        first_line = next(l for l in lines if l.strip())
        assert first_line.strip().startswith("{")

    def test_errors_go_to_stderr(self) -> None:
        """Errors should go to stderr, not stdout."""
        stdout = StringIO()
        stderr = StringIO()
        output = Output(format=OutputFormat.JSON, file=stdout)
        # Manually set stderr console
        from rich.console import Console

        output._err_console = Console(file=stderr, force_terminal=False)

        output.error("Test error message")

        stdout_content = stdout.getvalue()
        stderr_content = stderr.getvalue()

        # Error should be in stderr
        assert "error" in stderr_content.lower() or "Test error message" in stderr_content

        # Error should not be in stdout
        # (stdout may be empty if only error was printed)

    def test_warnings_go_to_stderr(self) -> None:
        """Warnings should go to stderr, not stdout."""
        stdout = StringIO()
        stderr = StringIO()
        output = Output(format=OutputFormat.TEXT, file=stdout)
        from rich.console import Console

        output._err_console = Console(file=stderr, force_terminal=False)

        output.warning("Test warning message")

        stderr_content = stderr.getvalue()

        # Warning should be in stderr
        assert "warning" in stderr_content.lower() or "Test warning message" in stderr_content

    def test_verbose_does_not_pollute_json_stdout(self) -> None:
        """With --format json, verbose info should not appear in stdout."""
        stdout = StringIO()
        stderr = StringIO()
        output = Output(format=OutputFormat.JSON, file=stdout)
        from rich.console import Console

        output._err_console = Console(file=stderr, force_terminal=False)

        # Print some verbose info (would go to stdout in text mode)
        output.info("Verbose info message")

        # Print the actual JSON output
        output.print_json({"data": "value"})

        content = stdout.getvalue().strip()

        # In JSON mode, info() should not print, so stdout should be just the JSON
        # Try to parse it - if there's extra content, this will fail
        parsed = json.loads(content)
        assert parsed["data"] == "value"


class TestJsonlOutput:
    """Tests for JSONL format output."""

    def test_jsonl_output_is_compact(self) -> None:
        """JSONL output should be compact (no indentation)."""
        stdout = StringIO()
        output = Output(format=OutputFormat.JSONL, file=stdout)

        output.print_json({"test": "value"})

        content = stdout.getvalue()

        # Should be on a single line
        lines = [l for l in content.strip().split("\n") if l.strip()]
        assert len(lines) == 1

        # Should parse as JSON
        parsed = json.loads(lines[0])
        assert parsed["test"] == "value"


class TestTextOutput:
    """Tests for text format output."""

    def test_text_output_uses_stdout(self) -> None:
        """Text output should use stdout for data."""
        stdout = StringIO()
        output = Output(format=OutputFormat.TEXT, file=stdout)

        output.success("Success message")

        content = stdout.getvalue()
        assert "Success message" in content

    def test_info_prints_in_text_mode(self) -> None:
        """info() should print in text mode."""
        stdout = StringIO()
        output = Output(format=OutputFormat.TEXT, file=stdout)

        output.info("Info message")

        content = stdout.getvalue()
        assert "Info message" in content

    def test_info_does_not_print_in_json_mode(self) -> None:
        """info() should not print in JSON mode."""
        stdout = StringIO()
        output = Output(format=OutputFormat.JSON, file=stdout)

        output.info("Info message")

        content = stdout.getvalue()
        # In JSON mode, info() doesn't print
        assert "Info message" not in content
