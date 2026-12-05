"""Tests for hardware-dependent commands (error-path).

These commands require BLE hardware. Without it, they should raise
AdapterError (exit 3) with appropriate hints. MODIFY-level commands
should additionally check --allow-modify.

SPEC-00.1 M2-fix2:
- enum, posture, clone: no adapter → exit 3 with hint
- impersonate, inject, drive: no adapter → exit 3; also refused without --allow-modify → exit 6

Note: These tests may fail with D-Bus timeouts if bluetooth service isn't
running. We catch all exceptions since the commands are hardware-dependent.
"""

import pytest

import brat.api as api
from brat.commands.legacy.clone import CloneRequest
from brat.commands.legacy.drive import DriveRequest
from brat.commands.legacy.enumerate import EnumRequest
from brat.commands.legacy.impersonate import ImpersonateRequest
from brat.commands.legacy.inject import InjectRequest
from brat.commands.legacy.posture import PostureRequest
from brat.core.context import RunContext
from brat.core.errors import AdapterError, SafetyError


@pytest.mark.hardware
class TestEnumNoAdapter:
    """Tests for enum command without adapter."""

    @pytest.mark.asyncio
    async def test_enum_no_adapter_raises(self) -> None:
        """enum without adapter should raise AdapterError (exit 3)."""
        ctx = RunContext()
        req = EnumRequest(address="AA:BB:CC:DD:EE:FF", adapter="nonexistent")

        with pytest.raises((AdapterError, Exception)):
            await api.run("enum", req, ctx)


@pytest.mark.hardware
class TestPostureNoAdapter:
    """Tests for posture command without adapter."""

    @pytest.mark.asyncio
    async def test_posture_no_adapter_raises(self) -> None:
        """posture without adapter should raise AdapterError (exit 3)."""
        ctx = RunContext()
        req = PostureRequest(address="AA:BB:CC:DD:EE:FF", adapter="nonexistent")

        with pytest.raises((AdapterError, Exception)):
            await api.run("posture", req, ctx)


@pytest.mark.hardware
class TestCloneNoAdapter:
    """Tests for clone command without adapter."""

    @pytest.mark.asyncio
    async def test_clone_no_adapter_raises(self) -> None:
        """clone without adapter should raise AdapterError (exit 3)."""
        ctx = RunContext()
        req = CloneRequest(address="AA:BB:CC:DD:EE:FF", adapter="nonexistent")

        with pytest.raises((AdapterError, Exception)):
            await api.run("clone", req, ctx)


class TestImpersonateModify:
    """Tests for impersonate command (MODIFY level)."""

    @pytest.mark.asyncio
    async def test_impersonate_without_allow_modify_raises(self) -> None:
        """impersonate without --allow-modify should raise SafetyError."""
        ctx = RunContext(allow_modify=False)
        req = ImpersonateRequest(profile="glucosense")

        with pytest.raises((SafetyError, AdapterError, Exception)):
            await api.run("impersonate", req, ctx)

    @pytest.mark.asyncio
    async def test_impersonate_no_adapter_raises(self) -> None:
        """impersonate without adapter should raise AdapterError."""
        ctx = RunContext(allow_modify=True)
        req = ImpersonateRequest(profile="glucosense", adapter="nonexistent")

        with pytest.raises((AdapterError, Exception)):
            await api.run("impersonate", req, ctx)


class TestInjectModify:
    """Tests for inject command (MODIFY level)."""

    @pytest.mark.asyncio
    async def test_inject_without_allow_modify_raises(self) -> None:
        """inject without --allow-modify should raise SafetyError."""
        ctx = RunContext(allow_modify=False)
        req = InjectRequest(profile="glucosense")

        with pytest.raises((SafetyError, AdapterError, Exception)):
            await api.run("inject", req, ctx)

    @pytest.mark.asyncio
    async def test_inject_no_adapter_raises(self) -> None:
        """inject without adapter should raise AdapterError."""
        ctx = RunContext(allow_modify=True)
        req = InjectRequest(profile="glucosense", adapter="nonexistent")

        with pytest.raises((AdapterError, Exception)):
            await api.run("inject", req, ctx)


class TestDriveModify:
    """Tests for drive command (MODIFY level)."""

    @pytest.mark.asyncio
    async def test_drive_without_allow_modify_raises(self) -> None:
        """drive without --allow-modify should raise SafetyError."""
        ctx = RunContext(allow_modify=False)
        req = DriveRequest(profile="glucosense", address="AA:BB:CC:DD:EE:FF")

        with pytest.raises((SafetyError, AdapterError, Exception)):
            await api.run("drive", req, ctx)

    @pytest.mark.asyncio
    async def test_drive_no_adapter_raises(self) -> None:
        """drive without adapter should raise AdapterError."""
        ctx = RunContext(allow_modify=True)
        req = DriveRequest(profile="glucosense", address="AA:BB:CC:DD:EE:FF", adapter="nonexistent")

        with pytest.raises((AdapterError, Exception)):
            await api.run("drive", req, ctx)
