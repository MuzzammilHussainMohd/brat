"""Hardware module for adapter discovery and diagnostics."""

from .adapters import (
    discover_adapters,
    get_adapter_by_id,
    wait_for_adapter,
)
from .doctor import (
    CheckResult,
    CheckStatus,
    DiagnosticsReport,
    run_diagnostics,
)

__all__ = [
    # Adapter discovery
    "discover_adapters",
    "get_adapter_by_id",
    "wait_for_adapter",
    # Diagnostics
    "run_diagnostics",
    "DiagnosticsReport",
    "CheckResult",
    "CheckStatus",
]
