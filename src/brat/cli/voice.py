"""BRAT voice and attitude lines.

§11: All bratty attitude lines live here. Plain mode and JSON
suppress them entirely. TTY banner on help/doctor only.

Deterministic: one fixed line per situation, no randomness.
Every attitude line is followed by the plain fact AND the fix.
Error format: error[CODE]: what failed

Accent color: cyan (#00ffff)
"""

from __future__ import annotations

import os
import sys

# =============================================================================
# Theme colors per SPEC-01 §8 / S-5
# =============================================================================

# Brand color: hot pink for titles, headers, voice, MED badge
BRAND = "#ff2e88"
BRAND_STYLE = f"bold {BRAND}"

# Accent: cyan for addresses, matched profiles, key values
ACCENT = "cyan"
ACCENT_STYLE = f"bold {ACCENT}"

# Legacy aliases
VOICE = BRAND  # BRAT's personality
SUCCESS = "green"
WARNING = "yellow"
ERROR = "red"
DIM = "dim"

# Scan table theme
SCAN_HEADER_STYLE = BRAND_STYLE
SCAN_ADDRESS_STYLE = ACCENT_STYLE
SCAN_PROFILE_STYLE = ACCENT_STYLE
SCAN_MED_BADGE = f"[{BRAND}]MED[/{BRAND}]"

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
VERSION_ATTITUDE = "scanning for trouble"

# =============================================================================
# Deterministic attitude lines (one per situation)
# =============================================================================

# Doctor
DOCTOR_ALL_GOOD = "looking healthy! time to cause trouble."
DOCTOR_PROBLEMS = "we've got some issues to sort out."
DOCTOR_NO_ADAPTERS = "no ears to listen with!"

# Scan
SCAN_START = "listening for whispers in the radio..."
SCAN_FOUND = "found you!"
SCAN_DONE = "that's the neighborhood."
SCAN_EMPTY = "nothing out there. too quiet."

# Connect
CONNECT_START = "sliding into their DMs..."
CONNECT_SUCCESS = "we're in!"
CONNECT_FAIL = "left on read."

# Enumerate
ENUM_START = "let's see what they've got..."
ENUM_DONE = "catalogued!"

# Empty states
EMPTY_ADAPTERS = "no ears to listen with!"
EMPTY_RUNS = "no runs yet. go make some trouble first."

# =============================================================================
# Plain mode state (can be set by --plain flag)
# =============================================================================

_plain_mode: bool = False


def set_plain_mode(enabled: bool) -> None:
    """Set plain mode from --plain flag."""
    global _plain_mode
    _plain_mode = enabled


def is_plain_mode() -> bool:
    """Check if plain mode is active (no color, no attitude)."""
    if _plain_mode:
        return True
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


# =============================================================================
# Formatters
# =============================================================================


def banner_text(version: str) -> str:
    """Generate the startup banner."""
    if not should_show_banner():
        return f"BRAT v{version} - {TAGLINE}"

    lines = [
        f"[{ACCENT}]{BANNER.strip()}[/{ACCENT}]",
        f"  v{version} - {TAGLINE}",
        f"  [{VOICE}]{VERSION_ATTITUDE}[/{VOICE}]",
    ]
    return "\n".join(lines)


def format_error(code: str, message: str, hint: str | None = None) -> str:
    """Format error message per §11.

    Format: error[CODE]: what failed
    Then hint on next line.
    """
    if is_plain_mode():
        lines = [f"error[{code}]: {message}"]
        if hint:
            lines.append(f"  hint: {hint}")
        return "\n".join(lines)

    lines = [f"[{ERROR}]error[{code}][/{ERROR}]: {message}"]
    if hint:
        lines.append(f"  [{DIM}]hint:[/{DIM}] {hint}")
    return "\n".join(lines)


def format_warning(message: str, hint: str | None = None) -> str:
    """Format warning message."""
    if is_plain_mode():
        lines = [f"warning: {message}"]
        if hint:
            lines.append(f"  hint: {hint}")
        return "\n".join(lines)

    lines = [f"[{WARNING}]warning:[/{WARNING}] {message}"]
    if hint:
        lines.append(f"  [{DIM}]hint:[/{DIM}] {hint}")
    return "\n".join(lines)


def with_attitude(fact: str, attitude: str, fix: str | None = None) -> str:
    """Format message with attitude, fact, and fix.

    Per §11: every attitude line is followed by the plain fact AND the fix.
    """
    if is_plain_mode():
        lines = [fact]
        if fix:
            lines.append(f"  fix: {fix}")
        return "\n".join(lines)

    lines = [f"[{VOICE}]{attitude}[/{VOICE}] {fact}"] if should_show_attitude() else [fact]

    if fix:
        lines.append(f"  [{DIM}]fix:[/{DIM}] {fix}")
    return "\n".join(lines)


def doctor_summary(all_good: bool, tier: int) -> str:
    """Generate doctor summary with attitude."""
    if all_good:
        attitude = DOCTOR_ALL_GOOD
        fact = f"Tier {tier}: all checks passed"
    else:
        attitude = DOCTOR_PROBLEMS
        fact = f"Tier {tier}: some issues found"

    if is_plain_mode():
        return fact
    if should_show_attitude():
        color = SUCCESS if all_good else WARNING
        return f"[{color}]{fact}[/{color}] [{VOICE}]{attitude}[/{VOICE}]"
    return fact


def empty_adapters() -> str:
    """Message when no adapters found."""
    return with_attitude(
        fact="No adapters found.",
        attitude=EMPTY_ADAPTERS,
        fix="Plug in a BLE adapter, then run: brat adapter list",
    )


def empty_scan() -> str:
    """Message when scan finds nothing."""
    return with_attitude(
        fact="No devices found.",
        attitude=SCAN_EMPTY,
        fix="Try scanning longer: brat scan -d 30",
    )


# =============================================================================
# Scan voice lines per SPEC-01 §8
# =============================================================================


def scan_started_voice() -> str:
    """Voice line when scan starts."""
    if not should_show_attitude():
        return ""
    return f"[{VOICE}]{SCAN_START}[/{VOICE}] Passive BLE discovery started."


def scan_device_voice(name: str | None, address: str) -> str:
    """Voice line when new device found."""
    if not should_show_attitude():
        return ""
    device_desc = name or address
    return f"[{VOICE}]{SCAN_FOUND}[/{VOICE}] [{ACCENT}]{device_desc}[/{ACCENT}]"


def scan_medical_voice(name: str | None, address: str) -> str:
    """Voice line when medical device detected."""
    if not should_show_attitude():
        return ""
    device_desc = name or address
    return f"[{VOICE}]Medical device detected.[/{VOICE}] {SCAN_MED_BADGE} [{ACCENT}]{device_desc}[/{ACCENT}] - exercise caution."


def scan_complete_voice(count: int, medical: int, matched: int) -> str:
    """Voice line when scan completes."""
    if not should_show_attitude():
        return f"Found {count} device(s)."

    if count == 0:
        return f"[{VOICE}]{SCAN_EMPTY}[/{VOICE}] No devices in range."

    parts = [f"[{VOICE}]{SCAN_DONE}[/{VOICE}]"]
    parts.append(f"[{ACCENT}]{count}[/{ACCENT}] device(s)")
    if medical > 0:
        parts.append(f", {SCAN_MED_BADGE} {medical}")
    if matched > 0:
        parts.append(f", [{ACCENT}]{matched}[/{ACCENT}] matched")
    parts.append(".")

    return "".join(parts)
