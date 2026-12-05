"""Legacy posture command wrapper.

Wraps the existing posture.execute() as a proper Command for the registry.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from pydantic import BaseModel

from ...core.safety import ActionLevel
from ..base import CommandOutcome, register_command

if TYPE_CHECKING:
    from ...core.context import RunContext


class PostureRequest(BaseModel):
    """Request for posture command."""

    address: str
    timeout: float = 20.0
    profile: str | None = None
    probe_writes: bool = False
    probe_unknown_writes: bool = False
    check_pairing: bool = False
    adapter: str | None = None


class PostureResult(BaseModel):
    """Result of posture command."""

    target: dict[str, Any]
    findings: list[dict[str, Any]]
    verdict: str


class PostureCommand:
    """Security posture check - does it demand authentication?"""

    name = "posture"
    summary = "Security posture check"
    level = ActionLevel.OBSERVE
    request_model = PostureRequest
    result_model = PostureResult

    async def run(self, req: PostureRequest, ctx: RunContext) -> CommandOutcome[PostureResult]:
        """Execute posture check."""
        from argparse import Namespace

        from ...core.console import Console
        from ..posture import execute

        args = Namespace(
            address=req.address,
            timeout=req.timeout,
            profile=req.profile,
            probe_writes=req.probe_writes,
            probe_unknown_writes=req.probe_unknown_writes,
            check_pairing=req.check_pairing,
            adapter=req.adapter,
            output="json",
            no_color=True,
            yes=True,
            fail_at="high",
        )
        console = Console(force_color=False)

        report = await execute(args, console)

        return CommandOutcome(
            data=PostureResult(
                target=report.data.get("target", {}),
                findings=[f.to_dict() for f in report.findings],
                verdict=report.data.get("verdict", ""),
            ),
            findings=list(report.findings),
            status="ok",
        )


register_command(PostureCommand())
