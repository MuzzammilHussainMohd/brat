"""Scan engine and device aggregator.

SPEC-01 §7.1: Aggregates advertising updates into unified device state.
Tracks RSSI statistics, advertising intervals, rotating addresses, and
merges data across multiple advertising packets.
"""

from __future__ import annotations

import statistics
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Literal

from ..data import get_company_name, get_service_name
from ..model.address import AddressType, BdAddr
from ..model.device import AdvRecord
from ..model.scan import (
    MedicalTag,
    ProfileMatch,
    RssiStats,
    ScanDevice,
    ScanFilters,
    ScanResult,
    ScanTotals,
)
from .matcher import MatchBlock, ProfileMatcher
from .medical import MedicalTagger

if TYPE_CHECKING:
    from ..backends.base import RadioBackend
    from ..core.profile import Profile

# Maximum recent advertisements to keep per device (§7.1)
MAX_RECENT = 5

# Minimum updates needed for interval estimation
MIN_INTERVAL_SAMPLES = 3


@dataclass
class DeviceState:
    """Mutable state accumulated for one device during a scan.

    SPEC-01 §4.4: seen_live is True only if device had RSSI update
    after scan start time. Devices from cache have seen_live=False.
    """

    address: BdAddr
    first_seen: datetime
    last_seen: datetime
    names: list[str] = field(default_factory=list)
    rssi_samples: list[int] = field(default_factory=list)
    timestamps: list[float] = field(default_factory=list)
    service_uuids: set[str] = field(default_factory=set)
    service_data: dict[str, str] = field(default_factory=dict)
    manufacturer_data: dict[int, str] = field(default_factory=dict)
    tx_power: int | None = None
    connectable: bool | None = None
    appearance: int | None = None
    flags: int | None = None
    recent: deque[AdvRecord] = field(default_factory=lambda: deque(maxlen=MAX_RECENT))
    seen_live: bool = False  # §4.4: starts False, set True on RSSI after scan start
    source: Literal["live", "cache"] = "cache"

    def update(self, adv: AdvRecord, timestamp: float, scan_start: float = 0.0) -> None:
        """Merge an advertisement into this device's state.

        Args:
            adv: The advertisement record.
            timestamp: Monotonic timestamp of receipt.
            scan_start: Scan start time (§4.4 live rule).
        """
        self.last_seen = datetime.now(UTC)
        self.timestamps.append(timestamp)

        # §4.4 Live rule: device is "live" if RSSI update after scan start
        if adv.rssi is not None:
            self.rssi_samples.append(adv.rssi)
            if timestamp >= scan_start:
                self.seen_live = True
                self.source = "live"

        if adv.name and adv.name not in self.names:
            self.names.append(adv.name)

        if adv.tx_power is not None:
            self.tx_power = adv.tx_power

        if adv.connectable is not None:
            self.connectable = adv.connectable

        if adv.appearance is not None:
            self.appearance = adv.appearance

        if adv.flags is not None:
            self.flags = adv.flags

        for uuid in adv.service_uuids:
            self.service_uuids.add(uuid.lower())

        for uuid, data in adv.service_data.items():
            hex_data = data.hex() if isinstance(data, bytes) else data
            self.service_data[uuid.lower()] = hex_data

        for company_id, data in adv.manufacturer_data.items():
            hex_data = data.hex() if isinstance(data, bytes) else data
            self.manufacturer_data[company_id] = hex_data

        self.recent.append(adv)

    def build_rssi_stats(self) -> RssiStats:
        """Build RSSI statistics from samples."""
        if not self.rssi_samples:
            return RssiStats(last=0, min=0, max=0, avg=0.0, samples=0)

        return RssiStats(
            last=self.rssi_samples[-1],
            min=min(self.rssi_samples),
            max=max(self.rssi_samples),
            avg=round(statistics.mean(self.rssi_samples), 1),
            samples=len(self.rssi_samples),
        )

    def estimate_interval_ms(self) -> tuple[float | None, bool]:
        """Estimate advertising interval from timestamps.

        Returns:
            (interval_ms, is_approximate)
        """
        if len(self.timestamps) < MIN_INTERVAL_SAMPLES:
            return None, False

        intervals = []
        for i in range(1, len(self.timestamps)):
            interval = (self.timestamps[i] - self.timestamps[i - 1]) * 1000
            if 20 <= interval <= 10240:  # Valid BLE interval range
                intervals.append(interval)

        if len(intervals) < MIN_INTERVAL_SAMPLES - 1:
            return None, False

        median = statistics.median(intervals)
        # Approximate if variance is high
        variance = statistics.variance(intervals) if len(intervals) > 1 else 0
        is_approx = variance > (median * 0.2) ** 2

        return round(median, 1), is_approx


