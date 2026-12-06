"""Legacy command wrappers.

Provides Command implementations for legacy commands so they can be
invoked via brat.api.run() and are listed in the command registry.

Each wrapper:
1. Defines request/result Pydantic models
2. Calls the existing execute(args, console) function
3. Returns CommandOutcome for Envelope wrapping
"""

from __future__ import annotations

# Import all command modules to trigger registration
from . import clone as _clone
from . import doctor as _doctor
from . import drive as _drive
from . import enumerate as _enumerate
from . import impersonate as _impersonate
from . import inject as _inject
from . import learn as _learn
from . import posture as _posture
from . import profiles as _profiles
from . import protocol as _protocol
from . import score as _score

# Note: scan is now in commands/scan_cmd.py (SPEC-01), not legacy

# Suppress unused import warnings
__all__ = [
    "_doctor",
    "_enumerate",
    "_posture",
    "_clone",
    "_impersonate",
    "_inject",
    "_drive",
    "_profiles",
    "_protocol",
    "_score",
    "_learn",
]

# Legacy commands now registered (scan moved to SPEC-01)
LEGACY_COMMANDS = [
    "doctor",
    "enum",
    "posture",
    "clone",
    "impersonate",
    "inject",
    "drive",
    "profiles.list",
    "profiles.show",
    "profiles.validate",
    "protocol.infer",
    "protocol.decode",
    "protocol.synth",
    "score",
    "learn.evidence",
    "learn.score-evidence",
    "learn.run",
]
