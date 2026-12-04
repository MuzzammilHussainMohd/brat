"""Stage 3: ask a model for protocol hypotheses, as schema-checked JSON.

Two tasks, run in order:

    framing   how a frame is built: fields, command field, checksum
    messages  what each message's payload means, and the state machine

Prompts are built deterministically from the evidence bundles (app code) and
the trace (observed frames), so the same inputs always produce the same
request - which is what makes the response cache a reproducibility mechanism.
Either source can be left out for ablation; the prompt then says so.

The answers are converted into ordinary profile blocks. Nothing here trusts
them: `verify.py` decides what survives.
"""

from __future__ import annotations

import json
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..core.checksum import ALGORITHMS
from ..core.protocol import INT_TYPES, ProtocolEngine
from ..core.semantics import CLINICAL_QUANTITIES, PAYLOAD_TYPES, SEMANTIC_LABELS
from .trace import Trace

FRAME_FIELD_TYPES = sorted(INT_TYPES) + ["const", "bytes", "crc"]
MAX_FRAMES_PER_GROUP = 12
DEFAULT_EVIDENCE_CHARS = 30_000

SYSTEM = (
    "You document the wire protocol of a Bluetooth Low Energy device for security research on "
    "devices and apps the researchers own or that are open source. You are given decompiled "
    "companion-app code and/or captured frames. Infer only what the evidence supports, cite the "
    "evidence you used, and lower your confidence where you are guessing. Answer with JSON only."
)


def _nullable(schema: dict) -> dict:
    return {"anyOf": [schema, {"type": "null"}]}


def _obj(properties: dict) -> dict:
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


# ---------------------------------------------------------------------------
# inputs
# ---------------------------------------------------------------------------


@dataclass
class Evidence:
    """What a task may show the model. Either part may be empty (ablation)."""

    bundles: list[dict] = field(default_factory=list)
    trace: Trace | None = None
    gatt: list[dict] = field(default_factory=list)  # [{"uuid", "properties"}]

    @classmethod
    def load(
        cls,
        evidence_dir: str | Path | None,
        trace: Trace | None,
        gatt: list[dict] | None = None,
    ) -> Evidence:
        bundles = []
        if evidence_dir:
            for path in sorted(Path(evidence_dir, "bundles").glob("*.json")):
                bundle = json.loads(path.read_text())
                if "methods" in bundle:
                    bundles.append(bundle)
        return cls(bundles=bundles, trace=trace, gatt=gatt or [])


def _code_section(evidence: Evidence, budget: int) -> str:
    if not evidence.bundles:
        return "APP CODE: not provided for this run.\n"
    out, used, seen = ["APP CODE (decompiled; methods are cited as M<n>):\n"], 0, set()
    n = 0
    for bundle in evidence.bundles:
        out.append(
            f"\n## bundle for characteristic(s) {', '.join(bundle.get('uuids', [bundle.get('uuid')]))}\n"
        )
        if bundle.get("strings"):
            out.append("UI strings: " + json.dumps(bundle["strings"], ensure_ascii=False) + "\n")
        for m in bundle["methods"]:
            ident = f"{m['class']}.{m['method']}{m['descriptor']}"
            if ident in seen:
                continue
            block = f"\n[M{n}] {ident}  ({m['reason']})\n{m['source']}\n"
            if used + len(block) > budget:
                out.append(f"\n... further methods omitted to stay within {budget} characters\n")
                return "".join(out)
            seen.add(ident)
            out.append(block)
            used += len(block)
            n += 1
    return "".join(out)


def _frames_by_channel(trace: Trace) -> dict[tuple[str, str | None], list[bytes]]:
    groups: dict[tuple[str, str | None], list[bytes]] = defaultdict(list)
    for e in trace.events:
        if e.data and e.data not in groups[(e.dir, e.uuid)]:
            groups[(e.dir, e.uuid)].append(e.data)
    return groups


def _sample(frames: list[bytes], limit: int) -> list[bytes]:
    """Prefer variety in length and first bytes, then fill in order."""
    picked, keys = [], set()
    for f in frames:
        key = (len(f), f[:6])
        if key not in keys:
            keys.add(key)
            picked.append(f)
    for f in frames:
        if len(picked) >= limit:
            break
        if f not in picked:
            picked.append(f)
    return picked[:limit]


