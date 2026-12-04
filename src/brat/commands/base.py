"""Command base classes and decorators.

Commands follow a standard pattern:
1. Receive RunContext
2. Check safety level
3. Execute operation
4. Return Envelope[T]

The @command decorator handles:
- Envelope creation with run_id and timestamps
- Error wrapping
- Output formatting
"""

from __future__ import annotations

import asyncio
import functools
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any, Callable, Generic, ParamSpec, TypeVar

from ..core import ActionLevel, BratError, RunContext
from ..core.errors import INTERNAL_ERROR
from ..model.envelope import Envelope, Status, ToolInfo

if TYPE_CHECKING:
    from ..cli import Output

T = TypeVar("T")
P = ParamSpec("P")


def _get_version() -> str:
    """Get BRAT version."""
    try:
        from .. import __version__

        return __version__
    except ImportError:
        return "0.0.0"


def command(
    name: str,
    level: ActionLevel = ActionLevel.OBSERVE,
) -> Callable[[Callable[P, T]], Callable[P, Envelope[T]]]:
    """Decorator for command functions.

    Wraps the command result in an Envelope with:
    - Tool info (name, version)
    - Run ID from context
    - Timestamps
    - Status (ok/error)

    Args:
        name: Command name for the envelope
        level: Action level (checked by safety gate)

    Example:
        @command("scan", ActionLevel.OBSERVE)
        async def scan_command(ctx: RunContext, ...) -> ScanResult:
            ...
    """

    def decorator(func: Callable[P, T]) -> Callable[P, Envelope[T]]:
        @functools.wraps(func)
        async def wrapper(*args: P.args, **kwargs: P.kwargs) -> Envelope[T]:
            # Find RunContext in args (should be first positional arg)
            ctx: RunContext | None = None
            for arg in args:
                if isinstance(arg, RunContext):
                    ctx = arg
                    break

            if ctx is None:
                raise ValueError("Command must receive RunContext as first argument")

            started_at = datetime.now(timezone.utc)

            # Check safety level
            ctx.check_safety(level)

            # Execute command
            try:
                if asyncio.iscoroutinefunction(func):
                    result = await func(*args, **kwargs)
                else:
                    result = func(*args, **kwargs)

                finished_at = datetime.now(timezone.utc)

                return Envelope(
                    tool=ToolInfo(name="brat", version=_get_version()),
                    command=name,
                    run_id=ctx.run_id,
                    status=Status.OK,
                    data=result,
                    findings=[],
                    started_at=started_at,
                    finished_at=finished_at,
                )

            except BratError as e:
                finished_at = datetime.now(timezone.utc)
                return Envelope(
                    tool=ToolInfo(name="brat", version=_get_version()),
                    command=name,
                    run_id=ctx.run_id,
                    status=Status.ERROR,
                    data=None,
                    findings=[],
                    error={"code": e.code, "message": e.message, "hint": e.hint},
                    started_at=started_at,
                    finished_at=finished_at,
                )

            except Exception as e:
                finished_at = datetime.now(timezone.utc)
                ctx.log(f"Internal error: {e}", level="ERROR")
                return Envelope(
                    tool=ToolInfo(name="brat", version=_get_version()),
                    command=name,
                    run_id=ctx.run_id,
                    status=Status.ERROR,
                    data=None,
                    findings=[],
                    error={
                        "code": INTERNAL_ERROR.code,
                        "message": str(e),
                    },
                    started_at=started_at,
                    finished_at=finished_at,
                )

        return wrapper

    return decorator


def sync_command(
    name: str,
    level: ActionLevel = ActionLevel.OBSERVE,
) -> Callable[[Callable[P, T]], Callable[P, Envelope[T]]]:
    """Decorator for synchronous command functions.

    Same as @command but for sync functions that don't need async.
    """

    def decorator(func: Callable[P, T]) -> Callable[P, Envelope[T]]:
        @functools.wraps(func)
        def wrapper(*args: P.args, **kwargs: P.kwargs) -> Envelope[T]:
            ctx: RunContext | None = None
            for arg in args:
                if isinstance(arg, RunContext):
                    ctx = arg
                    break

            if ctx is None:
                raise ValueError("Command must receive RunContext as first argument")

            started_at = datetime.now(timezone.utc)

            ctx.check_safety(level)

            try:
                result = func(*args, **kwargs)
                finished_at = datetime.now(timezone.utc)

                return Envelope(
                    tool=ToolInfo(name="brat", version=_get_version()),
                    command=name,
                    run_id=ctx.run_id,
                    status=Status.OK,
                    data=result,
                    findings=[],
                    started_at=started_at,
                    finished_at=finished_at,
                )

            except BratError as e:
                finished_at = datetime.now(timezone.utc)
                return Envelope(
                    tool=ToolInfo(name="brat", version=_get_version()),
                    command=name,
                    run_id=ctx.run_id,
                    status=Status.ERROR,
                    data=None,
                    findings=[],
                    error={"code": e.code, "message": e.message, "hint": e.hint},
                    started_at=started_at,
                    finished_at=finished_at,
                )

            except Exception as e:
                finished_at = datetime.now(timezone.utc)
                return Envelope(
                    tool=ToolInfo(name="brat", version=_get_version()),
                    command=name,
                    run_id=ctx.run_id,
                    status=Status.ERROR,
                    data=None,
                    findings=[],
                    error={
                        "code": INTERNAL_ERROR.code,
                        "message": str(e),
                    },
                    started_at=started_at,
                    finished_at=finished_at,
                )

        return wrapper

    return decorator


def run_async(coro: Any) -> Any:
    """Run an async function synchronously."""
    return asyncio.get_event_loop().run_until_complete(coro)
