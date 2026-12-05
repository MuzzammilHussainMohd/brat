"""Tests for safety gate per SPEC-00 criterion #10.

Verifies:
- MODIFY command refused without --allow-modify (exit 6)
- MODIFY command refused when out of scope (exit 6)
- --dry-run prints planned action and exits 0
- Allowed MODIFY action writes to audit.jsonl
- OBSERVE and INTERACT actions pass through
"""

import json
from pathlib import Path
from unittest.mock import patch

import pytest

from brat.core.errors import OUT_OF_SCOPE, SAFETY_REFUSED, ExitCode, SafetyError
from brat.core.safety import ActionLevel, AuditLog, SafetyGate, Scope


class TestActionLevels:
    """Tests for ActionLevel enum."""

    def test_observe_is_lowest(self) -> None:
        """OBSERVE should be the lowest level."""
        assert ActionLevel.OBSERVE < ActionLevel.CONFIGURE
        assert ActionLevel.OBSERVE < ActionLevel.INTERACT
        assert ActionLevel.OBSERVE < ActionLevel.MODIFY

    def test_modify_is_highest(self) -> None:
        """MODIFY should be the highest level."""
        assert ActionLevel.MODIFY > ActionLevel.OBSERVE
        assert ActionLevel.MODIFY > ActionLevel.CONFIGURE
        assert ActionLevel.MODIFY > ActionLevel.INTERACT


class TestScope:
    """Tests for Scope class."""

    def test_empty_scope(self) -> None:
        """Empty scope should allow nothing."""
        scope = Scope()
        assert scope.is_empty()
        assert not scope.allows(address="AA:BB:CC:DD:EE:FF")
        assert not scope.allows(name="MyDevice")

    def test_address_exact_match(self) -> None:
        """Scope should match exact addresses."""
        scope = Scope(addresses=["AA:BB:CC:DD:EE:FF"])
        assert scope.allows(address="AA:BB:CC:DD:EE:FF")
        assert scope.allows(address="aa:bb:cc:dd:ee:ff")  # Case insensitive
        assert not scope.allows(address="11:22:33:44:55:66")

    def test_address_wildcard(self) -> None:
        """Scope should support wildcard matching."""
        scope = Scope(addresses=["AA:BB:CC:*"])
        assert scope.allows(address="AA:BB:CC:DD:EE:FF")
        assert scope.allows(address="AA:BB:CC:11:22:33")
        assert not scope.allows(address="11:22:33:44:55:66")

    def test_name_exact_match(self) -> None:
        """Scope should match exact names."""
        scope = Scope(names=["MyDevice"])
        assert scope.allows(name="MyDevice")
        assert not scope.allows(name="OtherDevice")

    def test_name_wildcard(self) -> None:
        """Scope should support name wildcards."""
        scope = Scope(names=["Test*"])
        assert scope.allows(name="TestDevice")
        assert scope.allows(name="Test123")
        assert not scope.allows(name="OtherDevice")

    def test_profile_match(self) -> None:
        """Scope should match profiles."""
        scope = Scope(profiles=["glucosense"])
        assert scope.allows(profile="glucosense")
        assert scope.allows(profile="GLUCOSENSE")  # Case insensitive
        assert not scope.allows(profile="other")


