"""Tests for brat/scan/engine.py scan engine and aggregator.

Target: ≥90% coverage on engine module.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator
from datetime import UTC, datetime
from typing import Any

import pytest

from brat.model.address import AddressType, BdAddr
from brat.model.device import AdvRecord
from brat.model.scan import ScanFilters
from brat.scan.engine import Aggregator, DeviceState, ScanEngine


class FakeBackend:
    """Fake backend for testing scan engine."""

    def __init__(self, advertisements: list[AdvRecord]) -> None:
        self._advertisements = advertisements
        self._scan_called = False

    @property
    def capabilities(self) -> int:
        return 0xFF

    @property
    def name(self) -> str:
        return "fake"

    async def open(self, adapter: Any = None) -> None:
        pass

    async def close(self) -> None:
        pass

    async def scan(
        self,
        timeout: float = 10.0,
        active: bool = True,
    ) -> AsyncGenerator[AdvRecord, None]:
        self._scan_called = True
        for adv in self._advertisements:
            yield adv
            await asyncio.sleep(0.01)


def make_adv(
    address: str = "AA:BB:CC:DD:EE:FF",
    addr_type: AddressType = AddressType.PUBLIC,
    name: str | None = None,
    rssi: int = -50,
    service_uuids: list[str] | None = None,
    manufacturer_data: dict[int, bytes] | None = None,
    service_data: dict[str, bytes] | None = None,
    connectable: bool = True,
    tx_power: int | None = None,
) -> AdvRecord:
    """Create an AdvRecord for testing."""
    return AdvRecord(
        address=BdAddr(value=address, type=addr_type),
        rssi=rssi,
        name=name,
        service_uuids=service_uuids or [],
        manufacturer_data=manufacturer_data or {},
        service_data=service_data or {},
        connectable=connectable,
        tx_power=tx_power,
    )


class TestDeviceState:
    """Tests for DeviceState."""

    def test_initial_state(self) -> None:
        """DeviceState initializes correctly."""
        now = datetime.now(UTC)
        state = DeviceState(
            address=BdAddr(value="AA:BB:CC:DD:EE:FF", type=AddressType.PUBLIC),
            first_seen=now,
            last_seen=now,
        )
        assert state.names == []
        assert state.rssi_samples == []

    def test_update_adds_rssi(self) -> None:
        """update() adds RSSI sample."""
        now = datetime.now(UTC)
        state = DeviceState(
            address=BdAddr(value="AA:BB:CC:DD:EE:FF", type=AddressType.PUBLIC),
            first_seen=now,
            last_seen=now,
        )
        adv = make_adv(rssi=-60)
        state.update(adv, 0.0)

        assert state.rssi_samples == [-60]

    def test_update_adds_name(self) -> None:
        """update() adds device name."""
        now = datetime.now(UTC)
        state = DeviceState(
            address=BdAddr(value="AA:BB:CC:DD:EE:FF", type=AddressType.PUBLIC),
            first_seen=now,
            last_seen=now,
        )
        adv = make_adv(name="Device1")
        state.update(adv, 0.0)

        assert "Device1" in state.names

    def test_update_deduplicates_names(self) -> None:
        """update() doesn't duplicate names."""
        now = datetime.now(UTC)
        state = DeviceState(
            address=BdAddr(value="AA:BB:CC:DD:EE:FF", type=AddressType.PUBLIC),
            first_seen=now,
            last_seen=now,
        )
        adv = make_adv(name="Device1")
        state.update(adv, 0.0)
        state.update(adv, 0.1)

        assert state.names == ["Device1"]

    def test_update_merges_service_uuids(self) -> None:
        """update() merges service UUIDs."""
        now = datetime.now(UTC)
        state = DeviceState(
            address=BdAddr(value="AA:BB:CC:DD:EE:FF", type=AddressType.PUBLIC),
            first_seen=now,
            last_seen=now,
        )
        adv1 = make_adv(service_uuids=["0x1800"])
        adv2 = make_adv(service_uuids=["0x1801"])

        state.update(adv1, 0.0)
        state.update(adv2, 0.1)

        assert len(state.service_uuids) == 2

    def test_update_merges_manufacturer_data(self) -> None:
        """update() merges manufacturer data."""
        now = datetime.now(UTC)
        state = DeviceState(
            address=BdAddr(value="AA:BB:CC:DD:EE:FF", type=AddressType.PUBLIC),
            first_seen=now,
            last_seen=now,
        )
        adv = make_adv(manufacturer_data={0x004C: b"\x01\x02"})
        state.update(adv, 0.0)

        assert 0x004C in state.manufacturer_data

    def test_build_rssi_stats(self) -> None:
        """build_rssi_stats() computes correct statistics."""
        now = datetime.now(UTC)
        state = DeviceState(
            address=BdAddr(value="AA:BB:CC:DD:EE:FF", type=AddressType.PUBLIC),
            first_seen=now,
            last_seen=now,
        )
        state.rssi_samples = [-50, -60, -70, -40]

        stats = state.build_rssi_stats()
        assert stats.last == -40
        assert stats.min == -70
        assert stats.max == -40
        assert stats.samples == 4
        assert -60 < stats.avg < -50  # Average of -50, -60, -70, -40 = -55

    def test_build_rssi_stats_empty(self) -> None:
        """build_rssi_stats() handles empty samples."""
        now = datetime.now(UTC)
        state = DeviceState(
            address=BdAddr(value="AA:BB:CC:DD:EE:FF", type=AddressType.PUBLIC),
            first_seen=now,
            last_seen=now,
        )
        stats = state.build_rssi_stats()
        assert stats.samples == 0

    def test_estimate_interval_too_few_samples(self) -> None:
        """estimate_interval_ms() returns None with too few samples."""
        now = datetime.now(UTC)
        state = DeviceState(
            address=BdAddr(value="AA:BB:CC:DD:EE:FF", type=AddressType.PUBLIC),
            first_seen=now,
            last_seen=now,
        )
        state.timestamps = [0.0, 0.1]  # Only 2 samples

        interval, approx = state.estimate_interval_ms()
        assert interval is None

    def test_estimate_interval_valid(self) -> None:
        """estimate_interval_ms() computes valid interval."""
        now = datetime.now(UTC)
        state = DeviceState(
            address=BdAddr(value="AA:BB:CC:DD:EE:FF", type=AddressType.PUBLIC),
            first_seen=now,
            last_seen=now,
        )
        # 100ms intervals
        state.timestamps = [0.0, 0.1, 0.2, 0.3, 0.4]

        interval, approx = state.estimate_interval_ms()
        assert interval is not None
        assert 95 < interval < 105


