"""Legacy doctor command wrapper.

Wraps the existing doctor.execute() as a proper Command for the registry.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from pydantic import BaseModel

from ...core.safety import ActionLevel
from ..base import CommandOutcome, EmptyRequest, register_command

if TYPE_CHECKING:
    from ...core.context import RunContext


class DoctorResult(BaseModel):
    """Result of doctor command."""

    checks: list[dict[str, Any]]
    adapters: list[dict[str, Any]]
    verdict: str
    findings: list[dict[str, Any]]


class DoctorCommand:
    """Check adapter, BlueZ, and peripheral-mode readiness."""

    name = "doctor"
    summary = "Check adapter, BlueZ, and peripheral-mode readiness"
    level = ActionLevel.OBSERVE
    request_model = EmptyRequest
    result_model = DoctorResult

    async def run(self, req: EmptyRequest, ctx: RunContext) -> CommandOutcome[DoctorResult]:
        """Execute doctor check."""
        from argparse import Namespace

        from ...core.console import Console
        from ..doctor import execute

        args = Namespace(output="json", adapter=None, no_color=True, yes=True, fail_at="high")
        console = Console(force_color=False)

        report = await execute(args, console)

        return CommandOutcome(
            data=DoctorResult(
                checks=report.data.get("checks", []),
                adapters=report.data.get("adapters", []),
                verdict=report.data.get("verdict", ""),
                findings=[f.to_dict() for f in report.findings],
            ),
            findings=list(report.findings),
            status="ok" if report.data.get("verdict") == "ready" else "partial",
        )


register_command(DoctorCommand())
