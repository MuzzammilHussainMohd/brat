"""Result envelope - the output contract.

Every BRAT command produces an Envelope[T] where T is the command-specific data.
This is the stable contract for all output: JSON Schema is exportable, version
is bumped only for breaking changes.
"""

from __future__ import annotations

from datetime import datetime, timezone
from enum import StrEnum
from typing import Annotated, Any, Generic, TypeVar

from pydantic import BaseModel, ConfigDict, Field

from .adapter import AdapterInfo
from .finding import Finding

T = TypeVar("T", bound=BaseModel)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Status(StrEnum):
    """Command execution status."""

    OK = "ok"
    PARTIAL = "partial"  # Some work succeeded
    ERROR = "error"
    REFUSED = "refused"  # Safety gate blocked the action


class Problem(BaseModel):
    """A warning or error with a stable code."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    code: Annotated[str, Field(description="Stable error code, e.g. 'ADAPTER_NOT_FOUND'")]
    message: str
    hint: Annotated[str | None, Field(description="Next command to run, if applicable")] = None


class ToolInfo(BaseModel):
    """BRAT version and build information."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str = "brat"
    version: str
    git_commit: str | None = None


class Envelope(BaseModel, Generic[T]):
    """The output contract for all BRAT commands.

    JSON Schema for every Envelope[T] MUST be exportable via `brat schema <command>`.
    The schema version is bumped only for breaking changes; additive fields don't bump it.
    """

    model_config = ConfigDict(extra="forbid")

    schema_: Annotated[
        str,
        Field(alias="schema", description="Schema version, e.g. 'brat.result/1'"),
    ] = "brat.result/1"

    tool: ToolInfo
    command: Annotated[str, Field(description="Command name, e.g. 'scan', 'adapter.setup'")]
    run_id: Annotated[str, Field(description="ULID for this run")]

    started_at: datetime = Field(default_factory=_utcnow)
    finished_at: datetime = Field(default_factory=_utcnow)

    status: Status
    adapter: AdapterInfo | None = None

    data: Annotated[T, Field(description="Command-specific payload")]

    findings: list[Finding] = Field(default_factory=list)
    warnings: list[Problem] = Field(default_factory=list)
    errors: list[Problem] = Field(default_factory=list)

    @property
    def has_findings_at_or_above(self) -> dict[str, int]:
        """Count findings by severity."""
        from .finding import Severity

        counts = {s.value: 0 for s in Severity}
        for f in self.findings:
            counts[f.severity.value] += 1
        return counts


class StreamEvent(BaseModel):
    """JSONL streaming event for long-running commands.

    Commands that stream (scan, capture, impersonate) emit one event per line.
    The final line MUST be {"type": "result", "data": <full Envelope>}.
    """

    model_config = ConfigDict(extra="forbid")

    schema_: Annotated[str, Field(alias="schema")] = "brat.event/1"
    run_id: str
    ts: datetime = Field(default_factory=_utcnow)
    type: Annotated[str, Field(description="Event type, e.g. 'device.seen', 'result', 'log'")]
    data: dict[str, Any] = Field(default_factory=dict)


def make_tool_info() -> ToolInfo:
    """Create ToolInfo with current version and git commit if available."""
    try:
        from brat import __version__
    except ImportError:
        __version__ = "unknown"

    git_commit: str | None = None
    try:
        import subprocess

        result = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            capture_output=True,
            text=True,
            timeout=1,
            check=False,
        )
        if result.returncode == 0:
            git_commit = result.stdout.strip() or None
    except Exception:
        pass

    return ToolInfo(version=__version__, git_commit=git_commit)
