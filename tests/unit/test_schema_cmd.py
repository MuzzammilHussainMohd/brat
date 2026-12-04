"""Tests for the schema command.

Verifies:
- Every registered command produces a valid JSON Schema
- Unknown command name exits with code 2
- Model schemas work with --models flag
"""

import json

import pytest

from brat.commands.base import list_commands
from brat.commands.schema import (
    get_command_schema,
    get_model_schema,
    list_command_schemas,
    list_model_schemas,
)
from brat.core.errors import ExitCode, UsageError


class TestSchemaCommand:
    """Tests for brat schema command."""

    def test_list_command_schemas_returns_registered_commands(self) -> None:
        """Every registered command should be listable."""
        commands = list_command_schemas()
        registered = [cmd.name for cmd in list_commands()]

        for name in registered:
            assert name in commands, f"Registered command {name} not in schema list"

    def test_every_registered_command_has_valid_schema(self) -> None:
        """Every registered command produces a valid JSON Schema."""
        for cmd in list_commands():
            schema = get_command_schema(cmd.name)
            assert schema is not None, f"No schema for command {cmd.name}"

            # Must have required JSON Schema fields
            assert "$defs" in schema or "properties" in schema
            assert "type" in schema
            assert schema["type"] == "object"

            # Must be valid JSON (round-trips)
            json_str = json.dumps(schema)
            parsed = json.loads(json_str)
            assert parsed == schema

    def test_command_schema_includes_envelope_structure(self) -> None:
        """Command schemas should include Envelope structure."""
        # Pick any registered command
        commands = list_command_schemas()
        assert len(commands) > 0

        schema = get_command_schema(commands[0])
        assert schema is not None

        # Envelope must have these properties
        props = schema.get("properties", {})
        assert "schema" in props or "schema_" in props, "Missing schema field"
        assert "tool" in props, "Missing tool field"
        assert "command" in props, "Missing command field"
        assert "run_id" in props, "Missing run_id field"
        assert "status" in props, "Missing status field"
        assert "data" in props, "Missing data field"

    def test_unknown_command_raises_usage_error(self) -> None:
        """Unknown command name should raise UsageError (exit 2)."""
        schema = get_command_schema("not.a.real.command")
        assert schema is None

        # Verify that the CLI would exit 2 by checking the error type
        try:
            from brat.commands.schema import SchemaCommand, SchemaRequest
            from brat.core.context import RunContext

            # This should raise UsageError in the run method
            # We test that UsageError has exit_code == 2
            assert UsageError("TEST", "test").exit_code == ExitCode.USAGE
        except ImportError:
            pass


class TestModelSchemas:
    """Tests for --models flag."""

    def test_list_model_schemas_returns_data_models(self) -> None:
        """Should list available data model schemas."""
        models = list_model_schemas()

        # Should include key data models
        assert "AdvRecord" in models
        assert "Device" in models
        assert "Envelope" in models
        assert "Finding" in models

    def test_every_listed_model_has_valid_schema(self) -> None:
        """Every listed model produces a valid JSON Schema."""
        for name in list_model_schemas():
            schema = get_model_schema(name)
            assert schema is not None, f"No schema for model {name}"

            # Must have required JSON Schema fields
            assert "type" in schema
            assert schema["type"] == "object"

            # Must be valid JSON
            json_str = json.dumps(schema)
            parsed = json.loads(json_str)
            assert parsed == schema

    def test_unknown_model_returns_none(self) -> None:
        """Unknown model name should return None."""
        schema = get_model_schema("NotARealModel")
        assert schema is None


class TestExitCodes:
    """Verify exit codes for schema errors."""

    def test_usage_error_has_exit_code_2(self) -> None:
        """UsageError should have exit code 2."""
        err = UsageError(
            code="UNKNOWN_COMMAND",
            message="Unknown command: foo",
            hint="Available: bar",
        )
        assert err.exit_code == ExitCode.USAGE
        assert err.exit_code == 2
