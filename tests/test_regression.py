"""Regression guard for the shipped workflow.

The golden bytes below were captured from the GlucoSense v1 profile before the
learn pipeline existed. If one of these fails, a change has altered what the
Demo Labs workflow puts on the wire - fix the change, not the golden value,
unless the profile itself was deliberately edited.
"""

from unittest import mock

import pytest
import yaml

from brat.cli import build_parser
from brat.core.profile import Profile, available_profiles, load_profile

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
    "argv",
    [
        ["doctor"],
        ["scan"],
        ["enum", "-a", "AA:BB:CC:DD:EE:FF"],
        ["posture", "-a", "AA:BB:CC:DD:EE:FF"],
        ["clone", "-a", "AA:BB:CC:DD:EE:FF"],
        ["impersonate", "-p", "glucosense", "--session-log", "s.json"],
        ["inject", "-p", "glucosense", "--on-cmd", "0x30", "--inject", "00"],
        ["drive", "-p", "glucosense", "-a", "AA:BB:CC:DD:EE:FF", "--send", "30"],
        ["profiles", "validate", "glucosense"],
        ["protocol", "infer", "-s", "s.json"],
        ["protocol", "decode", "-p", "glucosense", "7e00"],
        ["protocol", "synth", "-p", "truth.yaml", "-d", "out"],
        ["score", "a.yaml", "b.yaml"],
        ["learn", "evidence", "app.apk", "-d", "out"],
        ["learn", "score-evidence", "out", "truth.yaml", "--mapping", "mapping.txt"],
        [
            "learn",
            "run",
            "--slug",
            "x",
            "--evidence",
            "ev",
            "--trace",
            "t.jsonl",
            "--exchange",
            "ex",
        ],
    ],
)
def test_existing_command_lines_still_parse(argv):
    args = build_parser().parse_args(argv)
    assert args.command == argv[0]
