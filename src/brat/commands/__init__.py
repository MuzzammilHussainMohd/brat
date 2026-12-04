"""BRAT commands. One module per subcommand.

New commands use the @command decorator and integrate with
the Typer CLI via the app instance.

Legacy commands from the original architecture are still
available but will be gradually migrated.
"""

from .base import command, run_async, sync_command

# Import command modules to register them with the CLI
from . import adapter  # noqa: F401
from .legacy import scan_shim  # noqa: F401

__all__ = [
    "command",
    "run_async",
    "sync_command",
]
