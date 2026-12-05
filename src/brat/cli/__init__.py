"""BRAT CLI layer.

Provides the Typer-based command-line interface.
"""

# Re-export legacy CLI entry points for backward compatibility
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
    # Legacy
    "build_parser",
    "main",
]
