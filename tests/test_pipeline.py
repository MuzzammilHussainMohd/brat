"""Stage 3-5 loop: hypotheses, verification, retries, emission, file exchange.

The model is replaced by answers derived from ground truth (correct, or
deliberately wrong), passed through the real LLMClient so they are validated
against the real answer schemas.
"""

import copy
import json
from pathlib import Path

import pytest

from brat.core.profile import Profile
from brat.core.semantics import parse_semantics
from brat.learn.hypothesis import Evidence, framing_prompt
from brat.learn.llm import LLMClient, LLMConfig
from brat.learn.llm.client import BackendResponse
from brat.learn.pipeline import learn, write_profile
from brat.learn.score import aggregate, score
from brat.learn.synth import synthesize

TRUTH = Path(__file__).parent / "fixtures" / "vitalpatch_truth.yaml"


@pytest.fixture
def truth():
    return Profile.load(TRUTH)


@pytest.fixture
def trace(truth):
    return synthesize(truth, sessions=3, steps=12, seed=1).trace


def framing_answer(truth: Profile) -> dict:
    proto = truth.protocol_config
    fields = [
        {
            "name": f["name"],
            "type": f["type"],
            "value": f.get("value"),
            "length_of": f.get("length_of"),
            "length_from": f.get("length_from"),
            "description": "",
        }
        for f in proto["frame"]["fields"]
    ]
    crc = proto.get("crc") or {"algorithm": "none", "byte_order": "big", "covers": []}
    return {
        "fields": fields,
        "command_field": "cmd",
        "payload_field": "payload",
        "checksum": {
            "algorithm": crc["algorithm"],
            "byte_order": crc.get("byte_order", "big"),
            "covers": crc.get("covers", []),
        },
        "rationale": "from truth",
        "evidence": [],
        "confidence": 0.9,
    }


def messages_answer(truth: Profile) -> dict:
    sem = parse_semantics(truth.protocol_config)
    messages = []
    for m in sem.messages:
        messages.append(
            {
                "cmd": m.cmd,
                "uuid": m.uuid,
                "direction": m.direction,
                "name": m.name,
                "reply_to": m.reply_to,
                "header": [{"field": k, "value": v} for k, v in m.header.items()],
                "payload": [
                    {
                        "name": f.name,
                        "type": f.type,
                        "offset": f.offset,
                        "length": f.length,
                        "semantic": f.semantic,
                        "scale": f.scale,
                        "unit": None,
                        "clinical": None
                        if not f.clinical
                        else {
                            "quantity": f.clinical.quantity,
                            "unit": f.clinical.unit,
                            "plausible_range": list(f.clinical.plausible_range or []),
                            "decisions": f.clinical.decisions,
                        },
                        "description": "",
                        "confidence": 0.8,
                        "evidence": ["M0"],
                    }
                    for f in m.payload
                ],
            }
        )
    sm = sem.state_machine
    return {
        "messages": messages,
        "rationale": "from truth",
        "state_machine": {
            "initial": sm.initial,
            "states": sm.states,
            "transitions": [
                {"from": t.source, "to": t.target, "on_cmd": t.on_cmd, "direction": t.direction}
                for t in sm.transitions
            ],
        },
    }


class Scripted:
    """Answers per task, in order; records the prompts it was given."""

    def __init__(self, **answers):
        self.answers = {k: list(v) for k, v in answers.items()}
        self.prompts: dict[str, list[str]] = {}

    def call(self, system, user, schema, schema_name):
        self.prompts.setdefault(schema_name, []).append(user)
        answer = self.answers[schema_name].pop(0)
        return BackendResponse(
            json.dumps(answer), "end_turn", "scripted", {"input_tokens": 1, "output_tokens": 1}, {}
        )


def _client(backend, **cfg):
    return LLMClient(LLMConfig(provider="anthropic", model="scripted", **cfg), backend=backend)


