"""BRAT voice and attitude lines.

§11: All bratty attitude lines live here. Plain mode and JSON
suppress them entirely. TTY banner on help/doctor only.

The accent color is [cyan] for highlights, [magenta] for BRAT's voice.
"""

from __future__ import annotations

import os
import random
import sys

# =============================================================================
# Theme colors
# =============================================================================

ACCENT = "cyan"
VOICE = "magenta"
SUCCESS = "green"
WARNING = "yellow"
ERROR = "red"
DIM = "dim"

# =============================================================================
# Banner
# =============================================================================

BANNER = r"""
 ____  ____      _  _____
| __ )|  _ \    / \|_   _|
|  _ \| |_) |  / _ \ | |
| |_) |  _ <  / ___ \| |
|____/|_| \_\/_/   \_\_|
"""

TAGLINE = "BLE Recon & Attack Toolkit"

# =============================================================================
# Version / startup quips
# =============================================================================

VERSION_QUIPS = [
    "scanning for trouble",
    "ready to cause some interference",
    "bluetooth? more like blue-tooth-and-claw",
    "making radios nervous since 2024",
    "your friendly neighborhood BLE menace",
]

# =============================================================================
# Doctor quips
# =============================================================================

DOCTOR_ALL_GOOD = [
    "looking healthy! time to cause trouble.",
    "all systems go. let's make some noise.",
    "you're cleared for mischief.",
    "ready to rumble.",
]

DOCTOR_PROBLEMS = [
    "we've got some issues to sort out.",
    "not quite ready for prime time.",
    "few things need attention first.",
    "some assembly required.",
]

DOCTOR_NO_ADAPTERS = [
    "no ears to listen with!",
    "where's my radio?!",
    "plug in an adapter, human.",
    "can't snoop without hardware.",
]

# =============================================================================
# Scan quips
# =============================================================================

SCAN_START = [
    "listening for whispers in the radio...",
    "ears perked, antenna twitching...",
    "let's see who's chatty today...",
    "time to eavesdrop on some peripherals...",
]

SCAN_FOUND = [
    "found you!",
    "oh hello there...",
    "gotcha!",
    "peek-a-boo!",
]

SCAN_DONE = [
    "that's the neighborhood.",
    "done snooping (for now).",
    "radio silence. for now.",
    "my work here is done.",
]

# =============================================================================
# Connect quips
# =============================================================================

CONNECT_START = [
    "sliding into their DMs...",
    "extending a friendly paw...",
    "knocking on their door...",
]

CONNECT_SUCCESS = [
    "we're in!",
    "they said yes!",
    "access granted.",
    "new friend acquired.",
]

CONNECT_FAIL = [
    "left on read.",
    "rejected!",
    "they're playing hard to get.",
    "connection denied.",
]

# =============================================================================
# Enumerate quips
# =============================================================================

ENUM_START = [
    "let's see what they've got...",
    "inventory time!",
    "time to go through their stuff...",
]

ENUM_DONE = [
    "catalogued!",
    "that's everything they're sharing.",
    "inventory complete.",
]

# =============================================================================
# Error quips
# =============================================================================

ERROR_GENERIC = [
    "well that didn't work.",
    "oops.",
    "not my finest moment.",
    "blame the hardware.",
]

# =============================================================================
# Empty state quips
# =============================================================================

EMPTY_SCAN = [
    "nothing out there. too quiet.",
    "radio silence. suspicious.",
    "either everyone's hiding or the adapter's sulking.",
]

EMPTY_ADAPTERS = [
    "no adapters found. plug something in!",
    "where's my hardware?",
    "can't do much without an antenna.",
]

EMPTY_RUNS = [
    "no runs yet. go make some trouble first.",
    "clean slate. time to fill it up.",
]

# =============================================================================
# Helpers
# =============================================================================


def quip(category: list[str]) -> str:
    """Pick a random quip from a category."""
    return random.choice(category)


def is_plain_mode() -> bool:
    """Check if plain mode is active (no color, no attitude)."""
    if os.environ.get("NO_COLOR", "") != "":
        return True
    if os.environ.get("BRAT_PLAIN", "") != "":
        return True
    return False


def is_tty() -> bool:
    """Check if stdout is a TTY."""
    return sys.stdout.isatty()


def should_show_banner() -> bool:
    """Banner shows only on TTY and not in plain mode."""
    return is_tty() and not is_plain_mode()


def should_show_attitude() -> bool:
    """Attitude lines show only on TTY and not in plain mode."""
    return is_tty() and not is_plain_mode()


def banner_text(version: str) -> str:
    """Generate the startup banner."""
    if not should_show_banner():
        return f"BRAT v{version} - {TAGLINE}"

    lines = [
        f"[{ACCENT}]{BANNER.strip()}[/{ACCENT}]",
        f"  v{version} - {TAGLINE}",
        f"  [{VOICE}]{quip(VERSION_QUIPS)}[/{VOICE}]",
    ]
    return "\n".join(lines)


def attitude(message: str, category: list[str] | None = None) -> str:
    """Add attitude to a message if appropriate.

    If category is provided, appends a random quip.
    """
    if not should_show_attitude():
        return message
    if category:
        return f"{message} [{VOICE}]{quip(category)}[/{VOICE}]"
    return message


def doctor_summary(all_good: bool, tier: int) -> str:
    """Generate doctor summary with attitude."""
    if not should_show_attitude():
        if all_good:
            return f"Tier {tier}: all checks passed"
        return f"Tier {tier}: some issues found"

    if all_good:
        return f"[{SUCCESS}]Tier {tier}[/{SUCCESS}]: [{VOICE}]{quip(DOCTOR_ALL_GOOD)}[/{VOICE}]"
    return f"[{WARNING}]Tier {tier}[/{WARNING}]: [{VOICE}]{quip(DOCTOR_PROBLEMS)}[/{VOICE}]"


def error_with_hint(message: str, hint: str | None = None) -> tuple[str, str | None]:
    """Format error message with optional hint."""
    if is_plain_mode():
        return message, hint
    formatted = f"[{ERROR}]error:[/{ERROR}] {message}"
    hint_formatted = f"[{DIM}]hint:[/{DIM}] {hint}" if hint else None
    return formatted, hint_formatted


def empty_state(category: list[str]) -> str:
    """Generate empty state message with attitude."""
    if not should_show_attitude():
        return category[0].split(".")[0]  # First sentence, no attitude
    return f"[{DIM}]{quip(category)}[/{DIM}]"
