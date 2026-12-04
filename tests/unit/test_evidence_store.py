"""Tests for evidence store per SPEC-00.

Verifies:
- Run directory created per run with envelope.json and log.txt
- --no-store disables evidence storage
- brat runs list shows recent runs
- brat runs show <run_id> shows run details
"""

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from brat.core.evidence import (
    EvidenceStore,
    RunInfo,
    RunLister,
    SessionWriter,
    generate_run_id,
)
from brat.model.envelope import Envelope, Status, ToolInfo


class TestGenerateRunId:
    """Tests for run ID generation."""

    def test_generates_ulid(self) -> None:
        """Should generate a valid ULID."""
        run_id = generate_run_id()
        assert len(run_id) == 26  # ULIDs are 26 characters
        assert run_id.isalnum()  # ULIDs are alphanumeric

    def test_unique_ids(self) -> None:
        """Each call should generate a unique ID."""
        ids = [generate_run_id() for _ in range(100)]
        assert len(set(ids)) == 100


class TestEvidenceStore:
    """Tests for EvidenceStore class."""

    def test_creates_run_directory(self, tmp_path: Path) -> None:
        """Should create run directory when enabled."""
        run_id = generate_run_id()
        store = EvidenceStore(run_id, base_dir=tmp_path, enabled=True)

        assert store.path is not None
        assert store.path.exists()
        assert run_id in str(store.path)

    def test_disabled_store_has_no_path(self, tmp_path: Path) -> None:
        """Disabled store should have no path."""
        run_id = generate_run_id()
        store = EvidenceStore(run_id, base_dir=tmp_path, enabled=False)

        assert store.path is None

    def test_save_bytes(self, tmp_path: Path) -> None:
        """Should save bytes to file."""
        run_id = generate_run_id()
        store = EvidenceStore(run_id, base_dir=tmp_path, enabled=True)

        name = store.save("test.bin", b"\x01\x02\x03\x04")

        assert name == "test.bin"
        assert store.path is not None
        content = (store.path / "test.bin").read_bytes()
        assert content == b"\x01\x02\x03\x04"

    def test_save_text(self, tmp_path: Path) -> None:
        """Should save text to file."""
        run_id = generate_run_id()
        store = EvidenceStore(run_id, base_dir=tmp_path, enabled=True)

        name = store.save("test.txt", "Hello, world!")

        assert name == "test.txt"
        assert store.path is not None
        content = (store.path / "test.txt").read_text()
        assert content == "Hello, world!"

    def test_save_dict(self, tmp_path: Path) -> None:
        """Should save dict as JSON."""
        run_id = generate_run_id()
        store = EvidenceStore(run_id, base_dir=tmp_path, enabled=True)

        name = store.save("test.json", {"key": "value"})

        assert name == "test.json"
        assert store.path is not None
        content = json.loads((store.path / "test.json").read_text())
        assert content == {"key": "value"}

    def test_save_envelope(self, tmp_path: Path) -> None:
        """Should save envelope as envelope.json."""
        from brat.model.adapter import AdapterInfo
        from brat.commands.adapter import AdapterListResult

        run_id = generate_run_id()
        store = EvidenceStore(run_id, base_dir=tmp_path, enabled=True)

        # Use a real result model instead of a dict
        result = AdapterListResult(count=0, adapters=[])
        envelope = Envelope[AdapterListResult](
            tool=ToolInfo(name="brat", version="0.0.0"),
            command="test",
            run_id=run_id,
            status=Status.OK,
            data=result,
        )
        name = store.save_envelope(envelope)

        assert name == "envelope.json"
        assert store.path is not None
        content = json.loads((store.path / "envelope.json").read_text())
        assert content["command"] == "test"
        assert content["status"] == "ok"

    def test_log_writes_to_log_txt(self, tmp_path: Path) -> None:
        """Should write log entries to log.txt."""
        run_id = generate_run_id()
        store = EvidenceStore(run_id, base_dir=tmp_path, enabled=True)

        store.log("Test message 1")
        store.log("Test message 2", level="DEBUG")

        assert store.path is not None
        content = (store.path / "log.txt").read_text()
        assert "Test message 1" in content
        assert "Test message 2" in content
        assert "[INFO]" in content
        assert "[DEBUG]" in content

    def test_disabled_save_returns_none(self, tmp_path: Path) -> None:
        """Disabled store save should return None."""
        run_id = generate_run_id()
        store = EvidenceStore(run_id, base_dir=tmp_path, enabled=False)

        name = store.save("test.txt", "content")
        assert name is None


