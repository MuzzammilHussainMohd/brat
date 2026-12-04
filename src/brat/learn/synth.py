"""Synthetic captures from a ground-truth profile, and encoding variants of it.

Until the hardware arrives, this is where traffic comes from. A v2 profile
already says how every frame is built and what every payload byte means, so it
can produce sessions a real client and device would plausibly exchange - with
values inside each field's plausible range, identifiers that stay constant for
a session, and acknowledgements that echo what they acknowledge.

Variants re-encode the same protocol (other checksum, byte order, framing) so
the pipeline can be tested on more than one protocol without new firmware. The
answer key for each capture is written to a separate labels file, so nothing
that runs inference can see it by accident.
"""

from __future__ import annotations

import copy
import random
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from ..core.profile import Profile
from ..core.protocol import ProtocolEngine
from ..core.semantics import MessageSpec, PayloadField, Semantics, parse_semantics
from .trace import Event, Trace


class SynthError(ValueError):
    pass


@dataclass
class Capture:
    trace: Trace
    labels: list[dict]  # one per event: {"seq", "cmd", "direction", "name"}


# ---------------------------------------------------------------------------
# values
# ---------------------------------------------------------------------------


def _random_value(
    spec: PayloadField, rng: random.Random, session: dict[str, Any], clock: list[int]
) -> Any:
    if spec.semantic in (
        "user_id",
        "device_id",
        "serial_number",
        "session_token",
        "firmware_version",
    ):
        key = f"{spec.semantic}:{spec.size}"
        if key not in session:
            session[key] = _raw(spec, rng)
        return session[key]
    if spec.semantic == "timestamp":
        clock[0] += rng.randint(1, 120)
        return clock[0]
    if spec.semantic == "status_code":
        ok = [code for code, label in spec.enum.items() if label.lower() in ("ok", "success")]
        return ok[0] if ok else 1
    if spec.enum:
        return rng.choice(sorted(spec.enum))
    if spec.clinical and spec.clinical.plausible_range:
        low, high = spec.clinical.plausible_range
        value = rng.uniform(low, high)
        return (
            value
            if spec.type in ("sfloat", "float")
            else round(value / (spec.scale or 1)) * (spec.scale or 1)
        )
    return _raw(spec, rng)


def _raw(spec: PayloadField, rng: random.Random) -> Any:
    if spec.type == "ascii":
        return "".join(
            rng.choice("ABCDEFGHJKLMNPQRSTUVWXYZ23456789") for _ in range(spec.length or 8)
        )
    if spec.type == "bytes":
        return bytes(
            rng.randrange(256)
            for _ in range(spec.length if spec.length is not None else rng.randint(0, 16))
        )
    if spec.type in ("sfloat", "float"):
        return round(rng.uniform(0, 100), 1)
    width = spec.size or 1
    if spec.type.startswith("s"):
        return rng.randint(-(1 << (8 * width - 1)), (1 << (8 * width - 1)) - 1)
    return rng.randrange(1 << (8 * width))


def _payload_values(
    message: MessageSpec,
    rng: random.Random,
    session: dict[str, Any],
    clock: list[int],
    echo: dict[str, Any] | None = None,
) -> dict[str, Any]:
    values = {}
    for spec in message.payload:
        if echo and spec.name in echo:
            values[spec.name] = echo[spec.name]
        else:
            values[spec.name] = _random_value(spec, rng, session, clock)
    return values


# ---------------------------------------------------------------------------
# sessions
# ---------------------------------------------------------------------------


def _script(semantics: Semantics, rng: random.Random, steps: int) -> list[MessageSpec]:
    """Commands a client sends: state-changing ones first, in machine order."""
    requests = [m for m in semantics.messages if m.direction == "request"]
    if not requests:
        raise SynthError("ground truth declares no request messages, so there is nothing to send")
    opening: list[MessageSpec] = []
    sm = semantics.state_machine
    if sm:
        state = sm.initial
        for _ in sm.states:
            move = next(
                (t for t in sm.transitions if t.source == state and t.direction == "request"), None
            )
            if move is None:
                break
            message = semantics.message(move.on_cmd, "request")
            if message is not None:
                opening.append(message)
            state = move.target
    return opening + [rng.choice(requests) for _ in range(steps)]


def _frame(engine: ProtocolEngine, message: MessageSpec, payload: bytes) -> bytes:
    values: dict[str, Any] = dict(message.header)
    if message.cmd is not None:
        values[engine.codec.command_field] = message.cmd
    values[engine.codec.payload_field] = payload
    return engine.codec.build(values)


