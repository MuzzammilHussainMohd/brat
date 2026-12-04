"""Score an inferred profile against ground truth.

Everything the pipeline produces is measured here, so the metrics are chosen to
be unambiguous rather than flattering:

- Frame and payload boundaries are compared as byte offsets, the usual measure
  in protocol reverse engineering, so a field split in the wrong place costs
  precision and a missed split costs recall.
- Types count only for fields whose span matches exactly.
- Semantic labels come from a closed vocabulary and are compared by equality.
- State names are arbitrary, so the state machine is compared by which
  commands change state, not by what the states are called.

Ground truth that a model may have memorised (published SIG specifications) is
tagged `standard_spec` and kept out of the headline numbers by `aggregate`.
"""

from __future__ import annotations

from statistics import mean
from typing import Any

from ..core.checksum import PRESETS
from ..core.profile import Profile
from ..core.protocol import INT_TYPES, Frame, ProtocolEngine
from ..core.semantics import MessageSpec, Semantics, parse_semantics
from .synth import synthesize


def prf(tp: int, fp: int, fn: int) -> dict:
    precision = tp / (tp + fp) if tp + fp else None
    recall = tp / (tp + fn) if tp + fn else None
    # 2tp/(2tp+fp+fn) rather than the harmonic mean, so finding nothing at all
    # scores 0 instead of "undefined" and cannot drop out of an average.
    f1 = 2 * tp / (2 * tp + fp + fn) if tp + fp + fn else None
    return {"tp": tp, "fp": fp, "fn": fn, "precision": precision, "recall": recall, "f1": f1}


def _ratio(hit: int, total: int) -> dict:
    return {"correct": hit, "total": total, "accuracy": hit / total if total else None}


# ---------------------------------------------------------------------------
# frame level
# ---------------------------------------------------------------------------


def _spans(engine: ProtocolEngine, frame: Frame) -> list[tuple[str, int, int, str]]:
    """(field name, start, end, kind) for every field of a decoded frame."""
    out = []
    offset = 0
    for spec in engine.codec.fields:
        if spec.type == "const":
            size, kind = len(spec.value or b""), f"const:{(spec.value or b'').hex()}"
        elif spec.type in INT_TYPES:
            size, kind = INT_TYPES[spec.type][0], spec.type if INT_TYPES[spec.type][0] > 1 else "u8"
        elif spec.type == "crc":
            size, kind = engine.checksum.nbytes, "crc"
        else:
            size, kind = len(frame.values.get(spec.name, b"")), "bytes"
        out.append((spec.name, offset, offset + size, kind))
        offset += size
    return out


def _role_spans(
    engine: ProtocolEngine, spans: list[tuple[str, int, int, str]]
) -> dict[str, tuple[int, int] | None]:
    by_name = {name: (start, end) for name, start, end, _ in spans}
    length = next((f.name for f in engine.codec.fields if f.length_of), None)
    crc = next((f.name for f in engine.codec.fields if f.type == "crc"), None)
    return {
        "command": by_name.get(engine.codec.command_field),
        "payload": by_name.get(engine.codec.payload_field),
        "length": by_name.get(length) if length else None,
        "checksum": by_name.get(crc) if crc else None,
    }


def _coverage(engine: ProtocolEngine, spans: list[tuple[str, int, int, str]]) -> set[int]:
    names = engine.codec._covered_names()
    covered: set[int] = set()
    for name, start, end, _ in spans:
        if name in names:
            covered.update(range(start, end))
    return covered


def _checksum_params(engine: ProtocolEngine) -> tuple:
    c = engine.checksum
    if c.algorithm in PRESETS:
        p = c.params
        return (p.width, p.poly, p.init, p.reflect_in, p.reflect_out, p.xor_out)
    return (c.algorithm,)


