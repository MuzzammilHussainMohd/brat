"""Tests for recording and replay per SPEC-00 criterion #8.

Verifies:
- --record PATH writes brat.session/1 format
- --backend replay --replay PATH reproduces the same envelope data
"""

import json
from pathlib import Path

import pytest

from brat.core.evidence import SessionWriter


class TestSessionRecording:
    """Tests for session recording format."""

    def test_session_header_format(self, tmp_path: Path) -> None:
        """Session should start with brat.session/1 header."""
        session_path = tmp_path / "session.jsonl"
        writer = SessionWriter(session_path)
        writer.close()

        content = session_path.read_text()
        lines = content.strip().split("\n")
        header = json.loads(lines[0])

        assert header["schema"] == "brat.session/1"
        assert "started" in header

    def test_session_records_scan_events(self, tmp_path: Path) -> None:
        """Session should record scan events."""
        session_path = tmp_path / "session.jsonl"
        writer = SessionWriter(session_path)

        # Simulate recording a scan
        writer.write("scan_start", active=True, timeout=10.0)
        writer.write(
            "advertisement",
            address="AA:BB:CC:DD:EE:FF",
            rssi=-50,
            name="TestDevice",
        )
        writer.write("scan_end")
        writer.close()

        content = session_path.read_text()
        lines = content.strip().split("\n")

        # Should have header + 3 events
        assert len(lines) == 4

        # Verify events
        scan_start = json.loads(lines[1])
        assert scan_start["op"] == "scan_start"
        assert scan_start["active"] is True

        adv = json.loads(lines[2])
        assert adv["op"] == "advertisement"
        assert adv["address"] == "AA:BB:CC:DD:EE:FF"

        scan_end = json.loads(lines[3])
        assert scan_end["op"] == "scan_end"

    def test_session_records_connect_events(self, tmp_path: Path) -> None:
        """Session should record connection events."""
        session_path = tmp_path / "session.jsonl"
        writer = SessionWriter(session_path)

        writer.write("connect", address="AA:BB:CC:DD:EE:FF")
        writer.write("connected", address="AA:BB:CC:DD:EE:FF")
        writer.write("disconnect", address="AA:BB:CC:DD:EE:FF")
        writer.close()

        content = session_path.read_text()
        lines = content.strip().split("\n")

        connect = json.loads(lines[1])
        assert connect["op"] == "connect"

        connected = json.loads(lines[2])
        assert connected["op"] == "connected"

        disconnect = json.loads(lines[3])
        assert disconnect["op"] == "disconnect"

    def test_session_records_timing(self, tmp_path: Path) -> None:
        """Session should include relative timestamps."""
        session_path = tmp_path / "session.jsonl"
        writer = SessionWriter(session_path)

        writer.write("event1")
        writer.write("event2")
        writer.close()

        content = session_path.read_text()
        lines = content.strip().split("\n")

        event1 = json.loads(lines[1])
        event2 = json.loads(lines[2])

        # Both should have timing
        assert "t" in event1
        assert "t" in event2

        # event2 should be >= event1
        assert event2["t"] >= event1["t"]

    def test_session_records_bytes_as_hex(self, tmp_path: Path) -> None:
        """Session should encode bytes as hex strings."""
        session_path = tmp_path / "session.jsonl"
        writer = SessionWriter(session_path)

        writer.write("read", uuid="1234", value=bytes([1, 2, 3, 4]))
        writer.close()

        content = session_path.read_text()
        lines = content.strip().split("\n")

        event = json.loads(lines[1])
        assert event["value"] == "01020304"


