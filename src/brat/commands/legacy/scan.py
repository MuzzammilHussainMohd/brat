"""Legacy scan command wrapper.

Wraps the existing scan.execute() as a proper Command for the registry.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from pydantic import BaseModel

from ...core.safety import ActionLevel
from ..base import CommandOutcome, register_command

if TYPE_CHECKING:
    from ...core.context import RunContext


class ScanRequest(BaseModel):
    """Request for scan command."""

    timeout: float = 8.0
    name: str | None = None
    address: str | None = None
    min_rssi: int | None = None
    no_profiles: bool = False
    adapter: str | None = None


class ScanResult(BaseModel):
    """Result of scan command."""

    devices: list[dict[str, Any]]
    count: int
    findings: list[dict[str, Any]]


class ScanCommand:
    """Passive discovery with profile fingerprinting."""

    name = "scan"
    summary = "Passive discovery with profile fingerprinting"
    level = ActionLevel.OBSERVE
    request_model = ScanRequest
    result_model = ScanResult

    async def run(self, req: ScanRequest, ctx: RunContext) -> CommandOutcome[ScanResult]:
        """Execute scan."""
        from argparse import Namespace

        from ...core.console import Console
        from ..scan import execute

        args = Namespace(
            timeout=req.timeout,
            name=req.name,
            address=req.address,
            min_rssi=req.min_rssi,
            no_profiles=req.no_profiles,
            adapter=req.adapter,
            output="json",
            no_color=True,
            yes=True,
            fail_at="high",
        )
        console = Console(force_color=False)

        report = await execute(args, console)

        return CommandOutcome(
            data=ScanResult(
                devices=report.data.get("devices", []),
                count=len(report.data.get("devices", [])),
                findings=[f.to_dict() for f in report.findings],
            ),
            findings=list(report.findings),
            status="ok",
        )


register_command(ScanCommand())