def _score_frames(inferred: ProtocolEngine, truth: ProtocolEngine, frames: list[bytes]) -> dict:
    tp = fp = fn = decoded = checksum_ok = 0
    header_hit = header_total = 0
    roles = {k: [] for k in ("command", "payload", "length", "checksum")}
    coverage_ok: list[bool] = []

    for raw in frames:
        t_frame = truth.codec.parse(raw, strict=False)
        if t_frame is None:
            continue
        t_spans = _spans(truth, t_frame)
        t_cuts = {end for _, _, end, _ in t_spans[:-1]}
        i_frame = inferred.codec.parse(raw, strict=False)
        if i_frame is None:
            # Undecodable frames cost boundary recall and the decode rate; roles
            # and coverage below describe only frames the inference could read.
            fn += len(t_cuts)
            continue
        decoded += 1
        checksum_ok += int(i_frame.checksum_ok)
        i_spans = _spans(inferred, i_frame)
        i_cuts = {end for _, _, end, _ in i_spans[:-1]}
        tp += len(t_cuts & i_cuts)
        fp += len(i_cuts - t_cuts)
        fn += len(t_cuts - i_cuts)

        i_by_span = {(s, e): k for _, s, e, k in i_spans}
        for _, start, end, kind in t_spans:
            if kind == "bytes":
                continue
            header_total += 1
            header_hit += int(i_by_span.get((start, end)) == kind)

        t_roles, i_roles = _role_spans(truth, t_spans), _role_spans(inferred, i_spans)
        for role in roles:
            roles[role].append(t_roles[role] == i_roles[role])
        if truth.checksum.algorithm != "none":
            coverage_ok.append(_coverage(truth, t_spans) == _coverage(inferred, i_spans))

    one_byte = truth.checksum.nbytes == 1
    return {
        "frames": {
            "total": len(frames),
            "decoded": decoded,
            "checksum_ok": checksum_ok,
            "decode_rate": decoded / len(frames) if frames else None,
        },
        "boundaries": prf(tp, fp, fn),
        "header_types": _ratio(header_hit, header_total),
        "roles": {role: (all(hits) if hits else None) for role, hits in roles.items()},
        "checksum": {
            "algorithm": _checksum_params(inferred) == _checksum_params(truth),
            "byte_order": one_byte
            or inferred.checksum.byte_order[0] == truth.checksum.byte_order[0],
            "coverage": all(coverage_ok) if coverage_ok else None,
        },
    }


# ---------------------------------------------------------------------------
# payload level
# ---------------------------------------------------------------------------


def _payload_cuts(message: MessageSpec) -> set[int]:
    cuts = message.boundaries()
    cuts.discard(0)
    if message.fixed_length:
        cuts.discard(message.fixed_length)
    return cuts


def _side_key(m: MessageSpec) -> tuple:
    """Messages are matched by who sends them, not response-vs-push: records a
    device streams after a request are fairly called either, and that choice
    is scored separately as `direction`."""
    return (m.key[0], "phone" if m.direction == "request" else "device")


def _score_payloads(inferred: Semantics | None, truth: Semantics) -> dict:
    inferred_messages = {_side_key(m): m for m in (inferred.messages if inferred else [])}
    truth_messages = {_side_key(m): m for m in truth.messages}
    tp = fp = fn = 0
    types, endian, semantic, clinical, direction = [0, 0], [0, 0], [0, 0], [0, 0], [0, 0]

    for key, t_msg in truth_messages.items():
        i_msg = inferred_messages.get(key)
        if i_msg is not None:
            direction[1] += 1
            direction[0] += int(i_msg.direction == t_msg.direction)
        t_cuts = _payload_cuts(t_msg)
        i_cuts = _payload_cuts(i_msg) if i_msg else set()
        tp += len(t_cuts & i_cuts)
        fp += len(i_cuts - t_cuts)
        fn += len(t_cuts - i_cuts)
        i_fields = {(f.offset, f.size): f for f in (i_msg.payload if i_msg else [])}
        for t_field in t_msg.payload:
            i_field = i_fields.get((t_field.offset, t_field.size))
            types[1] += 1
            types[0] += int(i_field is not None and i_field.type_class == t_field.type_class)
            if t_field.endian:
                endian[1] += 1
                endian[0] += int(i_field is not None and i_field.endian == t_field.endian)
            # Custom x- labels name things outside the vocabulary; no answer can
            # be compared to them by equality, so they are not scored.
            if t_field.semantic and not t_field.semantic.startswith("x-"):
                semantic[1] += 1
                semantic[0] += int(i_field is not None and i_field.semantic == t_field.semantic)
            if t_field.clinical:
                clinical[1] += 1
                clinical[0] += int(
                    i_field is not None
                    and i_field.clinical is not None
                    and i_field.clinical.quantity == t_field.clinical.quantity
                    and i_field.clinical.unit == t_field.clinical.unit
                )
    for key, i_msg in inferred_messages.items():
        if key not in truth_messages:
            fp += len(_payload_cuts(i_msg))

    shared = set(inferred_messages) & set(truth_messages)
    return {
        "messages": prf(
            len(shared), len(set(inferred_messages) - shared), len(set(truth_messages) - shared)
        ),
        "boundaries": prf(tp, fp, fn),
        "types": _ratio(*types),
        "endianness": _ratio(*endian),
        "semantics": _ratio(*semantic),
        "clinical": _ratio(*clinical),
        "direction": _ratio(*direction),
    }


