"""Test that all registered commands are available via CLI.

SPEC-00 §5.1: Adding a command must not require editing cli/app.py.
This test verifies that every command in list_commands() is callable.
"""

import subprocess

import pytest

import brat.api as api


@pytest.fixture(scope="module")
def all_commands():
    """Get all registered command names."""
    # Import commands to register them
    from brat.commands import legacy  # noqa: F401

    return api.list_commands()


def test_all_commands_registered(all_commands):
    """Verify commands are registered in the registry."""
    assert len(all_commands) >= 20, f"Expected at least 20 commands, got {len(all_commands)}"

    # Check specific commands are present
    expected = {
        "doctor",
        "scan",
        "enum",
        "posture",
        "clone",
        "impersonate",
        "inject",
        "drive",
        "score",
        "adapter.list",
        "adapter.show",
        "profiles.list",
        "profiles.show",
        "profiles.validate",
        "protocol.infer",
        "protocol.decode",
        "protocol.synth",
        "learn.evidence",
        "learn.score-evidence",
        "learn.run",
    }
    missing = expected - set(all_commands)
    assert not missing, f"Missing commands: {missing}"


@pytest.mark.parametrize(
    "cli_args",
    [
        ["doctor", "--help"],
        ["scan", "--help"],
        ["enum", "--help"],
        ["posture", "--help"],
        ["clone", "--help"],
        ["impersonate", "--help"],
        ["inject", "--help"],
        ["drive", "--help"],
        ["score", "--help"],
        ["adapter", "list", "--help"],
        ["adapter", "show", "--help"],
        ["profiles", "list", "--help"],
        ["profiles", "show", "--help"],
        ["profiles", "validate", "--help"],
        ["protocol", "infer", "--help"],
        ["protocol", "decode", "--help"],
        ["protocol", "synth", "--help"],
        ["learn", "evidence", "--help"],
        ["learn", "score-evidence", "--help"],
        ["learn", "run", "--help"],
    ],
)
def test_cli_command_help_works(cli_args):
    """Every registered command must respond to --help without error."""
    result = subprocess.run(
        ["uv", "run", "brat"] + cli_args,
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert result.returncode == 0, f"brat {' '.join(cli_args)} failed: {result.stderr}"
    assert "Usage:" in result.stdout or "usage:" in result.stdout.lower()