def test_correct_answers_produce_a_verified_profile_that_scores_perfectly(truth, trace):
    backend = Scripted(framing=[framing_answer(truth)], messages=[messages_answer(truth)])
    result = learn(Evidence(trace=trace), _client(backend), "vp_learned", base_profile=truth)
    assert result.status == "done", result.notes
    learned = Profile.from_dict(result.profile)
    assert learned.validate() == []
    headline = aggregate([score(learned, truth)])["headline"]
    assert headline["frame_boundary_f1"] == 1.0 and headline["semantic_accuracy"] == 1.0
    assert result.emulation["ok"] == result.emulation["requests"] > 0
    first_field = result.profile["protocol"]["messages"][0]["payload"][0]
    assert (
        first_field["provenance"]["method"] == "llm"
        and first_field["provenance"]["verified"] == "offline"
    )


def test_a_rejected_framing_is_retried_with_the_counterexample(truth, trace):
    wrong = framing_answer(truth)
    wrong["checksum"]["byte_order"] = "big"
    backend = Scripted(framing=[wrong, framing_answer(truth)], messages=[messages_answer(truth)])
    result = learn(Evidence(trace=trace), _client(backend), "vp", base_profile=truth)
    framing_attempts = [a for a in result.attempts if a.task == "framing"]
    assert [a.verdict["passed"] for a in framing_attempts] == [False, True]
    assert "checksum does not match" in backend.prompts["framing"][1]
    assert "REJECTED BY VERIFICATION" in backend.prompts["framing"][1]
    assert result.status == "done"


def test_iteration_cap_stops_a_hopeless_loop(truth, trace):
    wrong = framing_answer(truth)
    wrong["checksum"]["algorithm"] = "crc8"
    backend = Scripted(framing=[wrong] * 2, messages=[])
    result = learn(Evidence(trace=trace), _client(backend), "vp", max_iterations=2)
    assert result.status == "failed" and result.profile is None
    assert any("never verified" in n for n in result.notes)


def test_without_verification_a_wrong_answer_is_accepted(truth, trace):
    wrong = framing_answer(truth)
    wrong["checksum"]["byte_order"] = "big"
    backend = Scripted(framing=[wrong], messages=[messages_answer(truth)])
    result = learn(Evidence(trace=trace), _client(backend), "vp", base_profile=truth, verify=False)
    assert result.status == "done"
    assert (
        score(Profile.from_dict(result.profile), truth)["frame"]["checksum"]["byte_order"] is False
    )


def test_without_traffic_nothing_is_claimed_verified(truth):
    backend = Scripted(framing=[framing_answer(truth)], messages=[messages_answer(truth)])
    result = learn(Evidence(), _client(backend), "vp", base_profile=truth)
    assert any("accepted unverified" in n for n in result.notes)
    fields = [f for m in result.profile["protocol"]["messages"] for f in m["payload"]]
    assert all(f["provenance"]["verified"] == "none" for f in fields)


def test_prompts_respect_ablation(truth, trace):
    bundle = {
        "uuids": ["u"],
        "strings": {"fmt": "%d bpm"},
        "methods": [
            {
                "class": "a.B",
                "method": "parse",
                "descriptor": "([B)V",
                "reason": "uses UUID",
                "source": "int x = b[0] & 255;",
            }
        ],
    }
    with_code = framing_prompt(Evidence(bundles=[bundle], trace=trace))
    assert "[M0] a.B.parse" in with_code and "%d bpm" in with_code and "c35a" in with_code
    no_code = framing_prompt(Evidence(trace=trace))
    assert "APP CODE: not provided" in no_code
    no_traffic = framing_prompt(Evidence(bundles=[bundle]))
    assert "CAPTURED FRAMES: not provided" in no_traffic


