"""Coverage tests for brat/backends/replay.py.

Target: ≥85% coverage on replay module.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from brat.backends.replay import ReplayBackend, ReplayConnection
from brat.model.gatt import Characteristic


class TestReplayBackend:
    """Tests for ReplayBackend."""

    def test_name(self) -> None:
        """Backend name is 'replay'."""
        backend = ReplayBackend(Path("/nonexistent"))
        assert backend.name == "replay"

    def test_capabilities(self) -> None:
        """Backend has correct capabilities."""
        from brat.backends.base import Capability

        backend = ReplayBackend(Path("/nonexistent"))
        caps = backend.capabilities
        assert Capability.REPLAY in caps
        assert Capability.SCAN_PASSIVE in caps
        assert Capability.CONNECT in caps
        assert Capability.GATT_CLIENT in caps

    @pytest.mark.asyncio
    async def test_open_loads_events(self, tmp_path: Path) -> None:
        """open() loads JSONL events."""
        session_file = tmp_path / "session.jsonl"
        events = [
            {"op": "advertisement", "t": 0.0, "address": "AA:BB:CC:DD:EE:FF"},
            {"op": "advertisement", "t": 0.1, "address": "11:22:33:44:55:66"},
        ]
        session_file.write_text("\n".join(json.dumps(e) for e in events))

        backend = ReplayBackend(session_file)
        await backend.open()

        assert len(backend._events) == 2

    @pytest.mark.asyncio
    async def test_close_clears_events(self, tmp_path: Path) -> None:
        """close() clears loaded events."""
        session_file = tmp_path / "session.jsonl"
        session_file.write_text('{"op": "test"}\n')

        backend = ReplayBackend(session_file)
        await backend.open()
        assert len(backend._events) == 1

        await backend.close()
        assert len(backend._events) == 0

    @pytest.mark.asyncio
    async def test_scan_yields_advrecords(self, tmp_path: Path) -> None:
        """scan() yields AdvRecord objects."""
        session_file = tmp_path / "session.jsonl"
        events = [
            {
                "op": "advertisement",
                "t": 0.0,
                "address": "AA:BB:CC:DD:EE:FF",
                "address_type": "public",
                "rssi": -50,
                "name": "Device1",
                "service_uuids": ["00001800-0000-1000-8000-00805f9b34fb"],
                "manufacturer_data": {"89": "0102"},
                "service_data": {"1800": "0304"},
                "tx_power": -10,
                "connectable": True,
            },
        ]
        session_file.write_text("\n".join(json.dumps(e) for e in events))

        backend = ReplayBackend(session_file)
        await backend.open()

        records = []
        async for adv in backend.scan(timeout=1.0):
            records.append(adv)

        assert len(records) == 1
        assert records[0].address.value == "AA:BB:CC:DD:EE:FF"
        assert records[0].name == "Device1"
        assert records[0].rssi == -50

    @pytest.mark.asyncio
    async def test_scan_respects_timeout(self, tmp_path: Path) -> None:
        """scan() stops at timeout."""
        session_file = tmp_path / "session.jsonl"
        events = [
            {"op": "advertisement", "t": 0.1, "address": "AA:BB:CC:DD:EE:FF"},
            {"op": "advertisement", "t": 5.0, "address": "11:22:33:44:55:66"},
        ]
        session_file.write_text("\n".join(json.dumps(e) for e in events))

        backend = ReplayBackend(session_file)
        await backend.open()

        records = []
        async for adv in backend.scan(timeout=1.0):
            records.append(adv)

        assert len(records) == 1  # Second event beyond timeout

    @pytest.mark.asyncio
    async def test_scan_handles_data_subfield(self, tmp_path: Path) -> None:
        """scan() handles events with data subfield."""
        session_file = tmp_path / "session.jsonl"
        events = [
            {
                "op": "advertisement",
                "t": 0.0,
                "data": {
                    "address": "AA:BB:CC:DD:EE:FF",
                    "address_type": "public",
                    "rssi": -60,
                },
            },
        ]
        session_file.write_text("\n".join(json.dumps(e) for e in events))

        backend = ReplayBackend(session_file)
        await backend.open()

        records = []
        async for adv in backend.scan(timeout=1.0):
            records.append(adv)

        assert len(records) == 1
        assert records[0].rssi == -60

    @pytest.mark.asyncio
    async def test_connect_returns_connection(self, tmp_path: Path) -> None:
        """connect() returns ReplayConnection."""
        session_file = tmp_path / "session.jsonl"
        session_file.write_text('{"op": "connect", "address": "AA:BB:CC:DD:EE:FF"}\n')

        backend = ReplayBackend(session_file)
        await backend.open()

        conn = await backend.connect("AA:BB:CC:DD:EE:FF")
        assert isinstance(conn, ReplayConnection)
        assert conn.address == "AA:BB:CC:DD:EE:FF"


class TestReplayConnection:
    """Tests for ReplayConnection."""

    def _make_connection(
        self,
        events: list[dict],
    ) -> ReplayConnection:
        """Create a connection with given events."""
        return ReplayConnection("AA:BB:CC:DD:EE:FF", events, 0)

    def test_address(self) -> None:
        """Connection has correct address."""
        conn = self._make_connection([])
        assert conn.address == "AA:BB:CC:DD:EE:FF"

    def test_connected_initially_true(self) -> None:
        """Connection starts connected."""
        conn = self._make_connection([])
        assert conn.connected is True

    @pytest.mark.asyncio
    async def test_disconnect(self) -> None:
        """disconnect() sets connected to False."""
        conn = self._make_connection([])
        await conn.disconnect()
        assert conn.connected is False

    @pytest.mark.asyncio
    async def test_discover_services_empty(self) -> None:
        """discover_services returns empty if no event."""
        conn = self._make_connection([])
        services = await conn.discover_services()
        assert services == []

    @pytest.mark.asyncio
    async def test_discover_services_parses(self) -> None:
        """discover_services parses service structure."""
        events = [
            {
                "op": "services",
                "data": {
                    "services": [
                        {
                            "uuid": "00001800-0000-1000-8000-00805f9b34fb",
                            "handle": 1,
                            "characteristics": [
                                {
                                    "uuid": "00002a00-0000-1000-8000-00805f9b34fb",
                                    "handle": 2,
                                    "properties": 2,  # READ
                                    "descriptors": [
                                        {
                                            "uuid": "00002902-0000-1000-8000-00805f9b34fb",
                                            "handle": 3,
                                        }
                                    ],
                                }
                            ],
                        }
                    ]
                },
            }
        ]
        conn = self._make_connection(events)
        services = await conn.discover_services()

        assert len(services) == 1
        assert services[0].uuid == "00001800-0000-1000-8000-00805f9b34fb"
        assert len(services[0].characteristics) == 1
        assert len(services[0].characteristics[0].descriptors) == 1

    @pytest.mark.asyncio
    async def test_discover_services_cached(self) -> None:
        """discover_services caches result."""
        events = [
            {
                "op": "services",
                "data": {"services": []},
            }
        ]
        conn = self._make_connection(events)

        services1 = await conn.discover_services()
        services2 = await conn.discover_services()

        assert services1 is services2  # Same object

    @pytest.mark.asyncio
    async def test_read_characteristic_by_object(self) -> None:
        """read_characteristic with Characteristic object."""
        events = [
            {
                "op": "read",
                "uuid": "00002a00-0000-1000-8000-00805f9b34fb",
                "value": "0102030405",
            }
        ]
        conn = self._make_connection(events)

        char = Characteristic(
            uuid="00002a00-0000-1000-8000-00805f9b34fb",
            handle=2,
        )
        value = await conn.read_characteristic(char)
        assert value == bytes.fromhex("0102030405")

    @pytest.mark.asyncio
    async def test_read_characteristic_by_string(self) -> None:
        """read_characteristic with UUID string."""
        events = [
            {
                "op": "read",
                "uuid": "00002a00",
                "value": "aabbcc",
            }
        ]
        conn = self._make_connection(events)

        value = await conn.read_characteristic("00002a00")
        assert value == bytes.fromhex("aabbcc")

    @pytest.mark.asyncio
    async def test_read_characteristic_not_found(self) -> None:
        """read_characteristic returns empty if not found."""
        conn = self._make_connection([])

        value = await conn.read_characteristic("00002a00")
        assert value == b""

    @pytest.mark.asyncio
    async def test_read_characteristic_data_subfield(self) -> None:
        """read_characteristic handles data subfield."""
        events = [
            {
                "op": "read",
                "data": {
                    "uuid": "00002a00",
                    "value": "ddeeff",
                },
            }
        ]
        conn = self._make_connection(events)

        value = await conn.read_characteristic("00002a00")
        assert value == bytes.fromhex("ddeeff")

    @pytest.mark.asyncio
    async def test_write_characteristic_by_object(self) -> None:
        """write_characteristic with Characteristic object."""
        events = [
            {
                "op": "write",
                "uuid": "00002a00",
                "value": "0102",  # Expected value
            }
        ]
        conn = self._make_connection(events)

        char = Characteristic(uuid="00002a00", handle=2)
        await conn.write_characteristic(char, b"\x01\x02")  # Should not raise

    @pytest.mark.asyncio
    async def test_write_characteristic_by_string(self) -> None:
        """write_characteristic with UUID string."""
        events = [
            {
                "op": "write",
                "uuid": "00002a00",
                "value": "0102",  # Expected value
            }
        ]
        conn = self._make_connection(events)

        await conn.write_characteristic("00002a00", b"\x01\x02")  # Should not raise

    @pytest.mark.asyncio
    async def test_write_characteristic_not_found(self) -> None:
        """write_characteristic with no matching event."""
        conn = self._make_connection([])
        await conn.write_characteristic("00002a00", b"\x01\x02")  # Should not raise

    @pytest.mark.asyncio
    async def test_write_characteristic_diverges(self) -> None:
        """write_characteristic raises on value mismatch."""
        from brat.backends.replay import ReplayDivergedError

        events = [
            {
                "op": "write",
                "uuid": "00002a00",
                "value": "aabbcc",  # Different value
            }
        ]
        conn = self._make_connection(events)

        with pytest.raises(ReplayDivergedError, match="diverged"):
            await conn.write_characteristic("00002a00", b"\x01\x02")


class TestReplayBackendGetEvents:
    """Tests for internal event methods."""

    @pytest.mark.asyncio
    async def test_get_events(self, tmp_path: Path) -> None:
        """_get_events returns events of given type."""
        session_file = tmp_path / "session.jsonl"
        events = [
            {"op": "advertisement", "t": 0.0},
            {"op": "connect", "t": 0.1},
            {"op": "advertisement", "t": 0.2},
        ]
        session_file.write_text("\n".join(json.dumps(e) for e in events))

        backend = ReplayBackend(session_file)
        await backend.open()

        adv_events = backend._get_events("advertisement")
        assert len(adv_events) == 2

    @pytest.mark.asyncio
    async def test_advance_to(self, tmp_path: Path) -> None:
        """_advance_to moves to next event of type."""
        session_file = tmp_path / "session.jsonl"
        events = [
            {"op": "advertisement", "t": 0.0},
            {"op": "connect", "t": 0.1},
            {"op": "services", "t": 0.2},
        ]
        session_file.write_text("\n".join(json.dumps(e) for e in events))

        backend = ReplayBackend(session_file)
        await backend.open()

        event = backend._advance_to("connect")
        assert event is not None
        assert event["op"] == "connect"

    @pytest.mark.asyncio
    async def test_advance_to_not_found(self, tmp_path: Path) -> None:
        """_advance_to returns None if not found."""
        session_file = tmp_path / "session.jsonl"
        session_file.write_text('{"op": "advertisement"}\n')

        backend = ReplayBackend(session_file)
        await backend.open()

        event = backend._advance_to("nonexistent")
        assert event is None
