"""Coverage tests for brat/core/context.py.

Target: ≥85% coverage on context module.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from brat.core.config import AdapterConfig, BratConfig
from brat.core.context import (
    RunContext,
    SystemClock,
    create_context,
)
from brat.core.safety import ActionLevel, Scope


class FakeClock:
    """Fake clock for testing."""

    def __init__(self, fixed_time: datetime) -> None:
        self._time = fixed_time

    def now(self) -> datetime:
        return self._time


class FakeBackend:
    """Fake backend for testing."""

    def __init__(self) -> None:
        self.opened = False
        self.closed = False

    async def open(self, adapter=None) -> None:
        self.opened = True

    async def close(self) -> None:
        self.closed = True


class FakeBackendFactory:
    """Fake backend factory for testing."""

    def __init__(self, backend: FakeBackend) -> None:
        self._backend = backend

    def create(
        self,
        backend_type: str,
        adapter: Any = None,
        replay_path: Path | None = None,
    ) -> FakeBackend:
        return self._backend


class TestSystemClock:
    """Tests for SystemClock."""

    def test_now_returns_datetime(self) -> None:
        """SystemClock.now() returns UTC datetime."""
        clock = SystemClock()
        now = clock.now()
        assert isinstance(now, datetime)
        assert now.tzinfo == UTC


class TestRunContextBasic:
    """Tests for RunContext basic properties."""

    def test_default_construction(self, tmp_path: Path) -> None:
        """Default construction uses sensible defaults."""
        config_path = tmp_path / "config.toml"
        config = BratConfig.load(config_path)

        ctx = RunContext(config=config)
        assert ctx.config is config
        assert ctx.run_id is not None
        assert ctx.evidence is not None
        assert ctx.safety is not None
        assert ctx.audit is not None

    def test_custom_clock(self) -> None:
        """Custom clock is used for time operations."""
        fixed_time = datetime(2024, 1, 1, 12, 0, 0, tzinfo=UTC)
        clock = FakeClock(fixed_time)
        ctx = RunContext(clock=clock)

        assert ctx.now() == fixed_time

    def test_custom_run_id(self) -> None:
        """Custom run_id is preserved."""
        ctx = RunContext(run_id="test-run-123")
        assert ctx.run_id == "test-run-123"

    def test_log_delegates_to_evidence(self) -> None:
        """log() delegates to evidence store."""
        evidence = MagicMock()
        ctx = RunContext(evidence=evidence)

        ctx.log("test message", level="DEBUG")
        evidence.log.assert_called_once_with("test message", "DEBUG")


class TestRunContextSafety:
    """Tests for RunContext safety operations."""

    def test_check_safety_allows_observe(self) -> None:
        """check_safety allows OBSERVE actions."""
        from brat.core.safety import SafetyGate

        safety = SafetyGate(scope=Scope(), allow_modify=True)
        ctx = RunContext(safety=safety)

        # Should not raise for OBSERVE
        ctx.check_safety(ActionLevel.OBSERVE)

    def test_audit_action(self) -> None:
        """audit_action records to audit log."""
        ctx = RunContext(run_id="test-run")

        # Just exercise the method - audit is internal
        ctx.audit_action(
            command="scan",
            level=ActionLevel.OBSERVE,
            target="AA:BB:CC:DD:EE:FF",
            summary="Scanned device",
            details={"rssi": -50},
        )


class TestRunContextBackend:
    """Tests for RunContext backend operations."""

    @pytest.mark.asyncio
    async def test_get_backend_caches(self) -> None:
        """get_backend returns same instance."""
        fake_backend = FakeBackend()
        factory = FakeBackendFactory(fake_backend)
        ctx = RunContext(backend_factory=factory)

        backend1 = await ctx.get_backend()
        backend2 = await ctx.get_backend()

        assert backend1 is backend2
        assert fake_backend.opened

    @pytest.mark.asyncio
    async def test_close_closes_backend(self) -> None:
        """close() closes the backend."""
        fake_backend = FakeBackend()
        factory = FakeBackendFactory(fake_backend)
        ctx = RunContext(backend_factory=factory)

        await ctx.get_backend()
        await ctx.close()

        assert fake_backend.closed

    @pytest.mark.asyncio
    async def test_close_no_backend_noop(self) -> None:
        """close() without backend is noop."""
        ctx = RunContext()
        await ctx.close()  # Should not raise


class TestRunContextResolveAdapter:
    """Tests for adapter resolution."""

    @pytest.mark.asyncio
    async def test_resolve_by_config_alias(self, tmp_path: Path) -> None:
        """Adapter resolved by config alias."""
        from brat.model.adapter import AdapterInfo
        from brat.model.address import AddressType, BdAddr

        # Setup config with adapter alias
        config = BratConfig()
        config.adapters["my-adapter"] = AdapterConfig(
            stable_id="usb:1234:5678:ABC",
        )

        fake_adapter = AdapterInfo(
            index="hci0",
            stable_id="usb:1234:5678:ABC",
            address=BdAddr(value="AA:BB:CC:DD:EE:FF", type=AddressType.PUBLIC),
            bus="usb",
            powered=True,
        )

        fake_backend = FakeBackend()
        factory = FakeBackendFactory(fake_backend)

        with (
            patch("brat.core.context._DefaultBackendFactory", return_value=factory),
            patch(
                "brat.hw.adapters.discover_adapters",
                new_callable=AsyncMock,
                return_value=[fake_adapter],
            ),
        ):
            ctx = RunContext(
                config=config,
                adapter_id="my-adapter",
                backend_factory=factory,
            )
            await ctx.get_backend()
            assert ctx._adapter is fake_adapter

    @pytest.mark.asyncio
    async def test_resolve_by_stable_id(self) -> None:
        """Adapter resolved by stable_id."""
        from brat.model.adapter import AdapterInfo
        from brat.model.address import AddressType, BdAddr

        fake_adapter = AdapterInfo(
            index="hci0",
            stable_id="usb:1234:5678:ABC",
            address=BdAddr(value="AA:BB:CC:DD:EE:FF", type=AddressType.PUBLIC),
            bus="usb",
            powered=True,
        )

        fake_backend = FakeBackend()
        factory = FakeBackendFactory(fake_backend)

        with patch(
            "brat.hw.adapters.discover_adapters",
            new_callable=AsyncMock,
            return_value=[fake_adapter],
        ):
            ctx = RunContext(
                adapter_id="usb:1234:5678:ABC",
                backend_factory=factory,
            )
            await ctx.get_backend()
            assert ctx._adapter is fake_adapter

    @pytest.mark.asyncio
    async def test_resolve_by_hci_index(self) -> None:
        """Adapter resolved by hci index."""
        from brat.model.adapter import AdapterInfo
        from brat.model.address import AddressType, BdAddr

        fake_adapter = AdapterInfo(
            index="hci0",
            stable_id="usb:1234:5678:ABC",
            address=BdAddr(value="AA:BB:CC:DD:EE:FF", type=AddressType.PUBLIC),
            bus="usb",
            powered=True,
        )

        fake_backend = FakeBackend()
        factory = FakeBackendFactory(fake_backend)

        with patch(
            "brat.hw.adapters.discover_adapters",
            new_callable=AsyncMock,
            return_value=[fake_adapter],
        ):
            ctx = RunContext(
                adapter_id="hci0",
                backend_factory=factory,
            )
            await ctx.get_backend()
            assert ctx._adapter is fake_adapter

    @pytest.mark.asyncio
    async def test_resolve_not_found_raises(self) -> None:
        """Adapter not found raises error."""
        from brat.core.errors import ADAPTER_NOT_FOUND

        fake_backend = FakeBackend()
        factory = FakeBackendFactory(fake_backend)

        with patch(
            "brat.hw.adapters.discover_adapters",
            new_callable=AsyncMock,
            return_value=[],
        ):
            ctx = RunContext(
                adapter_id="nonexistent",
                backend_factory=factory,
            )
            with pytest.raises(type(ADAPTER_NOT_FOUND)):
                await ctx.get_backend()

    @pytest.mark.asyncio
    async def test_no_adapter_id_skips_resolution(self) -> None:
        """When no adapter_id specified, skips adapter resolution."""
        fake_backend = FakeBackend()
        factory = FakeBackendFactory(fake_backend)

        ctx = RunContext(backend_factory=factory)
        await ctx.get_backend()
        # Adapter remains None when no adapter_id specified
        assert ctx._adapter is None


class TestCreateContext:
    """Tests for create_context convenience function."""

    def test_create_context_defaults(self, tmp_path: Path) -> None:
        """create_context with defaults."""
        config_path = tmp_path / "nonexistent.toml"
        ctx = create_context(config_path=config_path)

        assert ctx.config is not None
        assert ctx.run_id is not None

    def test_create_context_with_options(self, tmp_path: Path) -> None:
        """create_context with all options."""
        config_path = tmp_path / "nonexistent.toml"
        ctx = create_context(
            config_path=config_path,
            adapter="hci0",
            backend="replay",
            replay=tmp_path / "session.jsonl",
            dry_run=True,
            allow_modify=True,
            store=False,
        )

        assert ctx._adapter_id == "hci0"
        assert ctx._backend_type == "replay"
        assert ctx._replay_path == tmp_path / "session.jsonl"
        assert ctx._safety.dry_run is True
        assert ctx._safety.allow_modify is True
