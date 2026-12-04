"""Safety model: action levels, scope, gates, and audit logging.

BRAT distinguishes four action levels:
- OBSERVE: Read-only, no gate (doctor, scan, adapter list)
- CONFIGURE: Changes local machine only, logged (adapter setup)
- INTERACT: Connects to target, allowed by default (enum, posture)
- MODIFY: Requires --allow-modify AND target in scope (impersonate, inject, drive)
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from enum import IntEnum
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .errors import OUT_OF_SCOPE, SAFETY_REFUSED, SafetyError

if TYPE_CHECKING:
    from ..model.address import BdAddr


class ActionLevel(IntEnum):
    """Action levels from safest to most impactful."""

    OBSERVE = 0  # Read-only, no gate
    CONFIGURE = 1  # Local machine changes, logged
    INTERACT = 2  # Connects to target, allowed by default
    MODIFY = 3  # Requires --allow-modify + scope check


def _state_dir() -> Path:
    """XDG state directory for BRAT."""
    base = os.environ.get("XDG_STATE_HOME") or (Path.home() / ".local" / "state")
    return Path(base) / "brat"


def _config_dir() -> Path:
    """XDG config directory for BRAT."""
    base = os.environ.get("XDG_CONFIG_HOME") or (Path.home() / ".config")
    return Path(base) / "brat"


RESPONSIBLE_USE_NOTICE = """\
BRAT transmits. Some commands make this machine advertise as, and answer for,
a device it is not. Point it only at hardware you own or have written
authorization to test.

Impersonating a device on a radio you do not control may be unlawful where
you are, regardless of intent. Operating a peripheral that a third party's
phone connects to may intercept their data. You are responsible for scope.

Captured output can contain real identifiers, credentials, and personal data.
Treat anything BRAT writes to disk as sensitive, and scrub it before sharing.
"""


def check_first_use_notice(config_path: Path | None = None) -> bool:
    """Check if the responsible-use notice has been accepted.

    Returns True if accepted, False otherwise.
    """
    marker = (config_path or _config_dir()) / "notice_accepted"
    return marker.exists()


def accept_first_use_notice(config_path: Path | None = None) -> None:
    """Record acceptance of the responsible-use notice."""
    path = (config_path or _config_dir()) / "notice_accepted"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(datetime.now(timezone.utc).isoformat() + "\n")


class Scope:
    """Defines which targets are allowed for MODIFY actions.

    Configured via [scope] in config.toml:
        [scope]
        addresses = ["AA:BB:CC:DD:EE:FF", "11:22:33:*"]
        names = ["MyDevice-*", "Test*"]
        profiles = ["glucosense", "my_device"]
    """

    def __init__(
        self,
        addresses: list[str] | None = None,
        names: list[str] | None = None,
        profiles: list[str] | None = None,
    ) -> None:
        self.addresses = [a.upper() for a in (addresses or [])]
        self.names = names or []
        self.profiles = profiles or []

    def is_empty(self) -> bool:
        """True if no scope is configured."""
        return not (self.addresses or self.names or self.profiles)

    def allows_address(self, address: str) -> bool:
        """Check if an address is in scope."""
        addr = address.upper()
        for pattern in self.addresses:
            if self._match_pattern(pattern.upper(), addr):
                return True
        return False

    def allows_name(self, name: str | None) -> bool:
        """Check if a device name is in scope."""
        if not name:
            return False
        for pattern in self.names:
            if self._match_pattern(pattern, name):
                return True
        return False

    def allows_profile(self, slug: str | None) -> bool:
        """Check if a profile slug is in scope."""
        if not slug:
            return False
        return slug.lower() in [p.lower() for p in self.profiles]

    def allows(
        self,
        address: str | None = None,
        name: str | None = None,
        profile: str | None = None,
    ) -> bool:
        """Check if any of the given identifiers are in scope."""
        if self.is_empty():
            return False
        if address and self.allows_address(address):
            return True
        if name and self.allows_name(name):
            return True
        if profile and self.allows_profile(profile):
            return True
        return False

    @staticmethod
    def _match_pattern(pattern: str, value: str) -> bool:
        """Simple glob matching with * wildcard."""
        import fnmatch

        return fnmatch.fnmatch(value, pattern)


class SafetyGate:
    """Enforces action-level safety checks."""

    def __init__(
        self,
        scope: Scope,
        allow_modify: bool = False,
        dry_run: bool = False,
    ) -> None:
        self.scope = scope
        self.allow_modify = allow_modify
        self.dry_run = dry_run

    def check(
        self,
        level: ActionLevel,
        target_address: str | None = None,
        target_name: str | None = None,
        target_profile: str | None = None,
    ) -> None:
        """Check if an action is allowed. Raises SafetyError if not.

        OBSERVE and CONFIGURE always pass.
        INTERACT passes by default.
        MODIFY requires --allow-modify AND the target to be in scope.
        """
        if level <= ActionLevel.CONFIGURE:
            return

        if level == ActionLevel.INTERACT:
            # INTERACT is allowed by default
            return

        # MODIFY level
        if not self.allow_modify:
            raise SAFETY_REFUSED.with_hint("Pass --allow-modify to enable state-changing actions")

        if not self.scope.allows(
            address=target_address,
            name=target_name,
            profile=target_profile,
        ):
            raise OUT_OF_SCOPE

    def is_dry_run(self) -> bool:
        """True if this is a dry run (actions should describe, not execute)."""
        return self.dry_run


class AuditLog:
    """Append-only audit log for CONFIGURE and MODIFY actions.

    Cannot be disabled - it's the last-resort record of what BRAT did.
    Path: ~/.local/state/brat/audit.jsonl
    """

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or (_state_dir() / "audit.jsonl")

    def log(
        self,
        run_id: str,
        command: str,
        level: ActionLevel,
        target: str | None = None,
        adapter: str | None = None,
        summary: str = "",
        details: dict[str, Any] | None = None,
    ) -> None:
        """Append an audit entry."""
        if level < ActionLevel.CONFIGURE:
            return  # Don't log OBSERVE actions

        entry = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "run_id": run_id,
            "command": command,
            "level": level.name,
            "target": target,
            "adapter": adapter,
            "summary": summary,
        }
        if details:
            entry["details"] = details

        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a") as f:
            f.write(json.dumps(entry) + "\n")
