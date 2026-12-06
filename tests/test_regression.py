"""Regression guard for the shipped workflow.

The golden bytes below were captured from the GlucoSense v1 profile before the
learn pipeline existed. If one of these fails, a change has altered what the
Demo Labs workflow puts on the wire - fix the change, not the golden value,
unless the profile itself was deliberately edited.
"""

from unittest import mock

import pytest
import yaml
from typer.testing import CliRunner

from brat.cli.app import app
from brat.cli.registry import register_commands
from brat.core.profile import Profile, available_profiles, load_profile

register_commands(app)

runner = CliRunner()

FROZEN_TIME = 1700000000

# cmd -> (request payload, request frame, [(delay, reply frame, label)])
GLUCOSENSE_GOLDEN = {
    0x01: ("", "7e00001020010000605def", [(0.05, "7e00011020010001016971ef", "ping-ack")]),
    0x10: (
        "1122334455667788",
        "7e0000102010000811223344556677881472ef",
        [(0.1, "7e0001102010000911223344556677880120c5ef", "auth-ack")],
    ),
    0x20: ("01", "7e0000102020000101956bef", [(0.05, "7e000110202000020101e324ef", "alarm-ack")]),
    0x30: (
        "",
        "7e00001020300000af0cef",
        [(0.05, "7e00011020300008006e000101000001644aef", "status-resp")],
    ),
    0x40: (
        "",
        "7e00001020400000740def",
        [(0.05, "7e000110204000075400306553f1009f6bef", "telemetry-resp")],
    ),
}


@pytest.fixture
def glucosense():
    return load_profile("glucosense")


def test_every_shipped_profile_loads_and_validates():
    paths = available_profiles()
    assert {p.stem for p in paths} >= {"glucosense", "example_nus_device", "example_wearable"}
    for path in paths:
        assert Profile.load(path).validate() == [], path.name


def test_glucosense_is_still_a_v1_profile(glucosense):
    raw = yaml.safe_load(glucosense.path.read_text())
    assert raw["brat_profile_version"] == 1
    assert glucosense.to_dict()["brat_profile_version"] == 1


@pytest.mark.parametrize("cmd", sorted(GLUCOSENSE_GOLDEN))
def test_glucosense_frames_and_replies_are_unchanged(glucosense, cmd):
    payload, request_hex, replies = GLUCOSENSE_GOLDEN[cmd]
    engine = glucosense.protocol
    request = engine.codec.build({"cmd": cmd, "payload": bytes.fromhex(payload), "direction": 0})
    assert request.hex() == request_hex

    frame = engine.decode(request)
    assert frame is not None and frame.checksum_ok
    with mock.patch("brat.core.protocol.time.time", return_value=FROZEN_TIME):
        got = [(d, b.hex(), label) for d, b, label in engine.responses_for(frame)]
    assert got == replies


def test_glucosense_auth_capture_survives(glucosense):
    engine = glucosense.protocol
    frame = engine.decode(bytes.fromhex(GLUCOSENSE_GOLDEN[0x10][1]))
    engine.responses_for(frame)
    assert engine.session["uid"] == bytes.fromhex("1122334455667788")
    engine.reset_session()
    assert engine.session == {}


def test_profile_round_trip_is_lossless(glucosense, tmp_path):
    out = glucosense.save(tmp_path / "copy.yaml")
    assert Profile.load(out).to_dict() == glucosense.to_dict()


@pytest.mark.parametrize(
    "command,expected_options",
    [
        ("doctor", []),
        ("scan", ["--duration", "--name", "--address", "--min-rssi", "--no-profiles"]),
        ("enum", ["--timeout", "--read-values"]),
        ("posture", ["--timeout", "--profile", "--probe-writes"]),
        ("clone", ["--timeout", "--out"]),
        ("impersonate", ["--name", "--duration"]),
        ("inject", ["--name", "--on-cmd", "--inject", "--duration"]),
        ("drive", ["--cmd", "--timeout"]),
        ("profiles list", []),
        ("profiles show", []),
        ("profiles validate", []),
        ("protocol infer", ["--name", "--min-frames", "--include-tx"]),
        ("protocol decode", ["--session", "--hex", "--include-tx"]),
        ("protocol synth", ["--sessions", "--steps", "--seed", "--out-dir", "--variant"]),
        ("score", ["--trace"]),
        ("learn evidence", ["--jadx", "--max-chars"]),
        ("learn score-evidence", ["--mapping"]),
        ("learn run", ["--out-dir", "--evidence", "--trace", "--profile", "--llm"]),
    ],
)
def test_existing_command_lines_still_parse(command, expected_options):
    """Verify that command options from the Typer CLI are available."""
    result = runner.invoke(app, command.split() + ["--help"], catch_exceptions=False)
    assert result.exit_code == 0, f"{command} --help failed: {result.output}"
    for opt in expected_options:
        assert opt in result.output, f"{command} missing option {opt}"
