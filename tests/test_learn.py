"""Trace format, synthetic captures, variants, and scoring."""

import copy
import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from brat.cli.app import app
from brat.cli.registry import register_commands
from brat.core.infer import infer, to_protocol_config
from brat.core.profile import Profile
from brat.learn.score import aggregate, prf, score
from brat.learn.synth import VARIANTS, SynthError, make_variant, synthesize
from brat.learn.trace import Trace, TraceError, from_drive_log, from_session_log, load_any

register_commands(app)
runner = CliRunner()

TRUTH = Path(__file__).parent / "fixtures" / "glucosense_truth.yaml"


@pytest.fixture
def truth():
    return Profile.load(TRUTH)


def _profile(protocol: dict, slug: str = "inferred") -> Profile:
    return Profile.from_dict({"device": {"slug": slug}, "protocol": protocol})


# -- trace -------------------------------------------------------------------


def test_session_log_converts_with_directions_ops_and_midnight_wrap():
    log = {
        "connected_at": "23:59:59",
        "entries": [
            {"seq": 0, "timestamp": "23:59:59.500", "direction": "rx", "hex": "7e01"},
            {
                "seq": 1,
                "timestamp": "00:00:00.250",
                "direction": "tx",
                "hex": "7e02",
                "origin": "protocol-response",
                "label": "ack",
            },
            {
                "seq": 2,
                "timestamp": "00:00:01.000",
                "direction": "tx",
                "hex": "aa",
                "origin": "read-reply",
            },
        ],
    }
    trace = from_session_log(log)
    assert [(e.dir, e.op) for e in trace.events] == [
        ("c2p", "write"),
        ("p2c", "notify"),
        ("p2c", "read"),
    ]
    assert [e.t for e in trace.events] == [0.0, 0.75, 1.5]
    assert trace.events[1].annotations["label"] == "ack"


def test_drive_log_converts():
    trace = from_drive_log({"steps": [{"sent": "7e30", "replies": ["7e31", "7e32"]}]})
    assert [(e.dir, e.data.hex()) for e in trace.events] == [
        ("c2p", "7e30"),
        ("p2c", "7e31"),
        ("p2c", "7e32"),
    ]


def test_trace_round_trips_and_load_any_detects_formats(tmp_path):
    trace = from_drive_log({"steps": [{"sent": "01", "replies": ["02"]}]})
    path = trace.save(tmp_path / "t.jsonl")
    assert [e.to_dict() for e in Trace.load(path).events] == [e.to_dict() for e in trace.events]
    assert load_any(path).source == "drive-log"

    session = tmp_path / "s.json"
    session.write_text(json.dumps({"entries": [{"seq": 0, "direction": "rx", "hex": "01"}]}))
    assert load_any(session).source == "session-log"

    bad = tmp_path / "bad.json"
    bad.write_text("{}")
    with pytest.raises(TraceError):
        load_any(bad)


# -- synthesis ---------------------------------------------------------------


def test_synthesis_is_reproducible_and_decodes(truth):
    a = synthesize(truth, sessions=2, steps=6, seed=3)
    b = synthesize(truth, sessions=2, steps=6, seed=3)
    assert a.trace.frames() == b.trace.frames()
    assert a.trace.frames() != synthesize(truth, sessions=2, steps=6, seed=4).trace.frames()
    for event in a.trace.events:
        frame = truth.protocol.decode(event.data)
        assert frame is not None and frame.checksum_ok


def test_synthesis_follows_the_state_machine_and_echoes(truth):
    cap = synthesize(truth, sessions=1, steps=3, seed=0)
    assert cap.labels[0]["name"] == "AUTH" and cap.labels[0]["direction"] == "request"
    request, reply = (truth.protocol.decode(e.data) for e in cap.trace.events[:2])
    assert reply.payload[:8] == request.payload[:8]  # identifier echoed
    assert reply.values["direction"] == 1


def test_labels_are_kept_out_of_the_trace(truth):
    cap = synthesize(truth, sessions=1, steps=3, seed=0)
    assert all(not e.annotations for e in cap.trace.events)
    assert len(cap.labels) == len(cap.trace.events)


def test_glucose_values_stay_in_plausible_range(truth):
    cap = synthesize(truth, sessions=3, steps=20, seed=1)
    for event, label in zip(cap.trace.events, cap.labels):
        if label["name"] == "STATUS" and label["direction"] == "response":
            glucose = int.from_bytes(truth.protocol.decode(event.data).payload[:2], "big")
            assert 40 <= glucose <= 400


def test_synthesis_needs_a_messages_block():
    from brat.core.profile import load_profile

    with pytest.raises(SynthError, match="messages"):
        synthesize(load_profile("glucosense"))


@pytest.mark.parametrize("name", sorted(VARIANTS))
def test_every_variant_is_valid_and_self_consistent(truth, name):
    variant = make_variant(truth, name)
    assert variant.evaluation["category"] == "synthetic_variant"
    for frame in synthesize(variant, sessions=1, steps=4, seed=2).trace.frames():
        decoded = variant.protocol.decode(frame)
        assert decoded is not None and decoded.checksum_ok


def test_variants_change_the_wire_format(truth):
    base = synthesize(truth, sessions=1, steps=4, seed=2).trace.frames()
    assert (
        synthesize(make_variant(truth, "len-le"), sessions=1, steps=4, seed=2).trace.frames()
        != base
    )


def test_unknown_variant_is_rejected(truth):
    with pytest.raises(SynthError, match="unknown variant"):
        make_variant(truth, "rot13")


# -- scoring -----------------------------------------------------------------