def test_file_exchange_pauses_and_resumes(truth, trace, tmp_path):
    exchange = tmp_path / "exchange"
    client = LLMClient(
        LLMConfig(provider="file", model="claude-code-agent", exchange_dir=str(exchange))
    )
    first = learn(Evidence(trace=trace), client, "vp", base_profile=truth)
    assert first.status == "pending" and first.pending.endswith(".prompt.json")
    prompt = json.loads(Path(first.pending).read_text())
    assert prompt["task"] == "framing" and "schema" in prompt and "c35a" in prompt["user"]
    Path(first.pending.replace(".prompt.json", ".response.json")).write_text(
        json.dumps(framing_answer(truth))
    )

    second = learn(Evidence(trace=trace), client, "vp", base_profile=truth)
    assert second.status == "pending" and "messages-" in second.pending
    Path(second.pending.replace(".prompt.json", ".response.json")).write_text(
        json.dumps(messages_answer(truth))
    )

    third = learn(Evidence(trace=trace), client, "vp", base_profile=truth)
    assert third.status == "done"
    path = write_profile(third.profile, tmp_path / "vp.yaml")
    assert Profile.load(path).validate() == []


def test_wrong_temperature_byte_order_is_caught_by_the_clinical_range(truth, trace):
    wrong = messages_answer(truth)
    reading = next(m for m in wrong["messages"] if m["name"] == "READING")
    reading["payload"][1]["type"] = "s16be"
    backend = Scripted(framing=[framing_answer(truth)], messages=[wrong, messages_answer(truth)])
    result = learn(Evidence(trace=trace), _client(backend), "vp", base_profile=truth)
    assert "plausible range" in backend.prompts["messages"][1]
    assert result.status == "done"


def test_widening_the_stated_range_cannot_hide_a_wrong_byte_order(truth, trace):
    wrong = messages_answer(truth)
    reading = next(m for m in wrong["messages"] if m["name"] == "READING")
    reading["payload"][1]["type"] = "s16be"
    reading["payload"][1]["clinical"]["plausible_range"] = [
        -400,
        400,
    ]  # stated range now accepts anything
    backend = Scripted(framing=[framing_answer(truth)], messages=[wrong, messages_answer(truth)])
    result = learn(Evidence(trace=trace), _client(backend), "vp", base_profile=truth)
    first = next(a for a in result.attempts if a.task == "messages")
    assert first.verdict["passed"] is False
    assert any("limits any real measurement" in f for f in first.verdict["failures"])
    assert any("wider than the reference limits" in n for n in first.verdict["notes"])


def test_emulation_rules_use_the_profiles_own_field_names(truth, trace):
    framing = framing_answer(truth)
    for f in framing["fields"]:
        if f["name"] == "cmd":
            f["name"] = "opcode"
    framing["command_field"] = "opcode"
    framing["checksum"]["covers"] = [
        "opcode" if c == "cmd" else c for c in framing["checksum"]["covers"]
    ]
    backend = Scripted(framing=[framing], messages=[messages_answer(truth)])
    result = learn(Evidence(trace=trace), _client(backend), "vp", base_profile=truth)
    assert result.profile["protocol"]["roles"] == {"command": "opcode"}
    assert result.emulation["ok"] == result.emulation["requests"] > 0


def test_scoring_treats_equivalent_modelling_choices_as_equal(truth):
    other = copy.deepcopy(truth.to_dict())
    proto = other["protocol"]
    record = next(m for m in proto["messages"] if m["name"] == "HISTORY_RECORD")
    record["direction"], record["reply_to"] = "response", "0x30"  # reply instead of push
    for t in proto["state_machine"]["transitions"]:
        if t["on_cmd"] == "0x01":
            t["on_cmd"], t["direction"] = "0x81", "response"  # on HELLO's reply
    for m in proto["messages"]:
        for f in m["payload"]:
            if f.get("clinical", {}).get("quantity") == "skin_temperature":
                f["clinical"]["quantity"], f["clinical"]["unit"] = "Skin Temperature", "degC"
    other["device"]["slug"] = "equivalent"
    result = score(Profile.from_dict(other), truth)
    assert result["payload"]["boundaries"]["f1"] == 1.0
    assert result["payload"]["clinical"]["accuracy"] == 1.0
    assert result["state_machine"]["gating_commands"]["f1"] == 1.0
    assert result["payload"]["direction"]["accuracy"] < 1.0  # still reported
