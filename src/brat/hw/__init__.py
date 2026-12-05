"""Hardware module for adapter discovery, diagnostics, and setup."""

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
from .mgmt import (
    MgmtResult,
    btmgmt_info,
    btmgmt_le,
    btmgmt_name,
    btmgmt_power,
    btmgmt_static_addr,
    is_btmgmt_available,
    parse_btmgmt_info,
)
from .setup import (
    SetupResult,
    check_setup_needed,
    generate_static_addr,
    setup_adapter,
    validate_static_addr,
)
from .tiers import (
    Tier,
    TierAssessment,
    apply_quirks,
    assess_tier,
    get_chipset_name,
    get_known_adapter,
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
    # Management
    "MgmtResult",
    "btmgmt_info",
    "btmgmt_power",
    "btmgmt_static_addr",
    "btmgmt_le",
    "btmgmt_name",
    "is_btmgmt_available",
    "parse_btmgmt_info",
    # Setup
    "SetupResult",
    "setup_adapter",
    "check_setup_needed",
    "generate_static_addr",
    "validate_static_addr",
    # Tiers
    "Tier",
    "TierAssessment",
    "assess_tier",
    "apply_quirks",
    "get_chipset_name",
    "get_known_adapter",
]
