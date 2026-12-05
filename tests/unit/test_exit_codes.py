"""Tests for exit codes per SPEC-00 §5.5.

Exit codes:
- 0: OK
- 1: INTERNAL (unexpected error/bug)
- 2: USAGE (bad flags/args)
- 3: ADAPTER (adapter/hardware problem)
- 4: PERMISSION (D-Bus policy, capabilities, USB)
- 5: TARGET (device not found, connection failed)
- 6: SAFETY (safety gate refused)
- 7: PARTIAL (some work succeeded)
- 130: INTERRUPTED (Ctrl-C)

Verifies that BratError subclasses map to correct exit codes.
"""

import pytest

from brat.core.errors import (
    ADAPTER_BLOCKED,
    ADAPTER_NOT_FOUND,
    ADAPTER_POWERED_OFF,
    BLUETOOTHD_DOWN,
    CONNECTION_FAILED,
    CONNECTION_TIMEOUT,
    INTERNAL_ERROR,
    MISSING_CAPABILITY,
    NO_ADAPTER,
    NO_PERMISSION,
    OUT_OF_SCOPE,
    REPLAY_DIVERGED,
    SAFETY_REFUSED,
    TARGET_NOT_FOUND,
    ZERO_PUBLIC_ADDRESS,
    AdapterError,
    BratError,
    ExitCode,
    PermissionError,
    ProtocolError,
    SafetyError,
    TargetError,
    UsageError,
)


class TestExitCodeEnum:
    """Tests for ExitCode enum values."""

    def test_ok_is_0(self) -> None:
        """OK should be 0."""
        assert ExitCode.OK == 0

    def test_internal_is_1(self) -> None:
        """INTERNAL should be 1."""
        assert ExitCode.INTERNAL == 1

    def test_usage_is_2(self) -> None:
        """USAGE should be 2."""
        assert ExitCode.USAGE == 2

    def test_adapter_is_3(self) -> None:
        """ADAPTER should be 3."""
        assert ExitCode.ADAPTER == 3

    def test_permission_is_4(self) -> None:
        """PERMISSION should be 4."""
        assert ExitCode.PERMISSION == 4

    def test_target_is_5(self) -> None:
        """TARGET should be 5."""
        assert ExitCode.TARGET == 5

    def test_safety_is_6(self) -> None:
        """SAFETY should be 6."""
        assert ExitCode.SAFETY == 6

    def test_partial_is_7(self) -> None:
        """PARTIAL should be 7."""
        assert ExitCode.PARTIAL == 7

    def test_interrupted_is_130(self) -> None:
        """INTERRUPTED should be 130."""
        assert ExitCode.INTERRUPTED == 130


class TestErrorClassExitCodes:
    """Tests for BratError subclass exit codes."""

    def test_usage_error_exit_2(self) -> None:
        """UsageError should have exit code 2."""
        err = UsageError("TEST", "test message")
        assert err.exit_code == ExitCode.USAGE
        assert err.exit_code == 2

    def test_adapter_error_exit_3(self) -> None:
        """AdapterError should have exit code 3."""
        err = AdapterError("TEST", "test message")
        assert err.exit_code == ExitCode.ADAPTER
        assert err.exit_code == 3

    def test_permission_error_exit_4(self) -> None:
        """PermissionError should have exit code 4."""
        err = PermissionError("TEST", "test message")
        assert err.exit_code == ExitCode.PERMISSION
        assert err.exit_code == 4

    def test_target_error_exit_5(self) -> None:
        """TargetError should have exit code 5."""
        err = TargetError("TEST", "test message")
        assert err.exit_code == ExitCode.TARGET
        assert err.exit_code == 5

    def test_safety_error_exit_6(self) -> None:
        """SafetyError should have exit code 6."""
        err = SafetyError("TEST", "test message")
        assert err.exit_code == ExitCode.SAFETY
        assert err.exit_code == 6

    def test_protocol_error_exit_2(self) -> None:
        """ProtocolError should have exit code 2 (usage)."""
        err = ProtocolError("TEST", "test message")
        assert err.exit_code == ExitCode.USAGE
        assert err.exit_code == 2

    def test_base_brat_error_exit_1(self) -> None:
        """Base BratError should have exit code 1 (internal)."""
        err = BratError("TEST", "test message")
        assert err.exit_code == ExitCode.INTERNAL
        assert err.exit_code == 1