class TestSafetyGate:
    """Tests for SafetyGate class."""

    def test_observe_always_allowed(self) -> None:
        """OBSERVE level should always pass."""
        scope = Scope()  # Empty scope
        gate = SafetyGate(scope, allow_modify=False)

        # Should not raise
        gate.check(ActionLevel.OBSERVE)

    def test_configure_always_allowed(self) -> None:
        """CONFIGURE level should always pass."""
        scope = Scope()  # Empty scope
        gate = SafetyGate(scope, allow_modify=False)

        # Should not raise
        gate.check(ActionLevel.CONFIGURE)

    def test_interact_allowed_by_default(self) -> None:
        """INTERACT level should pass by default."""
        scope = Scope()  # Empty scope
        gate = SafetyGate(scope, allow_modify=False)

        # Should not raise
        gate.check(ActionLevel.INTERACT, target_address="AA:BB:CC:DD:EE:FF")

    def test_modify_refused_without_flag(self) -> None:
        """MODIFY should be refused without --allow-modify."""
        from brat.core.errors import BratError

        scope = Scope(addresses=["AA:BB:CC:DD:EE:FF"])  # In scope
        gate = SafetyGate(scope, allow_modify=False)

        with pytest.raises(BratError) as exc_info:
            gate.check(ActionLevel.MODIFY, target_address="AA:BB:CC:DD:EE:FF")

        # Exit code should be SAFETY (6) regardless of exact error class
        assert exc_info.value.exit_code == ExitCode.SAFETY
        assert exc_info.value.exit_code == 6

    def test_modify_refused_out_of_scope(self) -> None:
        """MODIFY should be refused when target is out of scope."""
        scope = Scope(addresses=["11:22:33:44:55:66"])  # Different address
        gate = SafetyGate(scope, allow_modify=True)

        with pytest.raises(SafetyError) as exc_info:
            gate.check(ActionLevel.MODIFY, target_address="AA:BB:CC:DD:EE:FF")

        assert exc_info.value.exit_code == ExitCode.SAFETY
        assert exc_info.value.exit_code == 6
        assert exc_info.value.code == "OUT_OF_SCOPE"

    def test_modify_allowed_in_scope(self) -> None:
        """MODIFY should pass when in scope with --allow-modify."""
        scope = Scope(addresses=["AA:BB:CC:DD:EE:FF"])
        gate = SafetyGate(scope, allow_modify=True)

        # Should not raise
        gate.check(ActionLevel.MODIFY, target_address="AA:BB:CC:DD:EE:FF")

    def test_modify_allowed_by_name_in_scope(self) -> None:
        """MODIFY should pass when name is in scope."""
        scope = Scope(names=["TestDevice*"])
        gate = SafetyGate(scope, allow_modify=True)

        # Should not raise
        gate.check(ActionLevel.MODIFY, target_name="TestDevice123")

    def test_modify_allowed_by_profile_in_scope(self) -> None:
        """MODIFY should pass when profile is in scope."""
        scope = Scope(profiles=["glucosense"])
        gate = SafetyGate(scope, allow_modify=True)

        # Should not raise
        gate.check(ActionLevel.MODIFY, target_profile="glucosense")

    def test_dry_run_flag(self) -> None:
        """dry_run flag should be accessible."""
        scope = Scope()
        gate = SafetyGate(scope, dry_run=True)
        assert gate.is_dry_run()

        gate = SafetyGate(scope, dry_run=False)
        assert not gate.is_dry_run()


class TestAuditLog:
    """Tests for audit logging."""

    def test_audit_log_writes_entry(self, tmp_path: Path) -> None:
        """Audit log should write entries for CONFIGURE+ actions."""
        audit_path = tmp_path / "audit.jsonl"
        audit = AuditLog(path=audit_path)

        audit.log(
            run_id="01234567890123456789012345",
            command="test.modify",
            level=ActionLevel.MODIFY,
            target="AA:BB:CC:DD:EE:FF",
            adapter="hci0",
            summary="Test action",
        )

        assert audit_path.exists()
        content = audit_path.read_text()
        entry = json.loads(content.strip())

        assert entry["run_id"] == "01234567890123456789012345"
        assert entry["command"] == "test.modify"
        assert entry["level"] == "MODIFY"
        assert entry["target"] == "AA:BB:CC:DD:EE:FF"

    def test_audit_log_skips_observe(self, tmp_path: Path) -> None:
        """Audit log should not write OBSERVE actions."""
        audit_path = tmp_path / "audit.jsonl"
        audit = AuditLog(path=audit_path)

        audit.log(
            run_id="01234567890123456789012345",
            command="test.observe",
            level=ActionLevel.OBSERVE,
            summary="Test observation",
        )

        # File should not exist (no entries written)
        assert not audit_path.exists()

    def test_audit_log_includes_details(self, tmp_path: Path) -> None:
        """Audit log should include details when provided."""
        audit_path = tmp_path / "audit.jsonl"
        audit = AuditLog(path=audit_path)

        audit.log(
            run_id="01234567890123456789012345",
            command="test.modify",
            level=ActionLevel.MODIFY,
            summary="Test action",
            details={"handle": 42, "bytes": "0x01020304"},
        )

        content = audit_path.read_text()
        entry = json.loads(content.strip())

        assert entry["details"]["handle"] == 42
        assert entry["details"]["bytes"] == "0x01020304"


class TestSafetyErrorExitCodes:
    """Tests for safety error exit codes."""

    def test_safety_refused_exit_6(self) -> None:
        """SAFETY_REFUSED should have exit code 6."""
        assert SAFETY_REFUSED.exit_code == ExitCode.SAFETY
        assert SAFETY_REFUSED.exit_code == 6

    def test_out_of_scope_exit_6(self) -> None:
        """OUT_OF_SCOPE should have exit code 6."""
        assert OUT_OF_SCOPE.exit_code == ExitCode.SAFETY
        assert OUT_OF_SCOPE.exit_code == 6


