"""Schema command: output JSON schemas for BRAT types.

Provides programmatic access to:
- Command result schemas: `brat schema <command>` → Envelope[ResultModel]
- Data model schemas: `brat schema --models [name]` → model schema
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from pydantic import BaseModel

from ..core.safety import ActionLevel
from .base import CommandOutcome, get_command, list_commands, register_command

if TYPE_CHECKING:
    from ..core.context import RunContext


class SchemaRequest(BaseModel):
    """Request for schema command."""

    name: str | None = None
    models: bool = False


class SchemaResult(BaseModel):
    """Result of schema command."""

    name: str
    kind: str  # "command" or "model"
    json_schema: dict[str, Any]


class SchemaListResult(BaseModel):
    """Result when listing available schemas."""

    commands: list[str]
    models: list[str]


# Map of available data model schemas
_MODEL_SCHEMAS: dict[str, type[BaseModel]] = {}


def _load_model_schemas() -> None:
    """Lazily load all available model schemas."""
    if _MODEL_SCHEMAS:
        return

    from ..model.adapter import AdapterInfo
    from ..model.address import BdAddr
    from ..model.device import AdvRecord, Device
    from ..model.envelope import Envelope, Problem, ToolInfo
    from ..model.finding import Finding
    from ..model.gatt import Characteristic, Descriptor, Service

    _MODEL_SCHEMAS.update(
        {
            "AdapterInfo": AdapterInfo,
            "BdAddr": BdAddr,
            "AdvRecord": AdvRecord,
            "Device": Device,
            "Envelope": Envelope,
            "Problem": Problem,
            "ToolInfo": ToolInfo,
            "Finding": Finding,
            "Characteristic": Characteristic,
            "Descriptor": Descriptor,
            "Service": Service,
        }
    )


def list_model_schemas() -> list[str]:
    """List available model schema names."""
    _load_model_schemas()
    return sorted(_MODEL_SCHEMAS.keys())


def get_model_schema(name: str) -> dict[str, Any] | None:
    """Get JSON schema for a named data model."""
    _load_model_schemas()
    model = _MODEL_SCHEMAS.get(name)
    if model is None:
        return None
    return model.model_json_schema()


def list_command_schemas() -> list[str]:
    """List available command names for schema export."""
    return sorted(cmd.name for cmd in list_commands())


def get_command_schema(name: str) -> dict[str, Any] | None:
    """Get JSON schema for Envelope[ResultModel] of a command."""
    from ..model.envelope import Envelope

    cmd = get_command(name)
    if cmd is None:
        return None

    # Create a concrete Envelope[ResultModel] type
    result_model = cmd.result_model
    EnvelopeType = Envelope[result_model]  # type: ignore[valid-type]

    return EnvelopeType.model_json_schema()


class SchemaCommand:
    """Output JSON schema for commands or data models."""

    name = "schema"
    summary = "Output JSON schema for a command or data model"
    level = ActionLevel.OBSERVE
    request_model = SchemaRequest
    result_model = SchemaResult

    async def run(
        self, req: SchemaRequest, ctx: RunContext
    ) -> CommandOutcome[SchemaResult] | CommandOutcome[SchemaListResult]:
        """Execute schema lookup."""
        from ..core.errors import UsageError

        # List mode: no name given
        if req.name is None:
            return CommandOutcome(
                data=SchemaListResult(
                    commands=list_command_schemas(),
                    models=list_model_schemas(),
                ),
            )

        # Model mode: --models flag
        if req.models:
            schema = get_model_schema(req.name)
            if schema is None:
                available = ", ".join(list_model_schemas())
                raise UsageError(
                    code="UNKNOWN_MODEL",
                    message=f"Unknown model: {req.name}",
                    hint=f"Available models: {available}",
                )
            return CommandOutcome(
                data=SchemaResult(name=req.name, kind="model", json_schema=schema),
            )

        # Command mode: default
        schema = get_command_schema(req.name)
        if schema is None:
            available = ", ".join(list_command_schemas())
            raise UsageError(
                code="UNKNOWN_COMMAND",
                message=f"Unknown command: {req.name}",
                hint=f"Available commands: {available}",
            )

        return CommandOutcome(
            data=SchemaResult(name=req.name, kind="command", json_schema=schema),
        )


register_command(SchemaCommand())
