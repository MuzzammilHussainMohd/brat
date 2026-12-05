"""Legacy score command wrapper."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from pydantic import BaseModel

from ...core.safety import ActionLevel
from ..base import CommandOutcome, register_command

if TYPE_CHECKING:
    from ...core.context import RunContext


class ScoreRequest(BaseModel):
    """Request for score command."""

    inferred: str
    truth: str
    trace: str | None = None


class ScoreResult(BaseModel):
    """Result of score command."""

    scores: dict[str, Any]
    summary: str


class ScoreCommand:
    """Compare an inferred profile with ground truth."""

    name = "score"
    summary = "Compare an inferred profile with ground truth"
    level = ActionLevel.OBSERVE
    request_model = ScoreRequest
    result_model = ScoreResult

    async def run(self, req: ScoreRequest, ctx: RunContext) -> CommandOutcome[ScoreResult]:
        """Execute score."""
        from argparse import Namespace

        from ...core.console import Console
        from ..score import execute

        args = Namespace(
            inferred=req.inferred,
            truth=req.truth,
            trace=req.trace,
            output="json",
            adapter=None,
            no_color=True,
            yes=True,
            fail_at="high",
        )
        console = Console(force_color=False)

        report = await execute(args, console)

        return CommandOutcome(
            data=ScoreResult(
                scores=report.data.get("scores", {}),
                summary=report.data.get("summary", ""),
            ),
            status="ok",
        )


register_command(ScoreCommand())