def test_prf_counts_finding_nothing_as_zero():
    assert prf(0, 0, 5)["f1"] == 0.0
    assert prf(0, 0, 0)["f1"] is None
    assert prf(3, 1, 0)["precision"] == 0.75


def test_truth_scores_perfectly_against_itself(truth):
    headline = aggregate([score(truth, truth)])["headline"]
    assert all(v == 1.0 for k, v in headline.items() if k != "n")


def test_damaged_copy_scores_lower_in_the_right_places(truth):
    damaged = copy.deepcopy(truth.to_dict())
    proto = damaged["protocol"]
    status = next(
        m for m in proto["messages"] if m["cmd"] == "0x30" and m["direction"] == "response"
    )
    status["payload"][0]["type"] = "u16le"  # wrong endianness
    status["payload"][0]["semantic"] = "heart_rate"  # wrong meaning
    proto["crc"]["byte_order"] = "little"  # wrong checksum order
    damaged["device"]["slug"] = "damaged"
    result = score(Profile.from_dict(damaged), truth)
    assert result["frame"]["checksum"]["byte_order"] is False
    assert result["payload"]["endianness"]["accuracy"] < 1.0
    assert result["payload"]["semantics"]["accuracy"] < 1.0
    assert result["payload"]["boundaries"]["f1"] == 1.0  # layout itself still right


def test_profile_without_protocol_scores_zero_not_undefined(truth):
    blob = _profile({"name": "x", "frame": {"fields": [{"name": "b", "type": "bytes"}]}})
    result = score(blob, truth)
    assert result["frame"]["boundaries"]["f1"] == 0.0  # one undivided blob
    assert result["payload"]["boundaries"]["f1"] == 0.0
    empty = score(Profile.from_dict({"device": {"slug": "empty"}}), truth)
    assert empty["frame"] is None and empty["commands"]["f1"] == 0.0


def test_algorithmic_baseline_recovers_framing_but_not_meaning(truth):
    frames = synthesize(truth, sessions=3, steps=12, seed=7).trace.frames("c2p")
    baseline = _profile(to_protocol_config(infer(frames)), "baseline")
    result = score(baseline, truth)
    assert result["frame"]["checksum"]["algorithm"] is True
    assert result["commands"]["f1"] == 1.0
    assert result["payload"]["semantics"]["accuracy"] == 0.0


def test_aggregate_keeps_memorisable_specs_out_of_the_headline(truth):
    good = score(truth, truth)
    spec = dict(good, category="standard_spec", memorization_risk=True)
    bad = score(Profile.from_dict({"device": {"slug": "e"}}), truth)
    summary = aggregate([good, spec, bad])
    assert summary["headline"]["n"] == 2
    assert set(summary["by_category"]) == {"custom_known", "standard_spec"}


# -- command line ------------------------------------------------------------


def test_synth_then_score_from_the_command_line(tmp_path):
    out = tmp_path / "cap"
    result = runner.invoke(
        app,
        [
            "--plain",
            "protocol",
            "synth",
            str(TRUTH),
            "--variant",
            "len-le",
            "-o",
            str(out),
            "--seed",
            "5",
        ],
        catch_exceptions=False,
    )
    assert result.exit_code == 0, result.output
    assert {p.name for p in out.iterdir()} == {
        "truth.yaml",
        "trace.jsonl",
        "labels.jsonl",
        "session.json",
    }
    assert Profile.load(out / "truth.yaml").evaluation["variants"] == ["len-le"]
    assert load_any(out / "session.json").frames() == Trace.load(out / "trace.jsonl").frames()

    result = runner.invoke(
        app,
        [
            "--format",
            "json",
            "score",
            str(out / "truth.yaml"),
            str(out / "truth.yaml"),
            "--trace",
            str(out / "trace.jsonl"),
        ],
        catch_exceptions=False,
    )
    assert result.exit_code == 0, result.output
    envelope = json.loads(result.output)
    assert envelope["status"] == "ok"


def test_synth_without_out_dir_is_an_error():
    result = runner.invoke(app, ["protocol", "synth", str(TRUTH)])
    assert result.exit_code != 0


# -- a second ground truth: VitalPatch (invented protocol, LE, KERMIT CRC) ------

VITALPATCH = Path(__file__).parent / "fixtures" / "vitalpatch_truth.yaml"


def test_vitalpatch_truth_synthesises_replies_and_pushes():
    truth = Profile.load(VITALPATCH)
    cap = synthesize(truth, sessions=2, steps=10, seed=4)
    names = [label["name"] for label in cap.labels]
    requests = [label["name"] for label in cap.labels if label["direction"] == "request"]
    assert requests[:3] == ["HELLO", "START_STREAM", "STOP_STREAM"]  # state-machine order
    assert names[:4] == ["HELLO", "HELLO_REPLY", "START_STREAM", "START_STREAM_REPLY"]
    assert {"READING", "HISTORY_RECORD"} & set(names)  # pushes appear
    for event in cap.trace.events:
        frame = truth.protocol.decode(event.data)
        assert frame is not None and frame.checksum_ok
    hello = truth.protocol.decode(cap.trace.events[0].data)
    reply = truth.protocol.decode(cap.trace.events[1].data)
    assert reply.cmd == 0x81 and reply.payload[8:12] == hello.payload[:4]  # nonce echoed


def test_vitalpatch_scores_perfectly_against_itself_and_baseline_fails_framing():
    truth = Profile.load(VITALPATCH)
    assert aggregate([score(truth, truth)])["headline"]["frame_boundary_f1"] == 1.0
    frames = synthesize(truth, sessions=3, steps=12, seed=7).trace.frames("c2p")
    baseline = _profile(to_protocol_config(infer(frames)), "baseline")
    assert score(baseline, truth)["payload"]["semantics"]["accuracy"] == 0.0