def _score_state_machine(inferred: Semantics | None, truth: Semantics) -> dict | None:
    if truth.state_machine is None:
        return None
    t_sm = truth.state_machine
    i_sm = inferred.state_machine if inferred else None

    def gates(sm, semantics: Semantics) -> set[tuple]:
        # A transition on a reply is the same exchange as one on the request it
        # answers ("identified after HELLO" vs "after HELLO's reply").
        out = set()
        for t in sm.transitions:
            if t.direction == "response":
                reply = semantics.message(t.on_cmd, "response")
                request = reply.reply_to if reply and reply.reply_to is not None else t.on_cmd
                out.add((request, "request"))
            else:
                out.add((t.on_cmd, t.direction))
        return out

    t_gates = gates(t_sm, truth)
    i_gates = gates(i_sm, inferred) if i_sm else set()
    return {
        "gating_commands": prf(
            len(t_gates & i_gates), len(i_gates - t_gates), len(t_gates - i_gates)
        ),
        "states": {"truth": len(t_sm.states), "inferred": len(i_sm.states) if i_sm else 0},
    }


# ---------------------------------------------------------------------------
# entry points
# ---------------------------------------------------------------------------


def _commands(engine: ProtocolEngine, semantics: Semantics | None) -> set[int]:
    out = set(engine.commands)
    if semantics:
        out |= {m.cmd for m in semantics.messages if m.cmd is not None}
    return out


def score(inferred: Profile, truth: Profile, frames: list[bytes] | None = None) -> dict:
    """Compare `inferred` with `truth`. Frames default to a synthetic capture."""
    if truth.protocol is None:
        raise ValueError(f"ground truth {truth.slug!r} has no protocol block to score against")
    truth_semantics = parse_semantics(truth.protocol_config)
    if frames is None:
        if truth_semantics is None:
            raise ValueError(
                f"ground truth {truth.slug!r} has no messages block, so frames to score "
                "on must be supplied (a trace of real traffic)"
            )
        frames = synthesize(truth, sessions=2, steps=10, seed=0).trace.frames()

    category = (truth.evaluation or {}).get("category")
    result: dict[str, Any] = {
        "truth": truth.slug,
        "inferred": inferred.slug,
        "category": category,
        "memorization_risk": category == "standard_spec",
    }
    if inferred.protocol is None:
        result["frame"] = None
        result["commands"] = prf(0, 0, len(_commands(truth.protocol, truth_semantics)))
        result["payload"] = _score_payloads(None, truth_semantics) if truth_semantics else None
        result["state_machine"] = (
            _score_state_machine(None, truth_semantics) if truth_semantics else None
        )
        return result

    inferred_semantics = parse_semantics(inferred.protocol_config)
    t_cmds = _commands(truth.protocol, truth_semantics)
    i_cmds = _commands(inferred.protocol, inferred_semantics)
    result["frame"] = _score_frames(inferred.protocol, truth.protocol, frames)
    result["commands"] = prf(len(t_cmds & i_cmds), len(i_cmds - t_cmds), len(t_cmds - i_cmds))
    result["payload"] = (
        _score_payloads(inferred_semantics, truth_semantics) if truth_semantics else None
    )
    result["state_machine"] = (
        _score_state_machine(inferred_semantics, truth_semantics) if truth_semantics else None
    )
    return result


HEADLINE_METRICS = {
    "decode_rate": ("frame", "frames", "decode_rate"),
    "frame_boundary_f1": ("frame", "boundaries", "f1"),
    "header_type_accuracy": ("frame", "header_types", "accuracy"),
    "command_f1": ("commands", "f1"),
    "payload_boundary_f1": ("payload", "boundaries", "f1"),
    "payload_type_accuracy": ("payload", "types", "accuracy"),
    "semantic_accuracy": ("payload", "semantics", "accuracy"),
    "clinical_accuracy": ("payload", "clinical", "accuracy"),
    "state_gate_f1": ("state_machine", "gating_commands", "f1"),
}


def _dig(result: dict, path: tuple[str, ...]) -> float | None:
    node: Any = result
    for key in path:
        if not isinstance(node, dict) or node.get(key) is None:
            return None
        node = node[key]
    return node if isinstance(node, (int, float)) else None


def aggregate(results: list[dict]) -> dict:
    """Mean of each headline metric per category, plus a headline that excludes
    anything a model could have memorised."""

    def summarize(group: list[dict]) -> dict:
        out: dict[str, Any] = {"n": len(group)}
        for name, path in HEADLINE_METRICS.items():
            values = [v for r in group if (v := _dig(r, path)) is not None]
            out[name] = mean(values) if values else None
        return out

    categories: dict[str, list[dict]] = {}
    for r in results:
        categories.setdefault(r.get("category") or "uncategorised", []).append(r)
    return {
        "headline": summarize([r for r in results if not r.get("memorization_risk")]),
        "by_category": {name: summarize(group) for name, group in sorted(categories.items())},
    }
