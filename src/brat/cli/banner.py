"""Banner and bratty voice for human output.

BRAT speaks with attitude in human-readable output only.
JSON output is always neutral and professional.
"""

from __future__ import annotations

import random

BANNER = r"""
 ____  ____      _  _____
| __ )|  _ \    / \|_   _|
|  _ \| |_) |  / _ \ | |
| |_) |  _ <  / ___ \| |
|____/|_| \_\/_/   \_\_|
"""

TAGLINE = "BLE Recon & Attack Toolkit"

VERSION_QUIPS = [
    "scanning for trouble",
    "ready to cause some interference",
    "bluetooth? more like blue-tooth-and-claw",
    "making radios nervous since 2024",
    "your friendly neighborhood BLE menace",
]

SCAN_START_QUIPS = [
    "listening for whispers in the radio...",
    "ears perked, antenna twitching...",
    "let's see who's chatty today...",
    "time to eavesdrop on some peripherals...",
]

SCAN_FOUND_QUIPS = [
    "found you!",
    "oh hello there...",
    "gotcha!",
    "peek-a-boo!",
]

SCAN_DONE_QUIPS = [
    "that's the neighborhood.",
    "done snooping (for now).",
    "radio silence. for now.",
    "my work here is done.",
]

CONNECT_START_QUIPS = [
    "sliding into their DMs...",
    "extending a friendly paw...",
    "knocking on their door...",
]

CONNECT_SUCCESS_QUIPS = [
    "we're in!",
    "they said yes!",
    "access granted.",
    "new friend acquired.",
]

CONNECT_FAIL_QUIPS = [
    "left on read.",
    "rejected!",
    "they're playing hard to get.",
    "connection denied.",
]

ENUM_START_QUIPS = [
    "let's see what they've got...",
    "inventory time!",
    "time to go through their stuff...",
]

ENUM_DONE_QUIPS = [
    "catalogued!",
    "that's everything they're sharing.",
    "inventory complete.",
]

ERROR_QUIPS = [
    "well that didn't work.",
    "oops.",
    "not my finest moment.",
    "blame the hardware.",
]

NO_ADAPTERS_QUIPS = [
    "no ears to listen with!",
    "where's my radio?!",
    "plug in an adapter, human.",
    "can't snoop without hardware.",
]


def quip(category: list[str]) -> str:
    """Pick a random quip from a category."""
    return random.choice(category)


def banner_text(version: str, plain: bool = False) -> str:
    """Generate the startup banner."""
    if plain:
        return f"BRAT v{version} - {TAGLINE}"

    lines = [
        BANNER.strip(),
        f"  v{version} - {TAGLINE}",
        f"  {quip(VERSION_QUIPS)}",
    ]
    return "\n".join(lines)


def bratty(message: str, plain: bool = False) -> str:
    """Add bratty flavor to a message (human output only)."""
    if plain:
        return message
    return message


def neutral(message: str) -> str:
    """Return message as-is (for JSON output)."""
    return message