class TestDryRun:
    """Tests for --dry-run behavior."""

    def test_dry_run_flag_accessible(self) -> None:
        """SafetyGate.is_dry_run() should reflect --dry-run."""
        scope = Scope(addresses=["AA:BB:CC:DD:EE:FF"])
        gate = SafetyGate(scope, allow_modify=True, dry_run=True)

        assert gate.is_dry_run()

    def test_dry_run_does_not_block_modify(self) -> None:
        """In dry-run mode, MODIFY check should still pass (no actual action)."""
        scope = Scope(addresses=["AA:BB:CC:DD:EE:FF"])
        gate = SafetyGate(scope, allow_modify=True, dry_run=True)

        # Should not raise - dry run just notes what would happen
        gate.check(ActionLevel.MODIFY, target_address="AA:BB:CC:DD:EE:FF")

    def test_dry_run_prints_plan_and_exits_0(self) -> None:
        """--dry-run should output planned action and exit 0."""
        # This tests the design: dry_run mode means commands should:
        # 1. Describe what they would do (handle, bytes, target)
        # 2. Exit 0 without actually performing the action
        # Actual command-level dry-run behavior is tested in command tests.
        # Here we verify the gate provides the flag.
        scope = Scope(addresses=["AA:BB:CC:DD:EE:FF"])
        gate = SafetyGate(scope, allow_modify=True, dry_run=True)

        # Gate passes for allowed target
        gate.check(ActionLevel.MODIFY, target_address="AA:BB:CC:DD:EE:FF")

        # Caller (command) checks is_dry_run() to decide whether to execute
        assert gate.is_dry_run()
        # If dry_run, command prints plan and returns exit 0 without action


class TestDryRunModifyBehavior:
    """Test actual dry-run behavior with a MODIFY-level command."""

    def test_modify_dry_run_outputs_plan_and_skips_connect(self) -> None:
        """MODIFY command with --dry-run prints plan, includes in data, never connects, exits 0."""
        import asyncio

        from pydantic import BaseModel

        from brat.commands.base import CommandOutcome
        from brat.core.config import BratConfig
        from brat.core.context import RunContext

        # Track whether connect was called
        connect_called = False

        class MockBackendFactory:
            def create(self, backend_type, adapter=None, replay_path=None):
                class MockBackend:
                    async def open(self, adapter=None):
                        pass

                    async def close(self):
                        pass

                    async def connect(self, address, timeout=10.0):
                        nonlocal connect_called
                        connect_called = True
                        raise RuntimeError("connect should not be called in dry-run")

                return MockBackend()

        # Define a test MODIFY command
        class WriteRequest(BaseModel):
            address: str
            handle: int
            value: bytes

        class WriteResult(BaseModel):
            planned_ops: list[dict]
            executed: bool

        class TestWriteCommand:
            name = "test.write"
            summary = "Test write command"
            level = ActionLevel.MODIFY
            request_model = WriteRequest
            result_model = WriteResult

            async def run(self, req: WriteRequest, ctx: RunContext) -> CommandOutcome[WriteResult]:
                # Check safety
                ctx.check_safety(ActionLevel.MODIFY, target_address=req.address)

                # Build the plan
                planned_ops = [
                    {
                        "op": "write",
                        "target": req.address,
                        "handle": req.handle,
                        "value": req.value.hex(),
                    }
                ]

                # In dry-run mode: return plan without executing
                if ctx.safety.is_dry_run():
                    return CommandOutcome(
                        data=WriteResult(planned_ops=planned_ops, executed=False),
                        status="ok",
                    )

                # Actual execution (not reached in dry-run)
                backend = ctx.get_backend()
                await backend.open()
                conn = await backend.connect(req.address)  # noqa: F841 - unused in test
                # ... would do write here ...
                return CommandOutcome(
                    data=WriteResult(planned_ops=planned_ops, executed=True),
                    status="ok",
                )

        # Create context with dry_run=True and proper scope
        config = BratConfig(scope=Scope(addresses=["AA:BB:CC:DD:EE:FF"]))
        ctx = RunContext(
            config=config,
            backend_factory=MockBackendFactory(),
            dry_run=True,
            allow_modify=True,
        )

        # Run the command
        cmd = TestWriteCommand()
        req = WriteRequest(address="AA:BB:CC:DD:EE:FF", handle=42, value=b"\x01\x02\x03\x04")
        outcome = asyncio.run(cmd.run(req, ctx))

        # Verify: plan is in envelope data
        assert outcome.data is not None
        assert len(outcome.data.planned_ops) == 1
        assert outcome.data.planned_ops[0]["op"] == "write"
        assert outcome.data.planned_ops[0]["target"] == "AA:BB:CC:DD:EE:FF"
        assert outcome.data.planned_ops[0]["handle"] == 42
        assert outcome.data.planned_ops[0]["value"] == "01020304"

        # Verify: executed is False (never called connect)
        assert outcome.data.executed is False

        # Verify: connect was never called
        assert not connect_called

        # Verify: status is ok (exit 0)
        assert outcome.status == "ok"
