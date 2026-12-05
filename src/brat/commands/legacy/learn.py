"""Legacy learn command wrappers."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from pydantic import BaseModel

from ...core.errors import AdapterError
from ...core.safety import ActionLevel
from ..base import CommandOutcome, register_command

if TYPE_CHECKING:
    from ...core.context import RunContext


def _require_learn_deps() -> None:
    """Ensure learn dependencies are installed."""
    try:
        import androguard  # noqa: F401
    except ImportError:
        raise AdapterError(
            code="LEARN_DEPS_MISSING",
            message="Learn dependencies not installed",
            hint="uv sync --extra learn",
        ) from None


class LearnEvidenceRequest(BaseModel):
    """Request for learn.evidence command."""

    apk: str
    out_dir: str
    jadx: str | None = None
    cache: str = "~/.cache/brat/jadx"
    max_chars: int = 40_000
    uuid: list[str] | None = None


class LearnEvidenceResult(BaseModel):
    """Result of learn.evidence command."""

    bundles: list[dict[str, Any]]
    out_dir: str


class LearnEvidenceCommand:
    """Extract per-characteristic evidence bundles from an APK."""

    name = "learn.evidence"
    summary = "Extract per-characteristic evidence bundles from an APK"
    level = ActionLevel.OBSERVE
    request_model = LearnEvidenceRequest
    result_model = LearnEvidenceResult

    async def run(
        self, req: LearnEvidenceRequest, ctx: RunContext
    ) -> CommandOutcome[LearnEvidenceResult]:
        """Execute learn evidence."""
        _require_learn_deps()

        from argparse import Namespace

        from ...core.console import Console
        from ..learn import execute

        args = Namespace(
            learn_action="evidence",
            apk=req.apk,
            out_dir=req.out_dir,
            jadx=req.jadx,
            cache=req.cache,
            max_chars=req.max_chars,
            uuid=req.uuid,
            output="json",
            adapter=None,
            no_color=True,
            yes=True,
            fail_at="high",
        )
        console = Console(force_color=False)

        report = await execute(args, console)

        return CommandOutcome(
            data=LearnEvidenceResult(
                bundles=report.data.get("bundles", []),
                out_dir=report.data.get("out_dir", req.out_dir),
            ),
            status="ok",
        )


class LearnScoreEvidenceRequest(BaseModel):
    """Request for learn.score-evidence command."""

    evidence_dir: str
    truth: str
    mapping: str | None = None


class LearnScoreEvidenceResult(BaseModel):
    """Result of learn.score-evidence command."""

    scores: dict[str, Any]


class LearnScoreEvidenceCommand:
    """Score evidence bundles against ground truth."""

    name = "learn.score-evidence"
    summary = "Score evidence bundles against ground truth"
    level = ActionLevel.OBSERVE
    request_model = LearnScoreEvidenceRequest
    result_model = LearnScoreEvidenceResult

    async def run(
        self, req: LearnScoreEvidenceRequest, ctx: RunContext
    ) -> CommandOutcome[LearnScoreEvidenceResult]:
        """Execute learn score-evidence."""
        _require_learn_deps()

        from argparse import Namespace

        from ...core.console import Console
        from ..learn import execute

        args = Namespace(
            learn_action="score-evidence",
            evidence_dir=req.evidence_dir,
            truth=req.truth,
            mapping=req.mapping,
            output="json",
            adapter=None,
            no_color=True,
            yes=True,
            fail_at="high",
        )
        console = Console(force_color=False)

        report = await execute(args, console)

        return CommandOutcome(
            data=LearnScoreEvidenceResult(
                scores=report.data.get("scores", {}),
            ),
            status="ok",
        )


class LearnRunRequest(BaseModel):
    """Request for learn.run command."""

    slug: str
    out_dir: str = "runs"
    evidence: str | None = None
    trace: str | None = None
    profile: str | None = None
    llm: str | None = None
    exchange: str | None = None
    model: str | None = None
    truth: str | None = None
    max_iterations: int = 3
    run_index: int = 0
    cache: str = "~/.cache/brat/llm"
    no_cache: bool = False
    no_static: bool = False
    no_traffic: bool = False
    no_verify: bool = False


class LearnRunResult(BaseModel):
    """Result of learn.run command."""

    profile: dict[str, Any] | None
    run_dir: str


class LearnRunCommand:
    """Infer and verify a protocol from evidence and traffic."""

    name = "learn.run"
    summary = "Infer and verify a protocol from evidence and traffic"
    level = ActionLevel.OBSERVE
    request_model = LearnRunRequest
    result_model = LearnRunResult

    async def run(self, req: LearnRunRequest, ctx: RunContext) -> CommandOutcome[LearnRunResult]:
        """Execute learn run."""
        from argparse import Namespace

        from ...core.console import Console
        from ..learn import execute

        args = Namespace(
            learn_action="run",
            slug=req.slug,
            out_dir=req.out_dir,
            evidence=req.evidence,
            trace=req.trace,
            profile=req.profile,
            llm=req.llm,
            exchange=req.exchange,
            model=req.model,
            truth=req.truth,
            max_iterations=req.max_iterations,
            run_index=req.run_index,
            cache=req.cache,
            no_cache=req.no_cache,
            no_static=req.no_static,
            no_traffic=req.no_traffic,
            no_verify=req.no_verify,
            output="json",
            adapter=None,
            no_color=True,
            yes=True,
            fail_at="high",
        )
        console = Console(force_color=False)

        report = await execute(args, console)

        return CommandOutcome(
            data=LearnRunResult(
                profile=report.data.get("profile"),
                run_dir=report.data.get("run_dir", ""),
            ),
            status="ok",
        )


register_command(LearnEvidenceCommand())
register_command(LearnScoreEvidenceCommand())
register_command(LearnRunCommand())