def _traffic_section(evidence: Evidence) -> str:
    if evidence.trace is None or not evidence.trace.events:
        return "CAPTURED FRAMES: not provided for this run.\n"
    lines = ["CAPTURED FRAMES (hex; c2p = phone to device, p2c = device to phone):\n"]
    for (direction, uuid), frames in sorted(
        _frames_by_channel(evidence.trace).items(), key=lambda kv: (kv[0][0], kv[0][1] or "")
    ):
        lines.append(
            f"\n{direction} on {uuid or 'unknown characteristic'}: {len(frames)} distinct frames, sample:\n"
        )
        lines.extend(f"  {f.hex()}\n" for f in _sample(frames, MAX_FRAMES_PER_GROUP))
    return "".join(lines)


def _gatt_section(evidence: Evidence) -> str:
    if not evidence.gatt:
        return ""
    return "GATT CHARACTERISTICS: " + json.dumps(evidence.gatt) + "\n"


# ---------------------------------------------------------------------------
# task 1: framing
# ---------------------------------------------------------------------------

FRAMING_SCHEMA = _obj(
    {
        "fields": {
            "type": "array",
            "items": _obj(
                {
                    "name": {"type": "string"},
                    "type": {"type": "string", "enum": FRAME_FIELD_TYPES},
                    "value": _nullable(
                        {"type": "string", "description": "hex bytes, const fields only"}
                    ),
                    "length_of": _nullable(
                        {
                            "type": "string",
                            "description": "name of the field whose length this integer holds",
                        }
                    ),
                    "length_from": _nullable(
                        {
                            "type": "string",
                            "description": "for bytes: integer field holding its length",
                        }
                    ),
                    "description": {"type": "string"},
                }
            ),
        },
        "command_field": _nullable({"type": "string"}),
        "payload_field": {"type": "string"},
        "checksum": _obj(
            {
                "algorithm": {"type": "string", "enum": ALGORITHMS},
                "byte_order": {"type": "string", "enum": ["big", "little"]},
                "covers": {"type": "array", "items": {"type": "string"}},
            }
        ),
        "rationale": {"type": "string"},
        "evidence": {"type": "array", "items": {"type": "string"}},
        "confidence": {"type": "number"},
    }
)


def framing_prompt(
    evidence: Evidence, budget: int = DEFAULT_EVIDENCE_CHARS, feedback: str = ""
) -> str:
    return "".join(
        [
            "TASK: describe how one frame of this device's protocol is laid out, in order, as a list of fields.\n",
            "Field types: const (fixed bytes, give hex in `value`), u8/u16be/u16le/u24be/u24le/u32be/u32le, ",
            "bytes (the variable payload; set `length_from` to its length field), crc (the checksum).\n",
            "An integer that holds the payload length sets `length_of` to the payload field's name.\n",
            "If messages are not framed at all (each characteristic value is one message), return a single ",
            "bytes field named payload, command_field null, and checksum algorithm 'none'.\n",
            f"Checksum algorithms available: {', '.join(ALGORITHMS)}. `covers` lists the field names it is computed over.\n",
            "Cite methods as M<n> in `evidence`.\n\n",
            _gatt_section(evidence),
            _traffic_section(evidence),
            "\n",
            _code_section(evidence, budget),
            f"\nPREVIOUS ATTEMPT WAS REJECTED BY VERIFICATION:\n{feedback}\n" if feedback else "",
        ]
    )


def framing_to_config(answer: dict, name: str = "learned") -> dict:
    fields = []
    for f in answer["fields"]:
        entry: dict[str, Any] = {"name": f["name"], "type": f["type"]}
        for key in ("value", "length_of", "length_from"):
            if f.get(key):
                entry[key] = f[key]
        if f.get("description"):
            entry["description"] = f["description"]
        fields.append(entry)
    config: dict[str, Any] = {"name": name, "frame": {"fields": fields}}
    has_crc = any(f["type"] == "crc" for f in fields)
    if has_crc and answer["checksum"]["algorithm"] != "none":
        config["crc"] = {
            "algorithm": answer["checksum"]["algorithm"],
            "byte_order": answer["checksum"]["byte_order"],
            "covers": answer["checksum"]["covers"],
        }
    roles = {}
    if answer.get("command_field") and answer["command_field"] != "cmd":
        roles["command"] = answer["command_field"]
    if answer.get("payload_field") and answer["payload_field"] != "payload":
        roles["payload"] = answer["payload_field"]
    if roles:
        config["roles"] = roles
    return config