class TestSessionWriter:
    """Tests for SessionWriter class."""

    def test_writes_header(self, tmp_path: Path) -> None:
        """Should write session header."""
        path = tmp_path / "session.jsonl"
        writer = SessionWriter(path)
        writer.close()

        content = path.read_text()
        lines = content.strip().split("\n")
        header = json.loads(lines[0])

        assert header["schema"] == "brat.session/1"
        assert "started" in header

    def test_writes_events(self, tmp_path: Path) -> None:
        """Should write session events."""
        path = tmp_path / "session.jsonl"
        writer = SessionWriter(path)
        writer.write("scan_start", active=True, timeout=10.0)
        writer.write("advertisement", address="AA:BB:CC:DD:EE:FF")
        writer.close()

        content = path.read_text()
        lines = content.strip().split("\n")

        assert len(lines) == 3  # header + 2 events

        event1 = json.loads(lines[1])
        assert event1["op"] == "scan_start"
        assert event1["active"] is True

        event2 = json.loads(lines[2])
        assert event2["op"] == "advertisement"
        assert event2["address"] == "AA:BB:CC:DD:EE:FF"

    def test_writes_timing(self, tmp_path: Path) -> None:
        """Should include timing in events."""
        path = tmp_path / "session.jsonl"
        writer = SessionWriter(path)
        writer.write("test", data="value")
        writer.close()

        content = path.read_text()
        lines = content.strip().split("\n")
        event = json.loads(lines[1])

        assert "t" in event  # Timing field
        assert isinstance(event["t"], float)


class TestRunLister:
    """Tests for RunLister class."""

    def test_list_runs_empty(self, tmp_path: Path) -> None:
        """Should return empty list when no runs exist."""
        lister = RunLister(base_dir=tmp_path / "runs")
        runs = lister.list_runs()
        assert runs == []

    def test_list_runs_finds_runs(self, tmp_path: Path) -> None:
        """Should find runs in date directories."""
        runs_dir = tmp_path / "runs"
        date_dir = runs_dir / "20261204"
        run_id = generate_run_id()
        run_dir = date_dir / run_id
        run_dir.mkdir(parents=True)

        # Create envelope
        envelope = {
            "command": "test",
            "status": "ok",
            "started_at": "2026-12-04T10:00:00+00:00",
        }
        (run_dir / "envelope.json").write_text(json.dumps(envelope))

        lister = RunLister(base_dir=runs_dir)
        runs = lister.list_runs()

        assert len(runs) == 1
        assert runs[0].run_id == run_id
        assert runs[0].command == "test"
        assert runs[0].status == "ok"

    def test_list_runs_respects_limit(self, tmp_path: Path) -> None:
        """Should respect limit parameter."""
        runs_dir = tmp_path / "runs"
        date_dir = runs_dir / "20261204"

        # Create multiple runs
        for i in range(10):
            run_id = generate_run_id()
            run_dir = date_dir / run_id
            run_dir.mkdir(parents=True)
            (run_dir / "envelope.json").write_text(json.dumps({"command": f"test{i}"}))

        lister = RunLister(base_dir=runs_dir)
        runs = lister.list_runs(limit=5)

        assert len(runs) == 5

    def test_get_run_by_exact_id(self, tmp_path: Path) -> None:
        """Should find run by exact ID."""
        runs_dir = tmp_path / "runs"
        date_dir = runs_dir / "20261204"
        run_id = generate_run_id()
        run_dir = date_dir / run_id
        run_dir.mkdir(parents=True)

        envelope = {"command": "test", "status": "ok"}
        (run_dir / "envelope.json").write_text(json.dumps(envelope))

        lister = RunLister(base_dir=runs_dir)
        run = lister.get_run(run_id)

        assert run is not None
        assert run.run_id == run_id
        assert run.command == "test"

    def test_get_run_by_prefix(self, tmp_path: Path) -> None:
        """Should find run by prefix match."""
        runs_dir = tmp_path / "runs"
        date_dir = runs_dir / "20261204"
        run_id = generate_run_id()
        run_dir = date_dir / run_id
        run_dir.mkdir(parents=True)

        envelope = {"command": "test", "status": "ok"}
        (run_dir / "envelope.json").write_text(json.dumps(envelope))

        lister = RunLister(base_dir=runs_dir)
        # Use first 8 characters as prefix
        prefix = run_id[:8]
        run = lister.get_run(prefix)

        assert run is not None
        assert run.run_id == run_id

    def test_get_run_not_found(self, tmp_path: Path) -> None:
        """Should return None for unknown run ID."""
        runs_dir = tmp_path / "runs"
        runs_dir.mkdir(parents=True)

        lister = RunLister(base_dir=runs_dir)
        run = lister.get_run("nonexistent")

        assert run is None


class TestRunInfo:
    """Tests for RunInfo model."""

    def test_run_info_fields(self) -> None:
        """RunInfo should have expected fields."""
        info = RunInfo(
            run_id="01234567890123456789012345",
            path="/tmp/runs/20261204/01234567890123456789012345",
            command="test",
            status="ok",
            started_at=datetime.now(UTC),
        )

        assert info.run_id == "01234567890123456789012345"
        assert info.command == "test"
        assert info.status == "ok"
        assert info.started_at is not None

    def test_run_info_optional_fields(self) -> None:
        """RunInfo optional fields should be None by default."""
        info = RunInfo(
            run_id="01234567890123456789012345",
            path="/tmp/runs/20261204/01234567890123456789012345",
        )

        assert info.command is None
        assert info.status is None
        assert info.started_at is None
        assert info.finished_at is None
