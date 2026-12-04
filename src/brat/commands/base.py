"""Command protocol and registry.

Commands follow the SPEC-00 architecture:
1. Define request_model and result_model (pydantic)
2. Implement async run(req, ctx) -> CommandOutcome
3. Register via @register_command decorator

Commands MUST NOT import typer, rich, or bleak directly.
The CLI layer builds Typer commands from the registry.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any, Generic, Protocol, TypeVar

from pydantic import BaseModel

from ..core.safety import ActionLevel
from ..model.finding import Finding

if TYPE_CHECKING:
    from ..core.context import RunContext

Req = TypeVar("Req", bound=BaseModel)
Res = TypeVar("Res", bound=BaseModel)


@dataclass
class CommandOutcome(Generic[Res]):
    """Result of a command execution.

    Commands return this; the framework wraps it into an Envelope.
    """

    data: Res | None = None
    findings: list[Finding] = field(default_factory=list)
    warnings: list[dict[str, str]] = field(default_factory=list)
    errors: list[dict[str, str]] = field(default_factory=list)
    status: str = "ok"  # ok, partial, error, refused


class Command(Protocol[Req, Res]):
    """Protocol for all commands.

    Commands define:
    - name: Command identifier (e.g., "doctor", "adapter.list")
    - summary: Short description for help
    - level: Action level for safety gate
    - request_model: Pydantic model for inputs
    - result_model: Pydantic model for Envelope.data
    """

    name: str
    summary: str
    level: ActionLevel
    request_model: type[Req]
    result_model: type[Res]

    async def run(self, req: Req, ctx: "RunContext") -> CommandOutcome[Res]:
        """Execute the command."""
        ...


# Command registry
_commands: dict[str, Command[Any, Any]] = {}


def register_command(cmd: Command[Any, Any]) -> Command[Any, Any]:
    """Register a command in the global registry."""
    _commands[cmd.name] = cmd
    return cmd


def get_command(name: str) -> Command[Any, Any] | None:
    """Get a command by name."""
    return _commands.get(name)


def list_commands() -> list[Command[Any, Any]]:
    """List all registered commands."""
    return list(_commands.values())


class EmptyRequest(BaseModel):
    """Request model for commands with no inputs."""

    pass


def run_async(coro: Any) -> Any:
    """Run an async function synchronously."""
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        loop = None

    if loop is not None:
        return loop.run_until_complete(coro)
    return asyncio.run(coro)
