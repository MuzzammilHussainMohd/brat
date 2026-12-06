"""Output formatting with Rich console.

Handles format selection (text/json/jsonl) and provides
consistent output helpers for commands.
"""

from __future__ import annotations

import sys
from collections.abc import Iterator
from contextlib import contextmanager
from enum import StrEnum
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel
from rich.console import Console
from rich.progress import Progress, SpinnerColumn, TextColumn
from rich.table import Table

if TYPE_CHECKING:
    from ..model.envelope import Envelope


class OutputFormat(StrEnum):
    """Output format selection."""

    TEXT = "text"
    JSON = "json"
    JSONL = "jsonl"


class Output:
    """Output handler with format selection."""

    def __init__(
        self,
        format: OutputFormat = OutputFormat.TEXT,
        plain: bool = False,
        file: Any = None,
    ) -> None:
        self.format = format
        self.plain = plain
        # For JSON/JSONL output, disable terminal formatting entirely
        is_structured = format in (OutputFormat.JSON, OutputFormat.JSONL)
        # In plain mode, use a wide width to prevent truncation
        width = 160 if plain else None
        self._console = Console(
            file=file or sys.stdout,
            force_terminal=not plain and format == OutputFormat.TEXT,
            no_color=plain or is_structured,
            soft_wrap=not is_structured,  # Disable soft wrap for structured output
            width=width,
        )
        self._err_console = Console(
            file=sys.stderr,
            force_terminal=not plain,
            no_color=plain,
        )

    @property
    def console(self) -> Console:
        """Rich console for text output."""
        return self._console

    @property
    def err_console(self) -> Console:
        """Rich console for stderr."""
        return self._err_console

    @property
    def is_text(self) -> bool:
        """True if outputting human-readable text."""
        return self.format == OutputFormat.TEXT

    @property
    def is_json(self) -> bool:
        """True if outputting JSON."""
        return self.format in (OutputFormat.JSON, OutputFormat.JSONL)

    def print(self, *args: Any, **kwargs: Any) -> None:
        """Print to console (text mode only)."""
        if self.is_text:
            self._console.print(*args, **kwargs)

    def print_json(self, data: BaseModel | dict[str, Any]) -> None:
        """Print JSON output."""
        if isinstance(data, BaseModel):
            # by_alias=True ensures "schema" not "schema_" per SPEC-00 §4.6
            json_str = data.model_dump_json(
                indent=2 if self.format == OutputFormat.JSON else None,
                by_alias=True,
            )
        else:
            import json

            json_str = json.dumps(
                data, indent=2 if self.format == OutputFormat.JSON else None, default=str
            )

        self._console.print(json_str, highlight=False)

    def print_event(self, event: BaseModel) -> None:
        """Print a streaming event as one JSONL line (no indent).

        Uses direct print to avoid Rich console wrapping.
        """
        json_str = event.model_dump_json(indent=None, by_alias=True)
        # Print directly to stdout to avoid Rich wrapping/formatting
        print(json_str, file=self._console.file, flush=True)

    @property
    def is_streaming(self) -> bool:
        """True if outputting JSONL streaming events."""
        return self.format == OutputFormat.JSONL

    def print_envelope(self, envelope: Envelope[Any]) -> None:
        """Print a result envelope in the appropriate format."""
        if self.is_json:
            self.print_json(envelope)
        else:
            # Text mode - format nicely
            self._print_envelope_text(envelope)

    def _print_envelope_text(self, envelope: Envelope[Any]) -> None:
        """Print envelope in human-readable format."""
        # Status line
        status_style = "green" if envelope.status == "ok" else "red"
        self._console.print(f"[{status_style}]{envelope.status}[/] ", end="")
        self._console.print(f"[dim]run:{envelope.run_id[:8]}[/]")

        # Data summary (command-specific)
        if envelope.data:
            if isinstance(envelope.data, BaseModel):
                self._print_model_summary(envelope.data)
            elif isinstance(envelope.data, dict):
                self._print_dict_summary(envelope.data)
            elif isinstance(envelope.data, list):
                self._console.print(f"  {len(envelope.data)} items")

        # Findings
        if envelope.findings:
            self._console.print(f"\n[yellow]{len(envelope.findings)} finding(s):[/]")
            for finding in envelope.findings:
                severity_colors = {
                    "critical": "red bold",
                    "high": "red",
                    "medium": "yellow",
                    "low": "blue",
                    "info": "dim",
                }
                style = severity_colors.get(finding.severity.value, "white")
                self._console.print(f"  [{style}]{finding.severity.value}[/] {finding.title}")

    def _print_model_summary(self, model: BaseModel) -> None:
        """Print a summary of a Pydantic model."""
        data = model.model_dump()
        for key, value in data.items():
            if value is not None:
                self._console.print(f"  {key}: {value}")

    def _print_dict_summary(self, data: dict[str, Any]) -> None:
        """Print a summary of a dict."""
        for key, value in data.items():
            if value is not None:
                if isinstance(value, (list, dict)):
                    self._console.print(f"  {key}: {len(value)} items")
                else:
                    self._console.print(f"  {key}: {value}")

    def error(self, message: str, hint: str | None = None) -> None:
        """Print an error message."""
        if self.is_json:
            import json

            error_obj = {"error": message}
            if hint:
                error_obj["hint"] = hint
            self._err_console.print(json.dumps(error_obj))
        else:
            self._err_console.print(f"[red]error:[/] {message}")
            if hint:
                self._err_console.print(f"[dim]hint:[/] {hint}")

    def warning(self, message: str) -> None:
        """Print a warning message."""
        if self.is_text:
            self._err_console.print(f"[yellow]warning:[/] {message}")

    def success(self, message: str) -> None:
        """Print a success message."""
        if self.is_text:
            self._console.print(f"[green]{message}[/]")

    def info(self, message: str) -> None:
        """Print an info message."""
        if self.is_text:
            self._console.print(f"[dim]{message}[/]")

    @contextmanager
    def status(self, message: str) -> Iterator[None]:
        """Show a spinner status (text mode only)."""
        if self.is_text and not self.plain:
            with self._console.status(message):
                yield
        else:
            yield

    @contextmanager
    def progress(self) -> Iterator[Progress]:
        """Create a progress display (text mode only)."""
        if self.is_text and not self.plain:
            progress = Progress(
                SpinnerColumn(),
                TextColumn("[progress.description]{task.description}"),
                console=self._console,
            )
            with progress:
                yield progress
        else:
            # Dummy progress that does nothing
            class DummyProgress:
                def add_task(self, *args: Any, **kwargs: Any) -> int:
                    return 0

                def update(self, *args: Any, **kwargs: Any) -> None:
                    pass

            yield DummyProgress()  # type: ignore[misc]

    def table(
        self,
        title: str | None = None,
        columns: list[str] | None = None,
    ) -> Table:
        """Create a Rich table."""
        table = Table(title=title, show_header=columns is not None)
        if columns:
            for col in columns:
                table.add_column(col)
        return table

    def print_table(self, table: Table) -> None:
        """Print a table (text mode only)."""
        if self.is_text:
            self._console.print(table)
