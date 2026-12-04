"""BRAT CLI layer.

Provides the Typer-based command-line interface.
"""

from .app import app, cli, get_state, handle_error, require_notice_accepted, State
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
]
