"""Legacy enumerate command wrapper.

Wraps the existing enumerate.execute() as a proper Command for the registry.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from pydantic import BaseModel

from ...core.safety import ActionLevel
from ..base import CommandOutcome, register_command

if TYPE_CHECKING:
    from ...core.context import RunContext


class EnumRequest(BaseModel):
    """Request for enum command."""

    address: str
    timeout: float = 20.0
    read_values: bool = False
    adapter: str | None = None


class EnumResult(BaseModel):
    """Result of enum command."""

    services: list[dict[str, Any]]
    target: dict[str, Any]


class EnumCommand:
    """Connect and dump the full GATT tree."""

    name = "enum"
    summary = "Connect and dump the full GATT tree"
    level = ActionLevel.OBSERVE
    request_model = EnumRequest
    result_model = EnumResult

    async def run(self, req: EnumRequest, ctx: RunContext) -> CommandOutcome[EnumResult]:
        """Execute GATT enumeration."""
        from argparse import Namespace

        from ...core.console import Console
        from ..enumerate import execute

        args = Namespace(
            address=req.address,
            timeout=req.timeout,
            read_values=req.read_values,
            adapter=req.adapter,
            output="json",
            no_color=True,
            yes=True,
            fail_at="high",
        )
        console = Console(force_color=False)

        report = await execute(args, console)

        return CommandOutcome(
            data=EnumResult(
                services=report.data.get("services", []),
                target=report.data.get("target", {}),
            ),
            findings=list(report.findings),
            status="ok",
        )


register_command(EnumCommand())