@dataclass
class Aggregator:
    """Aggregates advertising data across multiple updates.

    SPEC-01 §7.1: Merge identical addresses across updates, track RSSI
    stats, estimate advertising interval, detect rotating addresses.
    """

    devices: dict[str, DeviceState] = field(default_factory=dict)
    start_time: float = 0.0

    def process(self, adv: AdvRecord) -> DeviceState:
        """Process an advertisement and return updated device state."""
        addr_key = adv.address.value.upper()
        timestamp = time.monotonic()

        if addr_key not in self.devices:
            self.devices[addr_key] = DeviceState(
                address=adv.address,
                first_seen=datetime.now(UTC),
                last_seen=datetime.now(UTC),
            )

        state = self.devices[addr_key]
        state.update(adv, timestamp, self.start_time)
        return state

    def is_rotating(self, address: BdAddr) -> bool:
        """Check if an address type indicates rotation (§4.4 live rule)."""
        return address.type in (AddressType.RANDOM_RPA,)


@dataclass
class ScanEngine:
    """Orchestrates scanning with filtering and stop conditions.

    SPEC-01 §5: Implements all filters and stop conditions.
    SPEC-01 §4.4: Live rule - device needs RSSI update after scan start.
    """

    backend: RadioBackend
    filters: ScanFilters = field(default_factory=ScanFilters)
    aggregator: Aggregator = field(default_factory=Aggregator)
    profiles: list[Profile] = field(default_factory=list)

    # Stop conditions
    duration: float = 10.0
    until_found: str | None = None  # address to find
    count: int | None = None  # stop after N devices

    # §4.4 Live rule configuration
    _include_cached: bool = False  # --include-cached flag

    # State
    _stopped_by: Literal["duration", "until_found", "count", "interrupt", "error"] | None = None
    _start_time: float = 0.0
    _device_count: int = 0
    _interrupt_requested: bool = False
    _backend_limits: list[str] = field(default_factory=list)

    async def run(
        self,
        active: bool = True,
        on_device: Callable[[ScanDevice], None] | None = None,
    ) -> ScanResult:
        """Run the scan and return results.

        Args:
            active: Use active scanning (sends SCAN_REQ).
            on_device: Callback for each device update (for streaming).

        Returns:
            ScanResult with aggregated devices.
        """
        self._start_time = time.monotonic()
        self.aggregator.start_time = self._start_time
        self._stopped_by = None
        self._device_count = 0
        self._backend_limits = []

        try:
            async for adv in self.backend.scan(timeout=self.duration, active=active):
                if self._interrupt_requested:
                    self._stopped_by = "interrupt"
                    break

                if not self._passes_filters(adv):
                    continue

                state = self.aggregator.process(adv)
                device = self._build_device(state)

                if on_device:
                    on_device(device)

                # Check stop conditions
                if self.until_found and adv.address.value.upper() == self.until_found.upper():
                    self._stopped_by = "until_found"
                    break

                if state.rssi_samples and len(state.rssi_samples) == 1:
                    self._device_count += 1
                    if self.count and self._device_count >= self.count:
                        self._stopped_by = "count"
                        break

            if self._stopped_by is None:
                self._stopped_by = "duration"

        except Exception as e:
            self._stopped_by = "error"
            self._backend_limits.append(str(e))

        return self._build_result(active)

    def request_interrupt(self) -> None:
        """Request the scan to stop (for Ctrl-C handling)."""
        self._interrupt_requested = True

    def _passes_filters(self, adv: AdvRecord) -> bool:
        """Check if an advertisement passes all configured filters."""
        f = self.filters

        # Name filter
        if f.name:
            if not adv.name or f.name.lower() not in adv.name.lower():
                return False

        # Name regex filter
        if f.name_re:
            import re

            if not adv.name or not re.search(f.name_re, adv.name):
                return False

        # Address filter
        if f.addresses:
            if adv.address.value.upper() not in [a.upper() for a in f.addresses]:
                return False

        # Service UUID filter
        if f.service_uuids:
            adv_uuids = {u.lower() for u in adv.service_uuids}
            filter_uuids = {u.lower() for u in f.service_uuids}
            if not adv_uuids & filter_uuids:
                return False

        # Manufacturer filter
        if f.manufacturers:
            adv_mfrs = set(adv.manufacturer_data.keys())
            filter_mfrs = set()
            for m in f.manufacturers:
                if isinstance(m, int):
                    filter_mfrs.add(m)
                elif isinstance(m, str):
                    # Could be hex string or name
                    if m.startswith("0x"):
                        filter_mfrs.add(int(m, 16))
            if not adv_mfrs & filter_mfrs:
                return False

        # RSSI filter
        if f.min_rssi is not None:
            if adv.rssi is None or adv.rssi < f.min_rssi:
                return False

        # Connectable filter
        if f.connectable is not None:
            if adv.connectable != f.connectable:
                return False

        return True

    def _build_device(self, state: DeviceState) -> ScanDevice:
        """Build a ScanDevice from aggregated state."""
        rssi = state.build_rssi_stats()
        interval_ms, interval_approx = state.estimate_interval_ms()

        # Build service names dict
        service_names = {}
        for uuid in state.service_uuids:
            name = get_service_name(uuid)
            if name:
                service_names[uuid] = name

        # Build manufacturer names dict
        manufacturers = {}
        for company_id in state.manufacturer_data:
            name = get_company_name(company_id)
            if name:
                manufacturers[company_id] = name

        # Medical tagging
        medical = self._tag_medical(state)

        # Profile matching
        matches = self._match_profiles(state)

        return ScanDevice(
            address=state.address,
            rotating=self.aggregator.is_rotating(state.address),
            names=state.names,
            name=state.names[0] if state.names else None,
            first_seen=state.first_seen,
            last_seen=state.last_seen,
            updates=len(state.rssi_samples),
            interval_ms_est=interval_ms,
            interval_approx=interval_approx,
            rssi=rssi,
            tx_power=state.tx_power,
            connectable=state.connectable if state.connectable is not None else True,
            service_uuids=list(state.service_uuids),
            service_names=service_names,
            service_data=state.service_data,
            manufacturer_data=dict(state.manufacturer_data.items()),
            manufacturers=manufacturers,
            medical=medical,
            matches=matches,
            seen_live=state.seen_live,
            source=state.source,
            recent=list(state.recent),
        )

    def _tag_medical(self, state: DeviceState) -> MedicalTag | None:
        """Tag a device as medical based on signals."""
        tagger = MedicalTagger()

        # Check service UUIDs
        tagger.check_service_uuids(list(state.service_uuids))

        # Check service data UUIDs
        tagger.check_service_data(state.service_data)

        # Check name
        if state.names:
            tagger.check_name(state.names[0])

        # Check if matched profile is medical
        for match in self._match_profiles(state):
            profile = next((p for p in self.profiles if p.slug == match.profile), None)
            if profile and hasattr(profile, "_match_raw") and profile._match_raw:
                if profile._match_raw.get("medical"):
                    tagger.add_profile_medical(match.profile)
                    break

        return tagger.build()

    def _match_profiles(self, state: DeviceState) -> list[ProfileMatch]:
        """Match device against loaded profiles."""
        matches = []
        for profile in self.profiles:
            if not hasattr(profile, "_match_raw") or not profile._match_raw:
                continue

            block = MatchBlock.from_dict(profile._match_raw)
            matcher = ProfileMatcher(profile.slug, block)

            result = matcher.match(
                device_name=state.names[0] if state.names else None,
                service_uuids=list(state.service_uuids),
                manufacturer_data=dict(state.manufacturer_data.items()),
            )
            if result:
                matches.append(result)

        # Sort by score descending
        matches.sort(key=lambda m: m.sort_key, reverse=True)
        return matches

    def _build_result(self, active: bool) -> ScanResult:
        """Build the final ScanResult."""
        elapsed = time.monotonic() - self._start_time

        devices = []
        medical_count = 0
        matched_count = 0

        for state in self.aggregator.devices.values():
            device = self._build_device(state)
            devices.append(device)

            if device.medical:
                medical_count += 1
            if device.matches:
                matched_count += 1

        # Apply post-filters
        # §4.4 Live rule: hide cached devices by default
        if not self._include_cached:
            devices = [d for d in devices if d.seen_live]

        if self.filters.medical:
            devices = [d for d in devices if d.medical]
        if self.filters.matched:
            devices = [d for d in devices if d.matches]
        if self.filters.profile:
            devices = [
                d for d in devices if any(m.profile == self.filters.profile for m in d.matches)
            ]

        return ScanResult(
            mode="active" if active else "passive",
            duration_s=round(elapsed, 2),
            stopped_by=self._stopped_by or "duration",
            filters=self.filters,
            devices=devices,
            totals=ScanTotals(
                devices=len(devices),
                live=sum(1 for d in devices if d.seen_live),
                cached_only=sum(1 for d in devices if not d.seen_live),
                medical=medical_count,
                matched=matched_count,
            ),
            backend_limits=self._backend_limits,
        )