def synthesize(truth: Profile, sessions: int = 3, steps: int = 12, seed: int = 0) -> Capture:
    """Generate `sessions` client sessions against `truth`, reproducibly."""
    semantics = parse_semantics(truth.protocol_config)
    if semantics is None or not semantics.messages:
        raise SynthError(
            f"profile {truth.slug!r} has no protocol.messages block; synthetic traffic "
            "needs payload layouts to know what to put in each frame"
        )
    engine = truth.protocol
    transport = truth.protocol_config.get("transport") or {}
    rng = random.Random(seed)
    events: list[Event] = []
    labels: list[dict] = []
    t = 0.0
    clock = [1_700_000_000]
    pushes = [m for m in semantics.messages if m.direction == "push"]

    def emit(direction: str, op: str, uuid: str | None, message: MessageSpec, data: bytes) -> None:
        nonlocal t
        events.append(
            Event(seq=len(events), dir=direction, op=op, data=data, uuid=uuid, t=round(t, 3))
        )
        labels.append(
            {
                "seq": len(labels),
                "cmd": message.cmd,
                "direction": message.direction,
                "name": message.name,
            }
        )

    for _ in range(sessions):
        session: dict[str, Any] = {}
        for request in _script(semantics, rng, steps):
            t += rng.uniform(0.2, 2.0)
            sent = _payload_values(request, rng, session, clock)
            emit(
                "c2p",
                "write",
                transport.get("write_uuid"),
                request,
                _frame(engine, request, request.encode(sent)),
            )
            reply = semantics.reply_for(request.cmd)
            if reply is not None:
                t += rng.uniform(0.02, 0.2)
                values = _payload_values(reply, rng, session, clock, echo=sent)
                emit(
                    "p2c",
                    "notify",
                    transport.get("notify_uuid"),
                    reply,
                    _frame(engine, reply, reply.encode(values)),
                )
            # Unsolicited device messages (streamed readings, records). Only
            # drawn when the protocol has any, so profiles without pushes get
            # exactly the same capture for a given seed as before.
            if pushes and rng.random() < 0.6:
                push = rng.choice(pushes)
                t += rng.uniform(0.5, 5.0)
                values = _payload_values(push, rng, session, clock)
                emit(
                    "p2c",
                    "notify",
                    transport.get("notify_uuid"),
                    push,
                    _frame(engine, push, push.encode(values)),
                )
        t += 30.0

    trace = Trace(
        source="synthetic",
        events=events,
        meta={"profile": truth.slug, "seed": seed, "sessions": sessions, "steps": steps},
    )
    return Capture(trace=trace, labels=labels)


# ---------------------------------------------------------------------------
# variants
# ---------------------------------------------------------------------------


def _frame_fields(cfg: dict) -> list[dict]:
    return cfg["protocol"]["frame"]["fields"]


def _length_type(new_type: str) -> Callable[[dict], None]:
    def apply(cfg: dict) -> None:
        for f in _frame_fields(cfg):
            if f.get("length_of"):
                f["type"] = new_type

    return apply


def _crc(algorithm: str) -> Callable[[dict], None]:
    def apply(cfg: dict) -> None:
        cfg["protocol"]["crc"]["algorithm"] = algorithm

    return apply


def _crc_little(cfg: dict) -> None:
    cfg["protocol"]["crc"]["byte_order"] = "little"


def _crc_cover_body(cfg: dict) -> None:
    """Checksum over cmd..payload only, not the routing header."""
    names = [f["name"] for f in _frame_fields(cfg)]
    cmd = cfg["protocol"].get("roles", {}).get("command", "cmd")
    crc_at = next(i for i, f in enumerate(_frame_fields(cfg)) if f["type"] == "crc")
    cfg["protocol"]["crc"]["covers"] = names[names.index(cmd) : crc_at]


def _no_terminator(cfg: dict) -> None:
    fields = _frame_fields(cfg)
    crc_at = next(i for i, f in enumerate(fields) if f["type"] == "crc")
    del fields[crc_at + 1 :]


def _start_byte(value: str) -> Callable[[dict], None]:
    def apply(cfg: dict) -> None:
        _frame_fields(cfg)[0]["value"] = value

    return apply


_LE = {"u16be": "u16le", "u24be": "u24le", "u32be": "u32le", "s16be": "s16le", "s32be": "s32le"}


def _payload_little_endian(cfg: dict) -> None:
    for message in cfg["protocol"].get("messages", []):
        for f in message.get("payload", []):
            f["type"] = _LE.get(f["type"], f["type"])
    # The hand-written emulation templates hard-code big-endian bytes, so they
    # no longer describe this variant. Its truth is the messages block.
    cfg["protocol"].pop("emulation", None)


VARIANTS: dict[str, Callable[[dict], None]] = {
    "len-le": _length_type("u16le"),
    "len-u8": _length_type("u8"),
    "crc-little": _crc_little,
    "crc-cover-body": _crc_cover_body,
    "no-terminator": _no_terminator,
    "start-aa": _start_byte("AA"),
    "payload-le": _payload_little_endian,
    **{
        f"crc-{name}": _crc(name)
        for name in (
            "crc16-ccitt-false",
            "crc16-xmodem",
            "crc16-kermit",
            "crc8",
            "crc32",
            "sum8",
            "xor8",
        )
    },
}


def make_variant(truth: Profile, *names: str) -> Profile:
    """Return a copy of `truth` with each named variant applied, in order."""
    unknown = [n for n in names if n not in VARIANTS]
    if unknown:
        raise SynthError(f"unknown variant(s) {unknown}; known: {', '.join(sorted(VARIANTS))}")
    cfg = copy.deepcopy(truth.to_dict())
    for name in names:
        VARIANTS[name](cfg)
    slug = "__".join([truth.slug, *names]) if names else truth.slug
    cfg["device"]["slug"] = slug
    if names:
        cfg["evaluation"] = {
            **(cfg.get("evaluation") or {}),
            "category": "synthetic_variant",
            "variant_of": truth.slug,
            "variants": list(names),
        }
    variant = Profile.from_dict(cfg)
    problems = variant.validate()
    if problems:
        raise SynthError(f"variant {slug!r} is not a valid profile: {problems}")
    return variant
