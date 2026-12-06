"""New scan command using ScanEngine.

SPEC-01 §7: Replaces legacy scan with engine-based implementation.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from pydantic import BaseModel, Field

from ..core.profile import load_all_profiles
from ..core.safety import ActionLevel
from ..model.scan import ScanFilters, ScanResult
from ..scan.engine import ScanEngine
from .base import CommandOutcome, register_command

if TYPE_CHECKING:
    from ..backends.base import RadioBackend
    from ..core.context import RunContext


class ScanRequest(BaseModel):
    """Request for scan command."""

    timeout: float = Field(default=10.0, description="Scan duration in seconds")
    name: str | None = Field(default=None, description="Filter by device name substring")
    name_re: str | None = Field(default=None, description="Filter by device name regex")
    address: str | None = Field(default=None, description="Filter to specific address")
    addresses: list[str] | None = Field(default=None, description="Filter to list of addresses")
    min_rssi: int | None = Field(default=None, description="Minimum RSSI threshold")
    service_uuids: list[str] | None = Field(default=None, description="Filter by service UUIDs")
    medical: bool = Field(default=False, description="Only show medical devices")
    matched: bool = Field(default=False, description="Only show profile-matched devices")
    profile: str | None = Field(default=None, description="Only show devices matching profile")
    no_profiles: bool = Field(default=False, description="Skip profile matching")
    until_found: str | None = Field(default=None, description="Stop when address found")
    count: int | None = Field(default=None, description="Stop after N devices")
    include_cached: bool = Field(default=False, description="Include cached devices")
    active: bool = Field(default=True, description="Use active scanning")
    adapter: str | None = Field(default=None, description="Adapter to use")


class ScanCommand:
    """Passive discovery with profile fingerprinting.

    Uses ScanEngine for aggregation, filtering, and profile matching.
    """

    name = "scan"
    summary = "Passive discovery with profile fingerprinting"
    level = ActionLevel.OBSERVE
    request_model = ScanRequest
    result_model = ScanResult

    async def run(self, req: ScanRequest, ctx: RunContext) -> CommandOutcome[ScanResult]:
        """Execute scan using ScanEngine."""
        # Build filters from request
        addresses: list[str] = []
        if req.addresses:
            addresses = req.addresses
        elif req.address:
            addresses = [req.address]

        filters = ScanFilters(
            name=req.name,
            name_re=req.name_re,
            addresses=addresses,
            min_rssi=req.min_rssi,
            service_uuids=req.service_uuids or [],
            medical=req.medical,
            matched=req.matched,
            profile=req.profile,
        )

        # Load profiles unless disabled
        profiles = [] if req.no_profiles else load_all_profiles()

        # Get backend from context
        backend = await self._get_backend(req.adapter, ctx)

        # Create and run engine
        engine = ScanEngine(
            backend=backend,
            filters=filters,
            profiles=profiles,
            duration=req.timeout,
            until_found=req.until_found,
            count=req.count,
        )

        # Configure live rule
        engine._include_cached = req.include_cached

        result = await engine.run(active=req.active)

        # Build findings from medical devices
        findings: list[Any] = []
        for device in result.devices:
            if device.medical and device.medical.confidence == "high":
                from ..model.finding import Confidence, Finding, Severity

                findings.append(
                    Finding(
                        id="BRAT-SCAN-MEDICAL",
                        title=f"Medical device detected: {device.name or device.address.value}",
                        severity=Severity.INFO,
                        confidence=Confidence.INFERRED,
                        target=device.address.value,
                        detail=f"Device tagged as medical with {device.medical.confidence} confidence.",
                    )
                )

        return CommandOutcome(
            data=result,
            findings=findings,
            status="ok",
        )

    async def _get_backend(self, adapter: str | None, ctx: RunContext) -> RadioBackend:
        """Get the appropriate backend from RunContext.

        For virtual backend, adds simulated test devices (GlucoSense, etc.).
        """
        backend = await ctx.get_backend()

        # Add simulated devices for virtual backend testing
        if hasattr(backend, "add_simulated_device"):
            # C1:62:63:04:05:06 - top bits 11 = random_static
            # GlucoSense: Nordic (0x0059) manufacturer per profile
            backend.add_simulated_device(
                address="C1:62:63:04:05:06",
                name="GlucoSense",
                rssi=-45,
                service_uuids=[
                    "6e400001-b5a3-f393-e0a9-e50e24dcca9e",
                    "00001808-0000-1000-8000-00805f9b34fb",
                ],
                manufacturer_data={0x0059: b"\x01\x02\x03\x04"},  # Nordic
            )
            # DE:AC:01:02:03:04 - top bits 11 = random_static
            # BRAT-Beacon: Microsoft (0x0006) - non-health company per SPEC-01 §7.3
            backend.add_simulated_device(
                address="DE:AC:01:02:03:04",
                name="BRAT-Beacon",
                rssi=-55,
                manufacturer_data={0x0006: b"\x00\x01\x02\x03"},  # Microsoft
            )
            # RPA address: top two bits = 01 (0x4A = 0100 1010)
            # RPA-Device: no manufacturer data
            backend.add_simulated_device(
                address="4A:1B:2C:3D:4E:5F",
                name="RPA-Device",
                rssi=-65,
                service_uuids=["00001800-0000-1000-8000-00805f9b34fb"],
            )

        return backend


register_command(ScanCommand())
