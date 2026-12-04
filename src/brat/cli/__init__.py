"""BRAT CLI layer.

Provides the Typer-based command-line interface.
"""

# LEGACY: removed in M2 - re-export old CLI entry points for test compatibility
from .._legacy_cli import build_parser, main
from .app import State, app, cli, get_state, handle_error, require_notice_accepted
from .banner import banner_text, bratty, quip
from .output import Output, OutputFormat

__all__ = [
    # App
    "app",
    "cli",
    "get_state",
    "handle_error",
    "require_notice_accepted",
    "State",
    # Output
    "Output",
    "OutputFormat",
    # Banner
    "banner_text",
    "bratty",
    "quip",
    # LEGACY: removed in M2
    "build_parser",
    "main",
]
