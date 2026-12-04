"""Legacy command shims.

Provides backward compatibility for existing commands by wrapping
them with the new Typer CLI interface.

The original argparse-based commands are preserved and can still
be called directly, but these shims allow them to be invoked through
the unified Typer CLI.
"""

from __future__ import annotations

from typing import Any

# Legacy commands that will be shimmed
LEGACY_COMMANDS = [
    "scan",
    "enumerate",
    "posture",
    "clone",
    "impersonate",
    "inject",
    "drive",
    "profiles",
    "protocol",
    "score",
    "learn",
]


def register_legacy_commands() -> None:
    """Register legacy commands with the Typer CLI.

    This is called during CLI initialization to make legacy commands
    available alongside the new command implementations.
    """
    # Import here to avoid circular imports
    from ...cli.app import app

    # For now, legacy commands are accessed via the old entry point
    # Full migration will wrap each command individually
    pass
