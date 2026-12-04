"""Programmatic API for running BRAT commands.

Commands are callable from Python without the CLI:
    await brat.api.run("adapter.list", EmptyRequest(), ctx)

This is what tests, MCP servers, and agents use.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any, TypeVar

from pydantic import BaseModel

from .commands.base import CommandOutcome, get_command
from .model.envelope import Envelope, Status, ToolInfo

if TYPE_CHECKING:
    from .core.context import RunContext

T = TypeVar("T", bound=BaseModel)


def _get_version() -> str:
    """Get BRAT version."""
    try:
        from . import __version__

        return __version__
    except ImportError:
        return "0.0.0"


async def run(
    command_name: str,
    request: BaseModel,
    ctx: "RunContext",
) -> Envelope[Any]:
    """Run a command and return the result envelope.

    Args:
        command_name: Command name (e.g., "adapter.list", "doctor")
        request: Request model instance
        ctx: Run context

    Returns:
        Envelope containing the command result

    Raises:
        KeyError: If command not found
    """
    cmd = get_command(command_name)
    if cmd is None:
        raise KeyError(f"Command not found: {command_name}")

    started_at = datetime.now(timezone.utc)

    try:
        outcome: CommandOutcome[Any] = await cmd.run(request, ctx)
        finished_at = datetime.now(timezone.utc)

        return Envelope(
            tool=ToolInfo(name="brat", version=_get_version()),
            command=command_name,
            run_id=ctx.run_id,
            status=Status(outcome.status),
            data=outcome.data,
            findings=outcome.findings,
            started_at=started_at,
            finished_at=finished_at,
        )

    except Exception as e:
        finished_at = datetime.now(timezone.utc)

        return Envelope(
            tool=ToolInfo(name="brat", version=_get_version()),
            command=command_name,
            run_id=ctx.run_id,
            status=Status.ERROR,
            data=None,
            findings=[],
            error={"code": "INTERNAL_ERROR", "message": str(e)},
            started_at=started_at,
            finished_at=finished_at,
        )


def run_sync(
    command_name: str,
    request: BaseModel,
    ctx: "RunContext",
) -> Envelope[Any]:
    """Synchronous version of run().

    Args:
        command_name: Command name
        request: Request model instance
        ctx: Run context

    Returns:
        Envelope containing the command result
    """
    import asyncio

    return asyncio.run(run(command_name, request, ctx))
