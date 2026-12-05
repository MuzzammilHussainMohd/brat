"""Legacy impersonate command wrapper."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from pydantic import BaseModel

from ...core.safety import ActionLevel
from ..base import CommandOutcome, register_command

if TYPE_CHECKING:
    from ...core.context import RunContext


class ImpersonateRequest(BaseModel):
    """Request for impersonate command."""

    profile: str
    name: str | None = None
    duration: float | None = None
    payload: list[str] | None = None
    session_log: str | None = None
    adapter: str | None = None


class ImpersonateResult(BaseModel):
    """Result of impersonate command."""

    session: dict[str, Any]
    frames: list[dict[str, Any]]


class ImpersonateCommand:
    """Serve a profile as a rogue peripheral [transmits]."""

    name = "impersonate"
    summary = "Serve a profile as a rogue peripheral"
    level = ActionLevel.MODIFY
    request_model = ImpersonateRequest
    result_model = ImpersonateResult

    async def run(
        self, req: ImpersonateRequest, ctx: RunContext
    ) -> CommandOutcome[ImpersonateResult]:
        """Execute impersonate."""
        from argparse import Namespace

        from ...core.console import Console
        from ..impersonate import execute

        args = Namespace(
            profile=req.profile,
            name=req.name,
            duration=req.duration,
            payload=req.payload,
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
            data=ImpersonateResult(
                session=report.data.get("session", {}),
                frames=report.data.get("frames", []),
            ),
            findings=list(report.findings),
            status="ok",
        )


register_command(ImpersonateCommand())
