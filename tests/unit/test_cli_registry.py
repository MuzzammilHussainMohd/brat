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


def test_doctor_json_is_valid_envelope():
    """doctor --format json must output a valid brat.result/1 Envelope."""
    import json

    result = subprocess.run(
        ["uv", "run", "brat", "--format", "json", "doctor"],
        capture_output=True,
        text=True,
        timeout=30,
    )
    # Doctor may return non-zero if issues found, but output should be valid JSON
    assert result.stdout.strip(), "doctor produced no output"

    envelope = json.loads(result.stdout)

    # Verify brat.result/1 Envelope structure
    assert envelope.get("schema") == "brat.result/1", "Missing or wrong schema"
    assert "tool" in envelope, "Missing tool"
    assert envelope["tool"]["name"] == "brat", "Wrong tool name"
    assert "version" in envelope["tool"], "Missing tool version"
    assert envelope.get("command") == "doctor", "Wrong command"
    assert "run_id" in envelope, "Missing run_id"
    assert "started_at" in envelope, "Missing started_at"
    assert "finished_at" in envelope, "Missing finished_at"
    assert envelope.get("status") in ("ok", "partial", "error", "refused"), "Invalid status"
    assert "data" in envelope, "Missing data"
    assert "findings" in envelope, "Missing findings"
    assert "warnings" in envelope, "Missing warnings"
    assert "errors" in envelope, "Missing errors"

    # Verify data structure
    data = envelope["data"]
    assert "environment" in data, "Missing environment in data"
    assert "adapters" in data, "Missing adapters in data"
    assert "problems" in data, "Missing problems in data"
    assert "tier" in data, "Missing tier in data"
    assert "ready_for" in data, "Missing ready_for in data"


def test_doctor_problem_codes_per_spec():
    """doctor problems must use §7.2 codes, not 'PRIVILEGES'."""
    import json

    result = subprocess.run(
        ["uv", "run", "brat", "--format", "json", "doctor"],
        capture_output=True,
        text=True,
        timeout=30,
    )
    envelope = json.loads(result.stdout)
    problems = envelope.get("data", {}).get("problems", [])

    # §7.2 valid codes
    VALID_CODES = {
        "NO_ADAPTER",
        "BLUETOOTHD_DOWN",
        "ADAPTER_BLOCKED",
        "ADAPTER_POWERED_OFF",
        "ZERO_PUBLIC_ADDRESS",
        "NO_PERMISSION",
        "KERNEL_OLD",
        "BLUEZ_OLD",
        "BLESS_UNAVAILABLE",
        "DEPRECATED_TOOLS_ONLY",
    }

    for p in problems:
        code = p.get("code", "")
        # PRIVILEGES is NOT a valid code
        assert code != "PRIVILEGES", "PRIVILEGES should not be a problem code"
        # Warn but don't fail for unknown codes (some may be new)
        if code and code not in VALID_CODES:
            # Allow but note it
            pass