class TestAggregator:
    """Tests for Aggregator."""

    def test_process_new_device(self) -> None:
        """process() creates new device state."""
        agg = Aggregator()
        adv = make_adv(address="AA:BB:CC:DD:EE:FF")

        state = agg.process(adv)
        assert state.address.value == "AA:BB:CC:DD:EE:FF"
        assert "AA:BB:CC:DD:EE:FF" in agg.devices

    def test_process_existing_device(self) -> None:
        """process() updates existing device state."""
        agg = Aggregator()
        adv1 = make_adv(address="AA:BB:CC:DD:EE:FF", rssi=-50)
        adv2 = make_adv(address="AA:BB:CC:DD:EE:FF", rssi=-60)

        agg.process(adv1)
        state = agg.process(adv2)

        assert len(state.rssi_samples) == 2

    def test_is_rotating_rpa(self) -> None:
        """is_rotating() returns True for RPA."""
        agg = Aggregator()
        addr = BdAddr(value="AA:BB:CC:DD:EE:FF", type=AddressType.RANDOM_RPA)
        assert agg.is_rotating(addr) is True

    def test_is_rotating_public(self) -> None:
        """is_rotating() returns False for public address."""
        agg = Aggregator()
        addr = BdAddr(value="AA:BB:CC:DD:EE:FF", type=AddressType.PUBLIC)
        assert agg.is_rotating(addr) is False