class TestPredefinedErrors:
    """Tests for predefined error instances."""

    def test_no_adapter_exit_3(self) -> None:
        """NO_ADAPTER should exit 3."""
        assert NO_ADAPTER.exit_code == 3

    def test_bluetoothd_down_exit_3(self) -> None:
        """BLUETOOTHD_DOWN should exit 3."""
        assert BLUETOOTHD_DOWN.exit_code == 3

    def test_adapter_blocked_exit_3(self) -> None:
        """ADAPTER_BLOCKED should exit 3."""
        assert ADAPTER_BLOCKED.exit_code == 3

    def test_adapter_powered_off_exit_3(self) -> None:
        """ADAPTER_POWERED_OFF should exit 3."""
        assert ADAPTER_POWERED_OFF.exit_code == 3

    def test_zero_public_address_exit_3(self) -> None:
        """ZERO_PUBLIC_ADDRESS should exit 3."""
        assert ZERO_PUBLIC_ADDRESS.exit_code == 3

    def test_adapter_not_found_exit_3(self) -> None:
        """ADAPTER_NOT_FOUND should exit 3."""
        assert ADAPTER_NOT_FOUND.exit_code == 3

    def test_missing_capability_exit_3(self) -> None:
        """MISSING_CAPABILITY should exit 3."""
        assert MISSING_CAPABILITY.exit_code == 3

    def test_no_permission_exit_4(self) -> None:
        """NO_PERMISSION should exit 4."""
        assert NO_PERMISSION.exit_code == 4

    def test_target_not_found_exit_5(self) -> None:
        """TARGET_NOT_FOUND should exit 5."""
        assert TARGET_NOT_FOUND.exit_code == 5

    def test_connection_failed_exit_5(self) -> None:
        """CONNECTION_FAILED should exit 5."""
        assert CONNECTION_FAILED.exit_code == 5

    def test_connection_timeout_exit_5(self) -> None:
        """CONNECTION_TIMEOUT should exit 5."""
        assert CONNECTION_TIMEOUT.exit_code == 5

    def test_safety_refused_exit_6(self) -> None:
        """SAFETY_REFUSED should exit 6."""
        assert SAFETY_REFUSED.exit_code == 6

    def test_out_of_scope_exit_6(self) -> None:
        """OUT_OF_SCOPE should exit 6."""
        assert OUT_OF_SCOPE.exit_code == 6

    def test_replay_diverged_exit_5(self) -> None:
        """REPLAY_DIVERGED should exit 5 (target behaved differently)."""
        assert REPLAY_DIVERGED.exit_code == ExitCode.TARGET
        assert REPLAY_DIVERGED.exit_code == 5

    def test_internal_error_exit_1(self) -> None:
        """INTERNAL_ERROR should exit 1."""
        assert INTERNAL_ERROR.exit_code == 1


class TestErrorWithHint:
    """Tests for error hint functionality."""

    def test_with_hint_preserves_exit_code(self) -> None:
        """with_hint() should preserve the exit code."""
        err = NO_ADAPTER.with_hint("custom hint")
        assert err.exit_code == 3
        assert err.hint == "custom hint"

    def test_error_has_code_and_message(self) -> None:
        """Errors should have code and message."""
        err = UsageError("MY_CODE", "my message", hint="my hint")
        assert err.code == "MY_CODE"
        assert err.message == "my message"
        assert err.hint == "my hint"

    def test_error_string_includes_code(self) -> None:
        """str(error) should include the code."""
        err = UsageError("MY_CODE", "my message")
        assert "[MY_CODE]" in str(err)
        assert "my message" in str(err)
