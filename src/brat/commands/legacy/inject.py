"""Legacy inject command wrapper."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from pydantic import BaseModel

from ...core.safety import ActionLevel
from ..base import CommandOutcome, register_command

if TYPE_CHECKING:
    from ...core.context import RunContext


class InjectRequest(BaseModel):
    """Request for inject command."""

    profile: str
    name: str | None = None
    on_cmd: str | None = None
    push: bool = False
    inject: str | None = None
    inject_raw: str | None = None
    as_cmd: str | None = None
    direction: str | None = None
    delay: float = 0.2
    repeat: int = 1
    interval: float = 1.0
    duration: float | None = None
    payload: list[str] | None = None
    session_log: str | None = None
    adapter: str | None = None


class InjectResult(BaseModel):
    """Result of inject command."""

    session: dict[str, Any]
    injections: list[dict[str, Any]]


class InjectCommand:
    """Serve a profile and feed the client fabricated data [transmits]."""

    name = "inject"
    summary = "Serve a profile and feed the client fabricated data"
    level = ActionLevel.MODIFY
    request_model = InjectRequest
    result_model = InjectResult

    async def run(self, req: InjectRequest, ctx: RunContext) -> CommandOutcome[InjectResult]:
        """Execute inject."""
        from argparse import Namespace

        from ...core.console import Console
        from ..inject import execute

        args = Namespace(
            profile=req.profile,
            name=req.name,
            on_cmd=req.on_cmd,
            push=req.push,
            inject=req.inject,
            inject_raw=req.inject_raw,
            as_cmd=req.as_cmd,
            direction=req.direction,
            delay=req.delay,
            repeat=req.repeat,
            interval=req.interval,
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
            data=InjectResult(
                session=report.data.get("session", {}),
                injections=report.data.get("injections", []),
            ),
            findings=list(report.findings),
            status="ok",
        )


register_command(InjectCommand())
