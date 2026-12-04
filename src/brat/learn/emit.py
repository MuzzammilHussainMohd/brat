"""Stage 5: turn verified hypotheses into a profile, emulation rules included.

Emulation rules used to be the hand-written part of every profile. Here they
are generated from the message layouts: for each request whose reply is known,
the reply echoes the fields it shares with the request, stamps the current
time into timestamp fields, and takes every other field from a reply that was
actually observed - so the emulator answers the way the device was seen to.

`check_emulation` then replays every captured request through the generated
rules and confirms each answer decodes as the expected message and echoes what
it should. Unsolicited pushes get no rule: nothing says what triggers them.
"""

from __future__ import annotations

from collections import Counter
from typing import Any

from ..core.protocol import ProtocolEngine
from ..core.semantics import MessageSpec, Semantics, parse_semantics
from .trace import Trace


def _slice(spec) -> str:
    end = "" if spec.size is None else str(spec.offset + spec.size)
    return f"{{req.payload[{spec.offset}:{end}]}}"


def _observed_replies(engine: ProtocolEngine, trace: Trace | None) -> dict[Any, bytes]:
    out: dict[Any, bytes] = {}
    for e in trace.events if trace else []:
        if e.dir != "p2c":
            continue
        frame = engine.decode(e.data)
        if frame is not None and frame.checksum_ok and frame.cmd is not None:
            out.setdefault(frame.cmd, frame.payload)
    return out


def reply_template(request: MessageSpec, reply: MessageSpec, observed: bytes | None) -> str:
    shared = {f.name: f for f in request.payload}
    parts, position = [], 0
    for spec in reply.payload:
        if spec.offset > position:
            parts.append(f"{{zero:{spec.offset - position}}}")
        twin = shared.get(spec.name)
        if twin is not None and twin.size == spec.size:
            parts.append(_slice(twin))
        elif spec.semantic == "timestamp" and spec.type in ("u32le", "u32be"):
            parts.append(f"{{ts:{spec.type}}}")
        elif (
            observed is not None
            and spec.size is not None
            and len(observed) >= spec.offset + spec.size
        ):
            parts.append(observed[spec.offset : spec.offset + spec.size].hex())
        elif spec.size is not None:
            parts.append(f"{{zero:{spec.size}}}")
        position = spec.offset + (spec.size or 0)
    return "".join(parts)


def emulation_rules(
    protocol: dict, semantics: Semantics, trace: Trace | None
) -> tuple[list[dict], list[str]]:
    engine = ProtocolEngine(protocol)
    observed = _observed_replies(engine, trace)
    rules, notes = [], []
    for request in (m for m in semantics.messages if m.direction == "request"):
        if request.cmd is None:
            notes.append(
                f"{request.name or request.label}: unframed GATT write, no command to match a rule on"
            )
            continue
        reply = semantics.reply_for(request.cmd)
        if reply is None:
            continue
        response: dict[str, Any] = {"label": f"{(reply.name or 'reply').lower()}", "delay": 0.05}
        response.update(reply.header)
        # The profile's own field names: a model may call the command "opcode".
        response[engine.codec.command_field] = reply.cmd
        response[engine.codec.payload_field] = reply_template(
            request, reply, observed.get(reply.cmd)
        )
        rules.append(
            {
                "name": f"auto-{(request.name or hex(request.cmd)).lower()}",
                "on_cmd": request.cmd,
                "description": "generated from the learned message layouts",
                "respond": [response],
            }
        )
    pushes = [m.name or m.label for m in semantics.messages if m.direction == "push"]
    if pushes:
        notes.append(f"no rules for unsolicited messages (trigger unknown): {', '.join(pushes)}")
    return rules, notes


def check_emulation(protocol: dict, trace: Trace | None) -> dict:
    """Replay captured requests through the rules; count answers that hold up."""
    engine = ProtocolEngine(protocol)
    semantics = parse_semantics(protocol)
    tally = Counter()
    problems: list[str] = []
    for e in trace.events if trace else []:
        if e.dir != "c2p":
            continue
        frame = engine.decode(e.data)
        if frame is None or frame.cmd is None:
            continue
        request = semantics.message(frame.cmd, "request") if semantics else None
        reply = semantics.reply_for(frame.cmd) if semantics else None
        if request is None or reply is None:
            continue
        tally["requests"] += 1
        answers = engine.responses_for(frame)
        if not answers:
            tally["unanswered"] += 1
            continue
        out = engine.decode(answers[0][1])
        if out is None or out.cmd != reply.cmd:
            tally["malformed"] += 1
            problems.append(f"0x{frame.cmd:02X}: reply does not decode as {reply.name}")
            continue
        sent, got = request.decode(frame.payload), reply.decode(out.payload)
        if any(got[name] != sent[name] for name in got if name in sent):
            tally["echo_mismatch"] += 1
            problems.append(f"0x{frame.cmd:02X}: reply does not echo the request's shared fields")
            continue
        tally["ok"] += 1
    engine.reset_session()
    return {**tally, "problems": problems[:10]}


def build_profile(
    slug: str,
    framing: dict,
    messages: list[dict],
    state_machine: dict | None,
    trace: Trace | None,
    verified_fields: set[tuple],
    gatt_services: list[dict] | None = None,
    provenance: dict | None = None,
) -> tuple[dict, list[str]]:
    """Assemble a v2 profile document. Returns (profile dict, notes)."""
    protocol = dict(framing)
    protocol["messages"] = messages
    if state_machine:
        protocol["state_machine"] = state_machine
    semantics = parse_semantics(protocol)

    # Field provenance reflects what verification actually established.
    for message in protocol["messages"]:
        spec = next(
            m
            for m in semantics.messages
            if m.name == message.get("name") and m.direction == message["direction"]
        )
        for field_entry in message["payload"]:
            if (spec.key, field_entry["name"]) in verified_fields:
                field_entry.setdefault("provenance", {})["verified"] = "offline"

    commands = {
        f"0x{m.cmd:02X}": m.name for m in semantics.messages if m.cmd is not None and m.name
    }
    if commands:
        protocol["commands"] = commands
    if trace and trace.events:
        writes = Counter(e.uuid for e in trace.events if e.dir == "c2p" and e.uuid)
        notifies = Counter(e.uuid for e in trace.events if e.dir == "p2c" and e.uuid)
        if writes and notifies:
            protocol["transport"] = {
                "write_uuid": writes.most_common(1)[0][0],
                "notify_uuid": notifies.most_common(1)[0][0],
            }
    rules, notes = emulation_rules(protocol, semantics, trace)
    if rules:
        protocol["emulation"] = {"rules": rules}

    doc: dict[str, Any] = {
        "brat_profile_version": 2,
        "device": {
            "slug": slug,
            "name": slug,
            "source": "brat learn (model-assisted, verified offline)",
        },
    }
    if gatt_services:
        doc["gatt"] = {"services": gatt_services}
    doc["protocol"] = protocol
    if provenance:
        doc["learned"] = provenance
    return doc, notes
