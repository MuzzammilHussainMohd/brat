"""Schema command: output JSON schemas for BRAT types.

Provides programmatic access to Pydantic model schemas for tooling integration.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from pydantic import BaseModel

from ..core.safety import ActionLevel
from .base import CommandOutcome, register_command

if TYPE_CHECKING:
    from ..core.context import RunContext


class SchemaRequest(BaseModel):
    """Request for schema command."""

    name: str


class SchemaResult(BaseModel):
    """Result of schema command."""

    name: str
    json_schema: dict[str, Any]


# Map of available schemas
_SCHEMAS: dict[str, type[BaseModel]] = {}


def _load_schemas() -> None:
    """Lazily load all available schemas."""
    if _SCHEMAS:
        return

    from ..model.adapter import AdapterInfo
    from ..model.address import BdAddr
    from ..model.device import AdvRecord, Device
    from ..model.envelope import Envelope, Problem, ToolInfo
    from ..model.finding import Finding
    from ..model.gatt import Characteristic, Descriptor, Service

    _SCHEMAS.update(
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


def list_schemas() -> list[str]:
    """List available schema names."""
    _load_schemas()
    return sorted(_SCHEMAS.keys())


def get_schema(name: str) -> dict[str, Any] | None:
    """Get JSON schema for a named type."""
    _load_schemas()
    model = _SCHEMAS.get(name)
    if model is None:
        return None
    return model.model_json_schema()


class SchemaCommand:
    """Output JSON schema for a BRAT type."""

    name = "schema"
    summary = "Output JSON schema for a type"
    level = ActionLevel.OBSERVE
    request_model = SchemaRequest
    result_model = SchemaResult

    async def run(self, req: SchemaRequest, ctx: RunContext) -> CommandOutcome[SchemaResult]:
        """Execute schema lookup."""
        schema = get_schema(req.name)

        if schema is None:
            available = ", ".join(list_schemas())
            return CommandOutcome(
                data=None,
                errors=[
                    {
                        "code": "UNKNOWN_SCHEMA",
                        "message": f"Unknown schema: {req.name}",
                        "hint": f"Available: {available}",
                    }
                ],
                status="error",
            )

        return CommandOutcome(
            data=SchemaResult(name=req.name, json_schema=schema),
        )


register_command(SchemaCommand())
