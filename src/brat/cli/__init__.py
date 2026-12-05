"""BRAT CLI layer.

Provides the Typer-based command-line interface.
"""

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
]
