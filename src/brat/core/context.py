"""Run context: configuration, backend factory, evidence store, safety.

Every command receives a RunContext that provides:
- Configuration
- Backend factory (creates the appropriate RadioBackend)
- Evidence store (run directory management)
- Safety gate (action level checking)
- Audit log
- Clock (for testing)
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable, Protocol

from .config import BratConfig
from .errors import ADAPTER_NOT_FOUND, AdapterError
from .evidence import EvidenceStore, generate_run_id
from .safety import ActionLevel, AuditLog, SafetyGate, Scope

if TYPE_CHECKING:
    from ..backends.base import RadioBackend
    from ..model.adapter import AdapterInfo


class Clock(Protocol):
    """Clock protocol for time operations (supports testing)."""

    def now(self) -> datetime: ...


class SystemClock:
    """Real system clock."""

    def now(self) -> datetime:
        return datetime.now(timezone.utc)


class BackendFactory(Protocol):
    """Factory for creating radio backends."""

    def create(
        self,
        backend_type: str,
        adapter: "AdapterInfo | None" = None,
        replay_path: Path | None = None,
    ) -> "RadioBackend": ...


class RunContext:
    """Context for a single BRAT command execution.

    Provides access to configuration, backend, evidence storage, safety gates,
    and audit logging. Commands receive this and should not access global state.
    """

    def __init__(
        self,
        config: BratConfig | None = None,
        backend_factory: BackendFactory | None = None,
        evidence: EvidenceStore | None = None,
        safety: SafetyGate | None = None,
        audit: AuditLog | None = None,
        clock: Clock | None = None,
        run_id: str | None = None,
        adapter_id: str | None = None,
        backend_type: str = "bluez",
        replay_path: Path | None = None,
        dry_run: bool = False,
        allow_modify: bool = False,
    ) -> None:
        self._config = config or BratConfig.load()
        self._backend_factory = backend_factory
        self._run_id = run_id or generate_run_id()
        self._clock = clock or SystemClock()
        self._adapter_id = adapter_id
        self._backend_type = backend_type
        self._replay_path = replay_path

        # Build safety gate from config
        scope = self._config.scope
        self._safety = safety or SafetyGate(
            scope=scope,
            allow_modify=allow_modify,
            dry_run=dry_run,
        )

        # Build evidence store
        self._evidence = evidence or EvidenceStore(self._run_id)

        # Build audit log
        self._audit = audit or AuditLog()

        # Cached backend and adapter
        self._backend: "RadioBackend | None" = None
        self._adapter: "AdapterInfo | None" = None

    @property
    def config(self) -> BratConfig:
        """Current configuration."""
        return self._config

    @property
    def run_id(self) -> str:
        """Unique identifier for this run."""
        return self._run_id

    @property
    def evidence(self) -> EvidenceStore:
        """Evidence store for this run."""
        return self._evidence

    @property
    def safety(self) -> SafetyGate:
        """Safety gate for action-level checks."""
        return self._safety

    @property
    def audit(self) -> AuditLog:
        """Audit log for CONFIGURE and MODIFY actions."""
        return self._audit

    def now(self) -> datetime:
        """Current time (via clock for testability)."""
        return self._clock.now()

    def log(self, message: str, level: str = "INFO") -> None:
        """Log a message to the run's log file."""
        self._evidence.log(message, level)

    def check_safety(
        self,
        level: ActionLevel,
        target_address: str | None = None,
        target_name: str | None = None,
        target_profile: str | None = None,
    ) -> None:
        """Check if an action is allowed by the safety gate.

        Raises SafetyError if the action is not allowed.
        """
        self._safety.check(level, target_address, target_name, target_profile)

    def audit_action(
        self,
        command: str,
        level: ActionLevel,
        target: str | None = None,
        summary: str = "",
        details: dict[str, Any] | None = None,
    ) -> None:
        """Log an action to the audit log."""
        adapter_id = self._adapter.stable_id if self._adapter else self._adapter_id
        self._audit.log(
            run_id=self._run_id,
            command=command,
            level=level,
            target=target,
            adapter=adapter_id,
            summary=summary,
            details=details,
        )

    async def get_backend(self) -> "RadioBackend":
        """Get or create the radio backend for this run.

        The backend is cached - subsequent calls return the same instance.
        """
        if self._backend is not None:
            return self._backend

        if self._backend_factory is None:
            # Lazy import to avoid loading bleak/bumble at startup
            from ..backends import create_backend

            self._backend_factory = _DefaultBackendFactory()

        # Resolve adapter if specified
        adapter = await self._resolve_adapter() if self._adapter_id else None

        self._backend = self._backend_factory.create(
            self._backend_type,
            adapter=adapter,
            replay_path=self._replay_path,
        )
        await self._backend.open(adapter)
        return self._backend

    async def _resolve_adapter(self) -> "AdapterInfo":
        """Resolve the adapter from the specified ID."""
        from ..hw.adapters import discover_adapters

        adapters = await discover_adapters()

        # Try to match by alias in config
        if self._adapter_id:
            alias_config = self._config.get_adapter_by_alias(self._adapter_id)
            if alias_config:
                for adapter in adapters:
                    if adapter.stable_id == alias_config.stable_id:
                        self._adapter = adapter
                        return adapter

            # Try to match by stable_id directly
            for adapter in adapters:
                if adapter.stable_id == self._adapter_id:
                    self._adapter = adapter
                    return adapter

            # Try to match by hci index
            for adapter in adapters:
                if adapter.index == self._adapter_id:
                    self._adapter = adapter
                    return adapter

            raise ADAPTER_NOT_FOUND

        # No adapter specified - use first available
        if not adapters:
            from .errors import NO_ADAPTER
            raise NO_ADAPTER

        self._adapter = adapters[0]
        return self._adapter

    async def close(self) -> None:
        """Clean up resources."""
        if self._backend is not None:
            await self._backend.close()
            self._backend = None


class _DefaultBackendFactory:
    """Default backend factory using lazy imports."""

    def create(
        self,
        backend_type: str,
        adapter: "AdapterInfo | None" = None,
        replay_path: Path | None = None,
    ) -> "RadioBackend":
        if backend_type == "replay":
            from ..backends.replay import ReplayBackend

            if replay_path is None:
                raise ValueError("replay backend requires replay_path")
            return ReplayBackend(replay_path)

        if backend_type == "virtual":
            from ..backends.virtual import VirtualBackend

            return VirtualBackend()

        # Default to bluez
        from ..backends.bluez import BlueZBackend

        return BlueZBackend()


def create_context(
    config_path: Path | None = None,
    adapter: str | None = None,
    backend: str = "bluez",
    replay: Path | None = None,
    dry_run: bool = False,
    allow_modify: bool = False,
    store: bool = True,
) -> RunContext:
    """Create a RunContext from CLI options.

    This is the main entry point for creating a context from command-line args.
    """
    config = BratConfig.load(config_path)

    run_id = generate_run_id()
    evidence = EvidenceStore(run_id, enabled=store)

    return RunContext(
        config=config,
        evidence=evidence,
        run_id=run_id,
        adapter_id=adapter,
        backend_type=backend,
        replay_path=replay,
        dry_run=dry_run,
        allow_modify=allow_modify,
    )
