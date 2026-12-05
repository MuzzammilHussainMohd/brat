"""Legacy drive command wrapper."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from pydantic import BaseModel

from ...core.safety import ActionLevel
from ..base import CommandOutcome, register_command

if TYPE_CHECKING:
    from ...core.context import RunContext


class DriveRequest(BaseModel):
    """Request for drive command."""

    profile: str
    address: str
    cmd: str | None = None
    payload: str | None = None
    send: list[str] | None = None
    timeout: float = 20.0
    wait: float = 2.0
    gap: float = 0.0
    op_timeout: float = 10.0
    session_log: str | None = None
    adapter: str | None = None


class DriveResult(BaseModel):
    """Result of drive command."""

    exchanges: list[dict[str, Any]]
    target: dict[str, Any]


class DriveCommand:
    """Connect to a real device and issue protocol commands [transmits]."""

    name = "drive"
    summary = "Connect to a real device and issue protocol commands"
    level = ActionLevel.MODIFY
    request_model = DriveRequest
    result_model = DriveResult

    async def run(self, req: DriveRequest, ctx: RunContext) -> CommandOutcome[DriveResult]:
        """Execute drive."""
        from argparse import Namespace

        from ...core.console import Console
        from ..drive import execute

        args = Namespace(
            profile=req.profile,
            address=req.address,
            cmd=req.cmd,
            payload=req.payload,
            send=req.send,
            timeout=req.timeout,
            wait=req.wait,
            gap=req.gap,
            op_timeout=req.op_timeout,
            session_log=req.session_log,
            confirm=True,
            adapter=req.adapter,
            output="json",
            no_color=True,
            yes=True,
            fail_at="high",
        )
        console = Console(force_color=False)

        report = await execute(args, console)

        return CommandOutcome(
            data=DriveResult(
                exchanges=report.data.get("exchanges", []),
                target=report.data.get("target", {}),
            ),
            findings=list(report.findings),
            status="ok",
        )


register_command(DriveCommand())