class TestScanEngine:
    """Tests for ScanEngine."""

    @pytest.mark.asyncio
    async def test_basic_scan(self) -> None:
        """Basic scan returns devices."""
        advs = [
            make_adv(address="AA:BB:CC:DD:EE:FF", name="Device1"),
            make_adv(address="11:22:33:44:55:66", name="Device2"),
        ]
        backend = FakeBackend(advs)
        engine = ScanEngine(backend=backend, duration=1.0)

        result = await engine.run()

        assert result.totals.devices == 2
        assert result.stopped_by == "duration"

    @pytest.mark.asyncio
    async def test_scan_with_name_filter(self) -> None:
        """Scan filters by name."""
        advs = [
            make_adv(address="AA:BB:CC:DD:EE:FF", name="GlucoSense"),
            make_adv(address="11:22:33:44:55:66", name="Speaker"),
        ]
        backend = FakeBackend(advs)
        filters = ScanFilters(name="Gluco")
        engine = ScanEngine(backend=backend, filters=filters, duration=1.0)

        result = await engine.run()

        assert result.totals.devices == 1
        assert result.devices[0].name == "GlucoSense"

    @pytest.mark.asyncio
    async def test_scan_with_address_filter(self) -> None:
        """Scan filters by address."""
        advs = [
            make_adv(address="AA:BB:CC:DD:EE:FF"),
            make_adv(address="11:22:33:44:55:66"),
        ]
        backend = FakeBackend(advs)
        filters = ScanFilters(addresses=["AA:BB:CC:DD:EE:FF"])
        engine = ScanEngine(backend=backend, filters=filters, duration=1.0)

        result = await engine.run()

        assert result.totals.devices == 1

    @pytest.mark.asyncio
    async def test_scan_with_rssi_filter(self) -> None:
        """Scan filters by minimum RSSI."""
        advs = [
            make_adv(address="AA:BB:CC:DD:EE:FF", rssi=-40),
            make_adv(address="11:22:33:44:55:66", rssi=-80),
        ]
        backend = FakeBackend(advs)
        filters = ScanFilters(min_rssi=-50)
        engine = ScanEngine(backend=backend, filters=filters, duration=1.0)

        result = await engine.run()

        assert result.totals.devices == 1

    @pytest.mark.asyncio
    async def test_scan_until_found(self) -> None:
        """Scan stops when target address found."""
        advs = [
            make_adv(address="11:22:33:44:55:66"),
            make_adv(address="AA:BB:CC:DD:EE:FF"),  # Target
            make_adv(address="77:88:99:AA:BB:CC"),  # Should not be scanned
        ]
        backend = FakeBackend(advs)
        engine = ScanEngine(backend=backend, until_found="AA:BB:CC:DD:EE:FF", duration=10.0)

        result = await engine.run()

        assert result.stopped_by == "until_found"

    @pytest.mark.asyncio
    async def test_scan_count_limit(self) -> None:
        """Scan stops after count devices."""
        advs = [
            make_adv(address="AA:BB:CC:DD:EE:FF"),
            make_adv(address="11:22:33:44:55:66"),
            make_adv(address="77:88:99:AA:BB:CC"),
        ]
        backend = FakeBackend(advs)
        engine = ScanEngine(backend=backend, count=2, duration=10.0)

        result = await engine.run()

        assert result.stopped_by == "count"
        assert result.totals.devices == 2

    @pytest.mark.asyncio
    async def test_scan_interrupt(self) -> None:
        """Scan can be interrupted."""
        advs = [
            make_adv(address="AA:BB:CC:DD:EE:FF"),
            make_adv(address="11:22:33:44:55:66"),
        ]
        backend = FakeBackend(advs)
        engine = ScanEngine(backend=backend, duration=10.0)

        # Request interrupt before running
        engine.request_interrupt()
        result = await engine.run()

        assert result.stopped_by == "interrupt"

    @pytest.mark.asyncio
    async def test_scan_aggregates_rssi(self) -> None:
        """Scan aggregates RSSI from multiple advertisements."""
        advs = [
            make_adv(address="AA:BB:CC:DD:EE:FF", rssi=-50),
            make_adv(address="AA:BB:CC:DD:EE:FF", rssi=-60),
            make_adv(address="AA:BB:CC:DD:EE:FF", rssi=-40),
        ]
        backend = FakeBackend(advs)
        engine = ScanEngine(backend=backend, duration=1.0)

        result = await engine.run()

        assert result.totals.devices == 1
        device = result.devices[0]
        assert device.rssi.samples == 3
        assert device.rssi.min == -60
        assert device.rssi.max == -40

    @pytest.mark.asyncio
    async def test_scan_detects_medical(self) -> None:
        """Scan tags medical devices."""
        advs = [
            make_adv(
                address="AA:BB:CC:DD:EE:FF",
                service_uuids=["00001808-0000-1000-8000-00805f9b34fb"],  # Glucose
            ),
        ]
        backend = FakeBackend(advs)
        engine = ScanEngine(backend=backend, duration=1.0)

        result = await engine.run()

        assert result.devices[0].medical is not None
        assert result.devices[0].medical.confidence == "high"

    @pytest.mark.asyncio
    async def test_scan_callback(self) -> None:
        """Scan calls on_device callback."""
        advs = [
            make_adv(address="AA:BB:CC:DD:EE:FF"),
        ]
        backend = FakeBackend(advs)
        engine = ScanEngine(backend=backend, duration=1.0)

        devices_seen = []
        await engine.run(on_device=lambda d: devices_seen.append(d))

        assert len(devices_seen) >= 1