# ---------------------------------------------------------------------------
# task 2: messages and state machine
# ---------------------------------------------------------------------------

MESSAGES_SCHEMA = _obj(
    {
        "messages": {
            "type": "array",
            "items": _obj(
                {
                    "cmd": _nullable(
                        {
                            "type": "integer",
                            "description": "command byte value; null for unframed GATT values",
                        }
                    ),
                    "uuid": _nullable(
                        {
                            "type": "string",
                            "description": "characteristic UUID, for unframed GATT values",
                        }
                    ),
                    "direction": {"type": "string", "enum": ["request", "response", "push"]},
                    "name": {"type": "string"},
                    "reply_to": _nullable(
                        {
                            "type": "integer",
                            "description": "for a response: the request cmd it answers",
                        }
                    ),
                    "header": {
                        "type": "array",
                        "items": _obj({"field": {"type": "string"}, "value": {"type": "integer"}}),
                    },
                    "payload": {
                        "type": "array",
                        "items": _obj(
                            {
                                "name": {"type": "string"},
                                "type": {"type": "string", "enum": sorted(PAYLOAD_TYPES)},
                                "offset": {"type": "integer"},
                                "length": _nullable(
                                    {
                                        "type": "integer",
                                        "description": "bytes/ascii only; null = rest of payload",
                                    }
                                ),
                                "semantic": {
                                    "type": "string",
                                    "description": "one of the vocabulary labels, or x-<name>",
                                },
                                "scale": _nullable({"type": "number"}),
                                "unit": _nullable({"type": "string"}),
                                "clinical": _nullable(
                                    _obj(
                                        {
                                            "quantity": {"type": "string"},
                                            "unit": {"type": "string"},
                                            "plausible_range": {
                                                "type": "array",
                                                "items": {"type": "number"},
                                            },
                                            "decisions": {
                                                "type": "array",
                                                "items": {"type": "string"},
                                            },
                                        }
                                    )
                                ),
                                "description": {"type": "string"},
                                "confidence": {"type": "number"},
                                "evidence": {"type": "array", "items": {"type": "string"}},
                            }
                        ),
                    },
                }
            ),
        },
        "state_machine": _nullable(
            _obj(
                {
                    "initial": {"type": "string"},
                    "states": {"type": "array", "items": {"type": "string"}},
                    "transitions": {
                        "type": "array",
                        "items": _obj(
                            {
                                "from": {"type": "string"},
                                "to": {"type": "string"},
                                "on_cmd": {"type": "integer"},
                                "direction": {
                                    "type": "string",
                                    "enum": ["request", "response", "push"],
                                },
                            }
                        ),
                    },
                }
            )
        ),
        "rationale": {"type": "string"},
    }
)


def _decoded_groups(engine: ProtocolEngine, trace: Trace) -> dict[tuple, dict]:
    """Observed messages grouped by (cmd or uuid, traffic direction)."""
    groups: dict[tuple, dict] = {}
    for e in trace.events:
        frame = engine.decode(e.data)
        if frame is None:
            continue
        ident = frame.cmd if frame.cmd is not None else e.uuid
        g = groups.setdefault(
            (ident, e.dir),
            {"count": 0, "lengths": set(), "payloads": [], "header": defaultdict(set)},
        )
        g["count"] += 1
        g["lengths"].add(len(frame.payload))
        if frame.payload.hex() not in g["payloads"]:
            g["payloads"].append(frame.payload.hex())
        for name, value in frame.values.items():
            if name not in (engine.codec.command_field, engine.codec.payload_field) and isinstance(
                value, int
            ):
                spec = engine.codec._by_name.get(name)
                if spec is not None and spec.type != "crc" and not spec.length_of:
                    g["header"][name].add(value)
    return groups


