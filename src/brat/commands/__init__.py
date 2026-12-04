"""BRAT commands. One module per subcommand.

Commands follow the SPEC-00 architecture:
- Commands MUST NOT import typer, rich, or bleak directly
- Commands define request/result models and implement run()
- The CLI layer builds Typer commands from the registry

Legacy commands from the original architecture are shimmed
in commands/legacy/ until rewritten.
"""

from .base import (
    Command,
    CommandOutcome,
    EmptyRequest,
    get_command,
    list_commands,
    register_command,
    run_async,
)

# Import command modules to register them
from . import adapter  # noqa: F401

__all__ = [
    "Command",
    "CommandOutcome",
    "EmptyRequest",
    "get_command",
    "list_commands",
    "register_command",
    "run_async",
]