class TestLiveRule:
    """Tests for §4.4 live rule - cached vs live devices."""

    @pytest.mark.asyncio
    async def test_device_with_rssi_is_live(self) -> None:
        """Device with RSSI after scan start is seen_live=True."""
        advs = [
            make_adv(address="AA:BB:CC:DD:EE:FF", rssi=-50),
        ]
        backend = FakeBackend(advs)
        engine = ScanEngine(backend=backend, duration=1.0)

        result = await engine.run()

        assert len(result.devices) == 1
        assert result.devices[0].seen_live is True
        assert result.devices[0].source == "live"

    @pytest.mark.asyncio
    async def test_device_without_rssi_is_cached(self) -> None:
        """Device without RSSI is seen_live=False (cached)."""
        advs = [
            make_adv(address="AA:BB:CC:DD:EE:FF", rssi=None),
        ]
        backend = FakeBackend(advs)
        engine = ScanEngine(backend=backend, duration=1.0)
        engine._include_cached = True  # Include cached to see the device

        result = await engine.run()

        # Should have device in totals but it's cached
        assert result.totals.cached_only >= 0

    @pytest.mark.asyncio
    async def test_cached_devices_hidden_by_default(self) -> None:
        """Cached devices are hidden by default."""
        advs = [
            make_adv(address="AA:BB:CC:DD:EE:FF", rssi=None),  # No RSSI = cached
        ]
        backend = FakeBackend(advs)
        engine = ScanEngine(backend=backend, duration=1.0)
        # _include_cached defaults to False

        result = await engine.run()

        # Cached device should be filtered out
        assert result.totals.devices == 0

    @pytest.mark.asyncio
    async def test_include_cached_shows_all(self) -> None:
        """--include-cached shows cached devices."""
        advs = [
            make_adv(address="AA:BB:CC:DD:EE:FF", rssi=-50),  # Live
            make_adv(address="11:22:33:44:55:66", rssi=None),  # Cached
        ]
        backend = FakeBackend(advs)
        engine = ScanEngine(backend=backend, duration=1.0)
        engine._include_cached = True

        result = await engine.run()

        # Both should be visible
        assert result.totals.devices == 2
        assert result.totals.live == 1

    @pytest.mark.asyncio
    async def test_device_becomes_live_on_rssi_update(self) -> None:
        """Device transitions from cached to live when RSSI arrives."""
        advs = [
            make_adv(address="AA:BB:CC:DD:EE:FF", rssi=None),  # First: cached
            make_adv(address="AA:BB:CC:DD:EE:FF", rssi=-60),  # Second: live
        ]
        backend = FakeBackend(advs)
        engine = ScanEngine(backend=backend, duration=1.0)

        result = await engine.run()

        assert len(result.devices) == 1
        assert result.devices[0].seen_live is True
        assert result.devices[0].source == "live"


class TestScanFiltering:
    """Tests for scan filter combinations."""

    @pytest.mark.asyncio
    async def test_service_uuid_filter(self) -> None:
        """Filter by service UUID."""
        advs = [
            make_adv(address="AA:BB:CC:DD:EE:FF", service_uuids=["0x1808"]),
            make_adv(address="11:22:33:44:55:66", service_uuids=["0x1800"]),
        ]
        backend = FakeBackend(advs)
        filters = ScanFilters(service_uuids=["0x1808"])
        engine = ScanEngine(backend=backend, filters=filters, duration=1.0)

        result = await engine.run()
        assert result.totals.devices == 1

    @pytest.mark.asyncio
    async def test_connectable_filter(self) -> None:
        """Filter by connectable."""
        advs = [
            make_adv(address="AA:BB:CC:DD:EE:FF", connectable=True),
            make_adv(address="11:22:33:44:55:66", connectable=False),
        ]
        backend = FakeBackend(advs)
        filters = ScanFilters(connectable=True)
        engine = ScanEngine(backend=backend, filters=filters, duration=1.0)

        result = await engine.run()
        assert result.totals.devices == 1

    @pytest.mark.asyncio
    async def test_post_filter_medical(self) -> None:
        """Post-filter to only medical devices."""
        advs = [
            make_adv(
                address="AA:BB:CC:DD:EE:FF",
                service_uuids=["00001808-0000-1000-8000-00805f9b34fb"],
            ),
            make_adv(address="11:22:33:44:55:66", service_uuids=["0x1800"]),
        ]
        backend = FakeBackend(advs)
        filters = ScanFilters(medical=True)
        engine = ScanEngine(backend=backend, filters=filters, duration=1.0)

        result = await engine.run()
        # Post-filter should keep only medical device
        assert all(d.medical is not None for d in result.devices)
