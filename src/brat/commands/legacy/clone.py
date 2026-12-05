"""Legacy clone command wrapper."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from pydantic import BaseModel

from ...core.safety import ActionLevel
from ..base import CommandOutcome, register_command

if TYPE_CHECKING:
    from ...core.context import RunContext


class CloneRequest(BaseModel):
    """Request for clone command."""

    address: str
    timeout: float = 20.0
    output_file: str | None = None
    slug: str | None = None
    name: str | None = None
    vendor: str | None = None
    no_values: bool = False
    no_protocol_stub: bool = False
    protocol_from: str | None = None
    adapter: str | None = None


class CloneResult(BaseModel):
    """Result of clone command."""

    profile_path: str | None
    target: dict[str, Any]


class CloneCommand:
    """Capture a device into a reusable YAML profile."""

    name = "clone"
    summary = "Capture a device into a reusable YAML profile"
    level = ActionLevel.OBSERVE
    request_model = CloneRequest
    result_model = CloneResult

    async def run(self, req: CloneRequest, ctx: RunContext) -> CommandOutcome[CloneResult]:
        """Execute clone."""
        from argparse import Namespace

        from ...core.console import Console
        from ..clone import execute

        args = Namespace(
            address=req.address,
            timeout=req.timeout,
            output_file=req.output_file,
            slug=req.slug,
            name=req.name,
            vendor=req.vendor,
            no_values=req.no_values,
            no_protocol_stub=req.no_protocol_stub,
            protocol_from=req.protocol_from,
            adapter=req.adapter,
            output="json",
            no_color=True,
            yes=True,
            fail_at="high",
        )
        console = Console(force_color=False)

        report = await execute(args, console)

        return CommandOutcome(
            data=CloneResult(
                profile_path=report.data.get("profile_path"),
                target=report.data.get("target", {}),
            ),
            findings=list(report.findings),
            status="ok",
        )


register_command(CloneCommand())