class TestReplayBackend:
    """Tests for replay backend."""

    def test_replay_reads_session_file(self, tmp_path: Path) -> None:
        """Replay backend should read session file."""
        from brat.backends.replay import ReplayBackend

        # Create a session file
        session_path = tmp_path / "session.jsonl"
        session_path.write_text(
            json.dumps({"schema": "brat.session/1", "started": "2026-12-04T10:00:00Z"})
            + "\n"
        )

        backend = ReplayBackend(session_path)
        # Should not raise
        import asyncio

        asyncio.run(backend.open())
        asyncio.run(backend.close())

    def test_replay_has_correct_capabilities(self) -> None:
        """Replay backend should have REPLAY capability."""
        from brat.backends.base import Capability
        from brat.backends.replay import ReplayBackend

        backend = ReplayBackend(Path("/dev/null"))
        assert Capability.REPLAY in backend.capabilities

    def test_replay_name(self) -> None:
        """Replay backend should be named 'replay'."""
        from brat.backends.replay import ReplayBackend

        backend = ReplayBackend(Path("/dev/null"))
        assert backend.name == "replay"


class TestRecordReplayRoundtrip:
    """Tests for record/replay roundtrip per criterion #8."""

    def test_roundtrip_identical_envelope(self, tmp_path: Path) -> None:
        """Record with --record, replay with --backend replay → same envelope data."""
        import asyncio

        from brat.backends.replay import ReplayBackend
        from brat.core.evidence import SessionWriter

        # Create a recorded session with scan results
        session_path = tmp_path / "session.jsonl"
        writer = SessionWriter(session_path)

        # Record scan with 2 advertisements
        writer.write("scan_start", active=True, timeout=5.0)
        writer.write(
            "advertisement",
            address="AA:BB:CC:DD:EE:FF",
            address_type="public",
            rssi=-45,
            name="TestDevice1",
            manufacturer_data={},
            service_uuids=["0000180f-0000-1000-8000-00805f9b34fb"],
            service_data={},
            tx_power=None,
            connectable=True,
        )
        writer.write(
            "advertisement",
            address="11:22:33:44:55:66",
            address_type="random_static",
            rssi=-60,
            name="TestDevice2",
            manufacturer_data={"76": "0215deadbeef"},
            service_uuids=[],
            service_data={},
            tx_power=-10,
            connectable=False,
        )
        writer.write("scan_end")
        writer.close()

        # Replay the session
        backend = ReplayBackend(session_path)
        asyncio.run(backend.open())

        # Scan should return the same advertisements
        advs = []
        async def collect_advs():
            async for adv in backend.scan(timeout=1.0):
                advs.append(adv)

        asyncio.run(collect_advs())
        asyncio.run(backend.close())

        # Verify we got 2 advertisements with correct data
        assert len(advs) == 2

        adv1 = next((a for a in advs if a.address.value == "AA:BB:CC:DD:EE:FF"), None)
        assert adv1 is not None
        assert adv1.rssi == -45
        assert adv1.name == "TestDevice1"

        adv2 = next((a for a in advs if a.address.value == "11:22:33:44:55:66"), None)
        assert adv2 is not None
        assert adv2.rssi == -60
        assert adv2.name == "TestDevice2"
        assert adv2.tx_power == -10
        assert adv2.connectable is False

    def test_roundtrip_connection_and_read(self, tmp_path: Path) -> None:
        """Record connection with reads, replay returns same data."""
        import asyncio

        from brat.backends.replay import ReplayBackend
        from brat.core.evidence import SessionWriter

        # Create a recorded session with connection and reads
        session_path = tmp_path / "session.jsonl"
        writer = SessionWriter(session_path)

        writer.write("connect", address="AA:BB:CC:DD:EE:FF")
        writer.write("connected", address="AA:BB:CC:DD:EE:FF")
        writer.write("read", uuid="00002a19-0000-1000-8000-00805f9b34fb", value=b"\x64")  # Battery 100%
        writer.write("disconnect", address="AA:BB:CC:DD:EE:FF")
        writer.close()

        # Replay the session
        backend = ReplayBackend(session_path)
        asyncio.run(backend.open())

        # Connect and read
        conn = asyncio.run(backend.connect("AA:BB:CC:DD:EE:FF"))
        assert conn.connected

        value = asyncio.run(conn.read_characteristic("00002a19-0000-1000-8000-00805f9b34fb"))
        assert value == b"\x64"  # Same as recorded

        asyncio.run(conn.disconnect())
        asyncio.run(backend.close())
