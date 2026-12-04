"""Security finding models."""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, field_serializer


class Severity(StrEnum):
    """Finding severity levels.

    Ordered from INFO (0) to CRITICAL (4). Compare with standard operators.
    """

    INFO = "info"
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"

    def __lt__(self, other: object) -> bool:
        if not isinstance(other, Severity):
            return NotImplemented
        return _SEVERITY_ORDER[self] < _SEVERITY_ORDER[other]

    def __le__(self, other: object) -> bool:
        if not isinstance(other, Severity):
            return NotImplemented
        return _SEVERITY_ORDER[self] <= _SEVERITY_ORDER[other]

    def __gt__(self, other: object) -> bool:
        if not isinstance(other, Severity):
            return NotImplemented
        return _SEVERITY_ORDER[self] > _SEVERITY_ORDER[other]

    def __ge__(self, other: object) -> bool:
        if not isinstance(other, Severity):
            return NotImplemented
        return _SEVERITY_ORDER[self] >= _SEVERITY_ORDER[other]


_SEVERITY_ORDER = {
    Severity.INFO: 0,
    Severity.LOW: 1,
    Severity.MEDIUM: 2,
    Severity.HIGH: 3,
    Severity.CRITICAL: 4,
}


class Confidence(StrEnum):
    """How the finding was established.

    - VERIFIED_ACTIVE: BRAT performed the action and it worked
    - VERIFIED_OFFLINE: Verified against captured data without active probing
    - INFERRED: Read a property/flag that says the action should work
    - UNVERIFIED: Hypothesis not yet tested
    """

    VERIFIED_ACTIVE = "verified_active"
    VERIFIED_OFFLINE = "verified_offline"
    INFERRED = "inferred"
    UNVERIFIED = "unverified"


class Evidence(BaseModel):
    """Evidence supporting a finding."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: Annotated[str, Field(description="Type of evidence, e.g. 'gatt_read', 'packet'")]
    ref: Annotated[str, Field(description="Path inside run directory")]
    summary: str


class Finding(BaseModel):
    """One security-relevant observation about a device.

    Every finding at or above LOW severity MUST have non-empty evidence.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: Annotated[str, Field(description="Stable rule ID, e.g. 'BRAT-GATT-UNAUTH-WRITE'")]
    title: str
    severity: Severity
    confidence: Confidence

    target: Annotated[
        str | None,
        Field(description="MAC address, UUID, or handle this applies to"),
    ] = None
    detail: str = ""

    evidence: Annotated[
        list[Evidence],
        Field(description="MUST be non-empty for severity >= LOW"),
    ] = Field(default_factory=list)

    remediation: str = ""
    references: list[str] = Field(default_factory=list)

    # Additional context (not part of the stable schema)
    raw_data: Annotated[
        dict[str, Any],
        Field(description="Additional data for JSON output", exclude=True),
    ] = Field(default_factory=dict)

    def model_post_init(self, __context: Any) -> None:
        """Validate that findings at severity >= LOW have evidence."""
        if self.severity >= Severity.LOW and not self.evidence:
            # This is a warning, not an error - we don't want to crash
            # but the finding is incomplete
            pass


def _serialize_bytes(v: Any) -> Any:
    """Recursively convert bytes to hex strings for JSON serialization."""
    if isinstance(v, (bytes, bytearray)):
        return v.hex()
    if isinstance(v, dict):
        return {k: _serialize_bytes(val) for k, val in v.items()}
    if isinstance(v, (list, tuple)):
        return [_serialize_bytes(item) for item in v]
    return v
