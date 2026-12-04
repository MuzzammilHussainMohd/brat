"""BRAT radio backends.

Three backends are available:
- BlueZ: Real hardware via bleak (default)
- Replay: Recorded sessions for testing
- Virtual: Bumble virtual controller for hardware-free testing
"""

from pathlib import Path
from typing import TYPE_CHECKING

from .base import Capability, Connection, RadioBackend, SessionRecorder

if TYPE_CHECKING:
    from ..model.adapter import AdapterInfo


def create_backend(
    backend_type: str,
    adapter: "AdapterInfo | None" = None,
    replay_path: Path | None = None,
    recorder: SessionRecorder | None = None,
) -> RadioBackend:
    """Create a radio backend by type.

    Args:
        backend_type: "bluez", "replay", or "virtual"
        adapter: Adapter to use (BlueZ only)
        replay_path: Path to session file (Replay only)
        recorder: Session recorder (BlueZ only)

    Returns:
        Configured backend instance
    """
    if backend_type == "replay":
        from .replay import ReplayBackend

        if replay_path is None:
            raise ValueError("replay backend requires replay_path")
        return ReplayBackend(replay_path)

    if backend_type == "virtual":
        from .virtual import VirtualBackend

        return VirtualBackend()

    # Default to bluez
    from .bluez import BlueZBackend

    return BlueZBackend(recorder=recorder)


__all__ = [
    "Capability",
    "Connection",
    "RadioBackend",
    "SessionRecorder",
    "create_backend",
]


def _verify_protocol_compliance() -> None:
    """Verify backend classes satisfy RadioBackend Protocol.

    This runs at module import time and is also checked by mypy --strict.
    """
    from .bluez import BlueZBackend
    from .replay import ReplayBackend
    from .virtual import VirtualBackend

    _bluez: RadioBackend = BlueZBackend()
    _replay: RadioBackend = ReplayBackend(Path("/dev/null"))
    _virtual: RadioBackend = VirtualBackend()

    del _bluez, _replay, _virtual


_verify_protocol_compliance()