def messages_prompt(
    evidence: Evidence, framing: dict, budget: int = DEFAULT_EVIDENCE_CHARS, feedback: str = ""
) -> str:
    observed = "OBSERVED MESSAGES: no captured traffic for this run.\n"
    if evidence.trace is not None and evidence.trace.events:
        engine = ProtocolEngine(framing)
        lines = ["OBSERVED MESSAGES (decoded with the verified framing; payload hex):\n"]
        for (ident, direction), g in sorted(
            _decoded_groups(engine, evidence.trace).items(),
            key=lambda kv: (str(kv[0][0]), kv[0][1]),
        ):
            label = f"cmd 0x{ident:02X}" if isinstance(ident, int) else f"characteristic {ident}"
            header = {k: sorted(v) for k, v in g["header"].items()}
            lines.append(
                f"\n{label}, {direction}: {g['count']} seen, payload lengths {sorted(g['lengths'])}"
                + (f", header fields {header}" if header else "")
                + "\n"
            )
            lines.extend(f"  {p}\n" for p in g["payloads"][:MAX_FRAMES_PER_GROUP])
        observed = "".join(lines)
    return "".join(
        [
            "TASK: for every message, give its direction (request = phone to device, response = device ",
            "answering a request, push = device unprompted), a name, and the layout of its payload.\n",
            "Offsets are byte positions within the payload. A response with a different command byte ",
            "than its request sets reply_to to the request's command. `header` lists values of non-payload ",
            "frame fields (such as a direction flag) that this message always carries.\n",
            f"`semantic` must be one of: {', '.join(SEMANTIC_LABELS)} - or x-<name> when none fits.\n",
            "Add `clinical` only for physiological measurements: quantity, unit, a plausible range for a ",
            "living person, and which app decisions depend on it (alarms, alerts, dosing) if the code shows any.\n",
            "Clinical quantities and their units: "
            + ", ".join(f"{q} ({u})" for q, (u, _, _) in CLINICAL_QUANTITIES.items())
            + " - or x-<name> when none fits.\n",
            "Also give the session state machine: which requests move the session between states.\n\n",
            "VERIFIED FRAMING:\n",
            json.dumps(framing, indent=1),
            "\n\n",
            observed,
            "\n",
            _code_section(evidence, budget),
            f"\nPREVIOUS ATTEMPT WAS REJECTED BY VERIFICATION:\n{feedback}\n" if feedback else "",
        ]
    )


def messages_to_blocks(answer: dict) -> tuple[list[dict], dict | None]:
    """Convert an answer into `protocol.messages` and `protocol.state_machine`."""
    messages = []
    for m in answer["messages"]:
        entry: dict[str, Any] = {"direction": m["direction"], "name": m["name"]}
        if m.get("cmd") is not None:
            entry["cmd"] = m["cmd"]
        if m.get("uuid"):
            entry["uuid"] = m["uuid"]
        if m.get("reply_to") is not None:
            entry["reply_to"] = m["reply_to"]
        if m.get("header"):
            entry["header"] = {h["field"]: h["value"] for h in m["header"]}
        payload = []
        for f in m["payload"]:
            field_entry: dict[str, Any] = {
                "name": f["name"],
                "type": f["type"],
                "offset": f["offset"],
            }
            if f.get("length") is not None and f["type"] in ("bytes", "ascii"):
                field_entry["length"] = f["length"]
            if f.get("semantic"):
                field_entry["semantic"] = f["semantic"]
            if f.get("scale") is not None:
                field_entry["scale"] = f["scale"]
            if f.get("clinical"):
                field_entry["clinical"] = f["clinical"]
            desc = " ".join(
                x
                for x in (f.get("description") or "", f"unit: {f['unit']}" if f.get("unit") else "")
                if x
            )
            if desc:
                field_entry["description"] = desc
            field_entry["provenance"] = {
                "method": "llm",
                "evidence": f.get("evidence") or [],
                "confidence": max(0.0, min(1.0, float(f.get("confidence", 0.5)))),
                "verified": "none",
            }
            payload.append(field_entry)
        entry["payload"] = payload
        messages.append(entry)
    return messages, answer.get("state_machine")
