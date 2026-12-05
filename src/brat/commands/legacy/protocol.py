"""Legacy protocol command wrappers."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from pydantic import BaseModel

from ...core.safety import ActionLevel
from ..base import CommandOutcome, register_command

if TYPE_CHECKING:
    from ...core.context import RunContext


class ProtocolInferRequest(BaseModel):
    """Request for protocol.infer command."""

    session_log: str
    name: str = "inferred"
    min_frames: int = 3
    include_tx: bool = False


class ProtocolInferResult(BaseModel):
    """Result of protocol.infer command."""

    protocol: dict[str, Any]


class ProtocolInferCommand:
    """Guess a frame layout from a session log."""

    name = "protocol.infer"
    summary = "Guess a frame layout from a session log"
    level = ActionLevel.OBSERVE
    request_model = ProtocolInferRequest
    result_model = ProtocolInferResult

    async def run(
        self, req: ProtocolInferRequest, ctx: RunContext
    ) -> CommandOutcome[ProtocolInferResult]:
        """Execute protocol infer."""
        from argparse import Namespace

        from ...core.console import Console
        from ..protocol import execute

        args = Namespace(
            protocol_action="infer",
            session_log=req.session_log,
            name=req.name,
            min_frames=req.min_frames,
            include_tx=req.include_tx,
            output="json",
            adapter=None,
            no_color=True,
            yes=True,
            fail_at="high",
        )
        console = Console(force_color=False)

        report = await execute(args, console)

        return CommandOutcome(
            data=ProtocolInferResult(
                protocol=report.data.get("protocol", {}),
            ),
            status="ok",
        )


class ProtocolDecodeRequest(BaseModel):
    """Request for protocol.decode command."""

    profile: str
    session_log: str | None = None
    hex_frames: list[str] | None = None
    include_tx: bool = False


class ProtocolDecodeResult(BaseModel):
    """Result of protocol.decode command."""

    frames: list[dict[str, Any]]


class ProtocolDecodeCommand:
    """Decode frames against a profile's protocol block."""

    name = "protocol.decode"
    summary = "Decode frames against a profile's protocol block"
    level = ActionLevel.OBSERVE
    request_model = ProtocolDecodeRequest
    result_model = ProtocolDecodeResult

    async def run(
        self, req: ProtocolDecodeRequest, ctx: RunContext
    ) -> CommandOutcome[ProtocolDecodeResult]:
        """Execute protocol decode."""
        from argparse import Namespace

        from ...core.console import Console
        from ..protocol import execute

        args = Namespace(
            protocol_action="decode",
            profile=req.profile,
            session_log=req.session_log,
            hex=req.hex_frames or [],
            include_tx=req.include_tx,
            output="json",
            adapter=None,
            no_color=True,
            yes=True,
            fail_at="high",
        )
        console = Console(force_color=False)

        report = await execute(args, console)

        return CommandOutcome(
            data=ProtocolDecodeResult(
                frames=report.data.get("frames", []),
            ),
            status="ok",
        )


class ProtocolSynthRequest(BaseModel):
    """Request for protocol.synth command."""

    profile: str
    out_dir: str | None = None
    variant: list[str] | None = None
    sessions: int = 3
    steps: int = 12
    seed: int = 0


class ProtocolSynthResult(BaseModel):
    """Result of protocol.synth command."""

    capture_path: str | None
    labels_path: str | None


class ProtocolSynthCommand:
    """Generate synthetic traffic from a ground-truth profile."""

    name = "protocol.synth"
    summary = "Generate synthetic traffic from a ground-truth profile"
    level = ActionLevel.OBSERVE
    request_model = ProtocolSynthRequest
    result_model = ProtocolSynthResult

    async def run(
        self, req: ProtocolSynthRequest, ctx: RunContext
    ) -> CommandOutcome[ProtocolSynthResult]:
        """Execute protocol synth."""
        from argparse import Namespace

        from ...core.console import Console
        from ..protocol import execute

        args = Namespace(
            protocol_action="synth",
            profile=req.profile,
            out_dir=req.out_dir,
            variant=req.variant or [],
            sessions=req.sessions,
            steps=req.steps,
            seed=req.seed,
            output="json",
            adapter=None,
            no_color=True,
            yes=True,
            fail_at="high",
        )
        console = Console(force_color=False)

        report = await execute(args, console)

        return CommandOutcome(
            data=ProtocolSynthResult(
                capture_path=report.data.get("capture_path"),
                labels_path=report.data.get("labels_path"),
            ),
            status="ok",
        )


register_command(ProtocolInferCommand())
register_command(ProtocolDecodeCommand())
register_command(ProtocolSynthCommand())
