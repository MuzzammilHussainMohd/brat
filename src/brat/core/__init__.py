"""BRAT core infrastructure.

This package provides the foundational infrastructure:
- Context: Run context with config, backend, evidence, safety
- Config: TOML configuration loading
- Safety: Action levels, scope checking, audit logging
- Evidence: Run directory and artifact storage
- Errors: Error hierarchy with stable codes
"""

from .config import BratConfig
from .context import RunContext, create_context
from .errors import (
    AdapterError,
    BratError,
    ExitCode,
    PermissionError,
    ProtocolError,
    SafetyError,
    TargetError,
    UsageError,
)
from .evidence import EvidenceStore, generate_run_id
from .safety import ActionLevel, AuditLog, SafetyGate, Scope

__all__ = [
    # Context
    "RunContext",
    "create_context",
    # Config
    "BratConfig",
    # Safety
    "ActionLevel",
    "SafetyGate",
    "Scope",
    "AuditLog",
    # Evidence
    "EvidenceStore",
    "generate_run_id",
    # Errors
    "BratError",
    "UsageError",
    "AdapterError",
    "PermissionError",
    "TargetError",
    "SafetyError",
    "ProtocolError",
    "ExitCode",
]
