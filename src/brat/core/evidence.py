"""Run directory and evidence store.

Every run gets a directory for artifacts:
    ~/.local/share/brat/runs/<YYYYMMDD>/<run_id>/

Contents:
- envelope.json: The command result
- session.jsonl: Recorded session (when recording)
- log.txt: Debug log regardless of verbosity
- <artifacts>: Command-specific files

Finding.evidence[].ref points to paths inside this directory.
"""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel
from ulid import ULID

if TYPE_CHECKING:
    from ..model.envelope import Envelope


def _data_dir() -> Path:
    """XDG data directory for BRAT."""
    base = os.environ.get("XDG_DATA_HOME") or (Path.home() / ".local" / "share")
    return Path(base) / "brat"


def generate_run_id() -> str:
    """Generate a ULID for a new run."""
    return str(ULID())


class EvidenceStore:
    """Manages a run's evidence directory."""

    def __init__(
        self,
        run_id: str,
        base_dir: Path | None = None,
        enabled: bool = True,
    ) -> None:
        self.run_id = run_id
        self.enabled = enabled

        self._dir: Path | None
        self._log_file: Path | None

        if enabled:
            today = datetime.now(UTC).strftime("%Y%m%d")
            self._base = base_dir or (_data_dir() / "runs")
            self._dir = self._base / today / run_id
            self._dir.mkdir(parents=True, exist_ok=True)
            self._log_file = self._dir / "log.txt"
        else:
            self._dir = None
            self._log_file = None

    @property
    def path(self) -> Path | None:
        """Path to the run directory, or None if disabled."""
        return self._dir

    def save(self, name: str, data: bytes | str | BaseModel | dict[str, Any]) -> str | None:
        """Save an artifact to the run directory.

        Returns the relative path within the run directory, or None if disabled.
        """
        if not self.enabled or self._dir is None:
            return None

        path = self._dir / name

        if isinstance(data, bytes):
            path.write_bytes(data)
        elif isinstance(data, str):
            path.write_text(data)
        elif isinstance(data, BaseModel):
            path.write_text(data.model_dump_json(indent=2))
        elif isinstance(data, dict):
            path.write_text(json.dumps(data, indent=2, default=str))
        else:
            raise TypeError(f"Cannot save {type(data).__name__}")

        return name

    def save_envelope(self, envelope: Envelope[Any]) -> str | None:
        """Save the result envelope."""
        return self.save("envelope.json", envelope)

    def log(self, message: str, level: str = "INFO") -> None:
        """Append a log entry to log.txt."""
        if not self.enabled or self._log_file is None:
            return

        ts = datetime.now(UTC).isoformat(timespec="milliseconds")
        line = f"[{ts}] [{level}] {message}\n"

        with self._log_file.open("a") as f:
            f.write(line)

    def open_session_writer(self) -> SessionWriter | None:
        """Open a session writer for recording backend operations."""
        if not self.enabled or self._dir is None:
            return None
        return SessionWriter(self._dir / "session.jsonl")


class SessionWriter:
    """Writes session events to a JSONL file for replay."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._file = path.open("w")
        self._start_time = datetime.now(UTC)

        # Write header
        header = {
            "schema": "brat.session/1",
            "started": self._start_time.isoformat(),
        }
        self._file.write(json.dumps(header) + "\n")
        self._file.flush()

    def write(self, op: str, **data: Any) -> None:
        """Write a session event."""
        elapsed = (datetime.now(UTC) - self._start_time).total_seconds()
        event = {
            "t": round(elapsed, 3),
            "op": op,
            **data,
        }
        self._file.write(json.dumps(event, default=_serialize_bytes) + "\n")
        self._file.flush()

    def close(self) -> None:
        """Close the session file."""
        self._file.close()


def _serialize_bytes(obj: Any) -> Any:
    """JSON serializer for bytes."""
    if isinstance(obj, (bytes, bytearray)):
        return obj.hex()
    raise TypeError(f"Object of type {type(obj).__name__} is not JSON serializable")


class RunInfo(BaseModel):
    """Summary of a past run."""

    run_id: str
    path: str
    command: str | None = None
    status: str | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None


class RunLister:
    """Lists and retrieves past runs."""

    def __init__(self, base_dir: Path | None = None) -> None:
        self._base = base_dir or (_data_dir() / "runs")

    def list_runs(self, limit: int = 50) -> list[RunInfo]:
        """List recent runs, newest first."""
        runs: list[tuple[str, Path]] = []

        if not self._base.exists():
            return []

        # Iterate through date directories
        for date_dir in sorted(self._base.iterdir(), reverse=True):
            if not date_dir.is_dir():
                continue
            for run_dir in sorted(date_dir.iterdir(), reverse=True):
                if not run_dir.is_dir():
                    continue
                runs.append((run_dir.name, run_dir))
                if len(runs) >= limit:
                    break
            if len(runs) >= limit:
                break

        # Load envelope summaries
        results: list[RunInfo] = []
        for run_id, run_dir in runs:
            info = RunInfo(run_id=run_id, path=str(run_dir))

            envelope_path = run_dir / "envelope.json"
            if envelope_path.exists():
                try:
                    data = json.loads(envelope_path.read_text())
                    info.command = data.get("command")
                    info.status = data.get("status")
                    if data.get("started_at"):
                        info.started_at = datetime.fromisoformat(data["started_at"])
                    if data.get("finished_at"):
                        info.finished_at = datetime.fromisoformat(data["finished_at"])
                except Exception:
                    pass

            results.append(info)

        return results

    def get_run(self, run_id: str) -> RunInfo | None:
        """Get a specific run by ID or prefix."""
        if not self._base.exists():
            return None

        for date_dir in self._base.iterdir():
            if not date_dir.is_dir():
                continue

            # Exact match first
            run_dir = date_dir / run_id
            if run_dir.exists():
                return self._load_run_info(run_id, run_dir)

            # Prefix match
            for child in date_dir.iterdir():
                if child.is_dir() and child.name.startswith(run_id):
                    return self._load_run_info(child.name, child)

        return None

    def _load_run_info(self, run_id: str, run_dir: Path) -> RunInfo:
        """Load RunInfo from a run directory."""
        info = RunInfo(run_id=run_id, path=str(run_dir))

        envelope_path = run_dir / "envelope.json"
        if envelope_path.exists():
            try:
                data = json.loads(envelope_path.read_text())
                info.command = data.get("command")
                info.status = data.get("status")
                if data.get("started_at"):
                    info.started_at = datetime.fromisoformat(data["started_at"])
                if data.get("finished_at"):
                    info.finished_at = datetime.fromisoformat(data["finished_at"])
            except Exception:
                pass

        return info


# Module-level convenience functions
_lister: RunLister | None = None


def _get_lister() -> RunLister:
    """Get or create the global run lister."""
    global _lister
    if _lister is None:
        _lister = RunLister()
    return _lister


def list_runs(limit: int = 50) -> list[RunInfo]:
    """List recent runs, newest first."""
    return _get_lister().list_runs(limit)


def get_run(run_id: str) -> RunInfo | None:
    """Get a specific run by ID or prefix."""
    return _get_lister().get_run(run_id)
