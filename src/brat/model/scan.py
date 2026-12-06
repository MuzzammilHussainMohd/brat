"""Scan result models for BRAT.

Models for scan command output, including aggregated device views,
medical tagging, and profile matching.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from .address import BdAddr
from .device import AdvRecord


class RssiStats(BaseModel):
    """RSSI statistics for a scanned device."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    last: int
    min: int
    max: int
    avg: float
    samples: int


class MedicalReason(BaseModel):
    """Reason why a device is tagged as medical."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: Literal["sig_health_service", "profile_medical", "name_hint", "vendor_uuid"]
    detail: str


class MedicalTag(BaseModel):
    """Medical device tag with confidence and reasons."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    confidence: Literal["high", "medium", "low"]
    reasons: list[MedicalReason]


class ProfileMatch(BaseModel):
    """Match result against a device profile."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    profile: str  # slug
    score: Annotated[float, Field(ge=0.0, le=1.0)]
    reasons: list[str]
    kinds: Annotated[
        int, Field(default=0, description="Distinct matcher kinds hit (for tie-breaking)")
    ]

    @property
    def sort_key(self) -> tuple[float, int]:
        """Sort key: (score, kinds) for ranking matches."""
        return (self.score, self.kinds)


class ScanDevice(BaseModel):
    """Aggregated view of a scanned device.

    Combines multiple advertisements into a single device view,
    with RSSI stats, medical tagging, and profile matching.
    """

    model_config = ConfigDict(extra="forbid")

    address: BdAddr
    rotating: Annotated[bool, Field(description="True if address is RPA/NRPA")]

    names: Annotated[list[str], Field(description="All distinct names seen, newest first")]
    name: str | None  # Best current name

    first_seen: datetime
    last_seen: datetime
    updates: Annotated[int, Field(description="Advertisement updates received")]

    interval_ms_est: Annotated[float | None, Field(description="Median gap between updates")]
    interval_approx: Annotated[bool, Field(description="True on BlueZ (approximate)")]

    rssi: RssiStats
    tx_power: int | None
    connectable: bool | None

    service_uuids: Annotated[list[str], Field(description="Union, normalized 128-bit lowercase")]
    service_names: Annotated[dict[str, str], Field(description="UUID -> SIG name")]
    service_data: Annotated[dict[str, str], Field(description="UUID -> hex, latest")]
    manufacturer_data: Annotated[dict[int, str], Field(description="Company ID -> hex, latest")]
    manufacturers: Annotated[dict[int, str], Field(description="Company ID -> name")]

    medical: MedicalTag | None
    matches: Annotated[list[ProfileMatch], Field(description="Sorted by score desc")]

    seen_live: Annotated[bool, Field(description="§4.4: False if only cached data")]
    source: Annotated[Literal["live", "cache"], Field(description="§4.4: live or cache")]
    recent: Annotated[list[AdvRecord], Field(description="Last N records for evidence")]


class ScanFilters(BaseModel):
    """Filters applied during a scan."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str | None = None
    name_re: str | None = None
    addresses: list[str] = Field(default_factory=list)
    service_uuids: list[str] = Field(default_factory=list)
    manufacturers: list[int | str] = Field(default_factory=list)
    min_rssi: int | None = None
    connectable: bool | None = None
    medical: bool = False
    matched: bool = False
    profile: str | None = None
    include_cached: bool = False


class ScanTotals(BaseModel):
    """Summary totals for a scan result."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    devices: int
    live: int
    cached_only: int
    medical: int
    matched: int


class ScanResult(BaseModel):
    """Complete scan result for Envelope.data."""

    model_config = ConfigDict(extra="forbid")

    mode: Literal["active", "passive"]
    duration_s: float
    stopped_by: Literal["duration", "until_found", "count", "interrupt", "error"]
    filters: ScanFilters
    devices: list[ScanDevice]
    totals: ScanTotals
    backend_limits: Annotated[list[str], Field(description="e.g. 'raw AD unavailable'")]
