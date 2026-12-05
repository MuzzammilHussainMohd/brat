"""Profile schema v2: payload layouts, state machine, clinical tags."""

import math
from pathlib import Path

import pytest

from brat.core.profile import Profile, load_profile
from brat.core.semantics import (
    MessageSpec,
    PayloadField,
    SemanticsError,
    StateMachine,
    parse_semantics,
)

TRUTH = Path(__file__).parent / "fixtures" / "glucosense_truth.yaml"


def test_truth_fixture_is_v2_and_valid():
    truth = Profile.load(TRUTH)
    assert truth.schema_version == 2
    assert truth.to_dict()["brat_profile_version"] == 2
    assert truth.validate() == []
    assert truth.evaluation["category"] == "custom_known"


def test_v1_profile_has_no_semantics():
    assert parse_semantics(load_profile("glucosense").protocol_config) is None


def test_v1_engine_ignores_v2_blocks():
    """Adding semantics must not change a single byte the engine emits."""
    v1 = load_profile("glucosense").protocol
    v2 = Profile.load(TRUTH).protocol
    request = bytes.fromhex("7e00001020300000af0cef")
    assert [r[1] for r in v1.responses_for(v1.decode(request))] == [
        r[1] for r in v2.responses_for(v2.decode(request))
    ]


def test_golden_status_reply_decodes_through_truth():
    truth = Profile.load(TRUTH)
    semantics = parse_semantics(truth.protocol_config)
    frame = truth.protocol.decode(bytes.fromhex("7e00011020300008006e000101000001644aef"))
    values = semantics.message(0x30, "response").decode(frame.payload)
    assert values["glucose"] == 110
    assert values["firmware_version"] == bytes.fromhex("01000001")
    field = semantics.message(0x30, "response").payload[0]
    assert field.clinical.plausible_range == (40.0, 400.0)


def test_offsets_are_computed_and_round_trip():
    msg = MessageSpec.from_dict(
        {
            "cmd": 0x30,
            "direction": "response",
            "payload": [
                {"name": "a", "type": "u16le"},
                {"name": "b", "type": "s8"},
                {"name": "c", "type": "bytes"},
            ],
        }
    )
    assert [f.offset for f in msg.payload] == [0, 2, 3]
    data = msg.encode({"a": 513, "b": -2, "c": b"xyz"})
    assert data == bytes.fromhex("0102fe78797a")
    assert msg.decode(data) == {"a": 513, "b": -2, "c": b"xyz"}
    assert msg.boundaries() == {0, 2, 3}


@pytest.mark.parametrize(
    "payload, error",
    [
        (
            [{"name": "a", "type": "u16be", "offset": 0}, {"name": "b", "type": "u8", "offset": 1}],
            "overlap",
        ),
        ([{"name": "a", "type": "bytes"}, {"name": "b", "type": "u8"}], "only the last field"),
        ([{"name": "a", "type": "u8"}, {"name": "a", "type": "u8"}], "duplicate"),
        ([{"name": "a", "type": "f64"}], "unknown type"),
        ([{"name": "a", "type": "u8", "length": 2}], "length only applies"),
        (
            [{"name": "a", "type": "u8", "clinical": {"quantity": "x", "plausible_range": [5, 1]}}],
            "low < high",
        ),
        ([{"name": "a", "type": "u8", "provenance": {"confidence": 2}}], "0..1"),
    ],
)
def test_bad_layouts_are_rejected(payload, error):
    with pytest.raises(SemanticsError, match=error):
        MessageSpec.from_dict({"cmd": 1, "payload": payload})


def test_state_machine_rejects_undeclared_states():
    with pytest.raises(SemanticsError, match="undeclared"):
        StateMachine.from_dict(
            {"states": ["a"], "transitions": [{"from": "a", "to": "b", "on_cmd": 1}]}
        )


def test_sfloat_matches_ieee_11073():
    field = PayloadField(name="t", type="sfloat", offset=0)
    assert field.decode(bytes.fromhex("6ef0")) == pytest.approx(11.0)
    assert field.decode(field.encode(36.6)) == pytest.approx(36.6)
    assert math.isnan(field.decode(bytes.fromhex("ff07")))


def test_float11073_round_trips():
    field = PayloadField(name="t", type="float", offset=0)
    assert field.decode(field.encode(-12.25)) == pytest.approx(-12.25)


def test_profile_with_bad_semantics_fails_validation(tmp_path):
    truth = Profile.load(TRUTH)
    truth.protocol_config["messages"][0]["direction"] = "sideways"
    assert any("semantics" in p for p in truth.validate())


def test_reply_to_links_a_response_to_its_request():
    truth = Profile.load(Path(__file__).parent / "fixtures" / "vitalpatch_truth.yaml")
    semantics = parse_semantics(truth.protocol_config)
    reply = semantics.reply_for(0x01)
    assert reply.cmd == 0x81 and reply.reply_to == 0x01
    assert semantics.reply_for(0x30) is None  # HISTORY answers with pushes
    assert MessageSpec.from_dict(reply.to_dict()).reply_to == 0x01


def test_reply_to_is_only_for_responses():
    with pytest.raises(SemanticsError, match="reply_to"):
        MessageSpec.from_dict({"cmd": 0x01, "direction": "request", "reply_to": 0x02})


def test_gatt_native_messages_are_keyed_by_characteristic():
    msg = MessageSpec.from_dict(
        {
            "uuid": "2A1C",
            "direction": "push",
            "name": "Temperature Measurement",
            "payload": [
                {"name": "flags", "type": "u8", "semantic": "measurement_flags"},
                {"name": "temperature", "type": "float", "semantic": "body_temperature"},
            ],
        }
    )
    assert msg.cmd is None and msg.uuid == "00002a1c-0000-1000-8000-00805f9b34fb"
    assert msg.key == ("00002a1c-0000-1000-8000-00805f9b34fb", "push")
    assert MessageSpec.from_dict(msg.to_dict()).key == msg.key
    with pytest.raises(SemanticsError, match="cmd .* or uuid"):
        MessageSpec.from_dict({"direction": "push", "payload": []})
