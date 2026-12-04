"""Adapter management commands.

Commands for listing, configuring, and managing BLE adapters.
NO typer/rich/bleak imports here - pure command logic only.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from pydantic import BaseModel

from ..core.safety import ActionLevel
from ..hw.adapters import discover_adapters
from .base import CommandOutcome, EmptyRequest, register_command

if TYPE_CHECKING:
    from ..core.context import RunContext


class AdapterListResult(BaseModel):
    """Result of adapter.list command."""

    adapters: list[dict[str, Any]]
    count: int


class AdapterListCommand:
    """List available BLE adapters."""

    name = "adapter.list"
    summary = "List available BLE adapters"
    level = ActionLevel.OBSERVE
    request_model = EmptyRequest
    result_model = AdapterListResult

    async def run(self, req: EmptyRequest, ctx: RunContext) -> CommandOutcome[AdapterListResult]:
        """Execute adapter list."""
        adapters = await discover_adapters()

        return CommandOutcome(
            data=AdapterListResult(
                adapters=[a.model_dump() for a in adapters],
                count=len(adapters),
            )
        )


class AdapterShowRequest(BaseModel):
    """Request for adapter.show command."""

    adapter_id: str


class AdapterShowResult(BaseModel):
    """Result of adapter.show command."""

    adapter: dict[str, Any] | None
    found: bool


class AdapterShowCommand:
    """Show details for a specific adapter."""

    name = "adapter.show"
    summary = "Show details for a specific adapter"
    level = ActionLevel.OBSERVE
    request_model = AdapterShowRequest
    result_model = AdapterShowResult

    async def run(
        self, req: AdapterShowRequest, ctx: RunContext
    ) -> CommandOutcome[AdapterShowResult]:
        """Execute adapter show."""
        adapters = await discover_adapters()

        for adapter in adapters:
            if adapter.index == req.adapter_id or adapter.stable_id == req.adapter_id:
                return CommandOutcome(
                    data=AdapterShowResult(
                        adapter=adapter.model_dump(),
                        found=True,
                    )
                )

        return CommandOutcome(
            data=AdapterShowResult(adapter=None, found=False),
            errors=[
                {"code": "ADAPTER_NOT_FOUND", "message": f"Adapter not found: {req.adapter_id}"}
            ],
            status="error",
        )


# Register commands
register_command(AdapterListCommand())
register_command(AdapterShowCommand())
