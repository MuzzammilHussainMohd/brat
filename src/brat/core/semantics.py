"""Profile schema v2: what the bytes inside a frame mean.

A v1 `protocol:` block describes framing - where a frame starts, which byte is
the command, how the checksum works. It says nothing about the payload, so the
emulation rules that answer a client have to be written by hand from someone's
notes. These additive blocks record that knowledge as data:

    protocol:
      messages:            # payload layout per (command, direction)
        - cmd: 0x30
          direction: response
          name: STATUS
          payload:
            - {name: glucose, type: u16be, semantic: glucose,
               clinical: {quantity: blood_glucose, unit: mg/dL,
                          plausible_range: [40, 400]}}
      state_machine:       # which commands move the session between states
        initial: connected
        states: [connected, authenticated]
        transitions:
          - {from: connected, on_cmd: 0x10, to: authenticated}

Every block and every field may carry `provenance:` - how it was produced and
how it was checked - because a learned profile is only as useful as the record
of what was verified. A v1 engine ignores all of this, so adding it never
changes what goes on the wire.
"""

from __future__ import annotations

import math
import re
import struct
from dataclasses import dataclass, field
from typing import Any

from .protocol import INT_TYPES, ProtocolError, as_int
from .uuids import normalize as norm_uuid

SIGNED_TYPES: dict[str, tuple[int, str]] = {
    "s8": (1, "big"),
    "s16be": (2, "big"),
    "s16le": (2, "little"),
    "s32be": (4, "big"),
    "s32le": (4, "little"),
}
# IEEE-11073 SFLOAT/FLOAT as the Bluetooth SIG health profiles serialise them
# (little-endian). Standard Glucose, Blood Pressure and Thermometer
# measurements all use one of these.
MEDFLOAT_TYPES: dict[str, int] = {"sfloat": 2, "float": 4}
VARIABLE_TYPES = {"bytes", "ascii"}
PAYLOAD_TYPES = set(INT_TYPES) | set(SIGNED_TYPES) | set(MEDFLOAT_TYPES) | VARIABLE_TYPES

# A closed vocabulary, so a learned label can be scored against ground truth
# by equality rather than by judging free text. Anything else must be spelled
# `x-<name>` to make clear it falls outside what scoring can compare.
SEMANTIC_LABELS = (
    # identity and session
    "user_id",
    "device_id",
    "serial_number",
    "firmware_version",
    "hardware_version",
    "session_token",
    "nonce",
    "sequence_number",
    "counter",
    "timestamp",
    "status_code",
    "auth_state",
    "padding",
    "reserved",
    "unknown",
    # device state
    "battery_level",
    "alarm_setting",
    "alarm_state",
    "sensor_age",
    "measurement_flags",
    "unit_flag",
    "record_count",
    # physiological measurements
    "glucose",
    "blood_pressure_systolic",
    "blood_pressure_diastolic",
    "mean_arterial_pressure",
    "heart_rate",
    "body_temperature",
    "spo2",
    "respiratory_rate",
    "weight",
    "lh_level",
    "insulin_dose",
)
DIRECTIONS = ("request", "response", "push")

# Physiological quantities, each with its canonical unit (UCUM spelling) and
# broad limits a real measurement of that quantity cannot fall outside. The
# limits are sanity bounds for catching a wrong layout (wrong offset, byte
# order or scale) - deliberately wider than any clinical range, and not
# clinical thresholds. They are independent of what a model claims, so a
# hypothesis cannot pass verification by widening its own stated range.
# Review these with the clinical members of the team before relying on them.
CLINICAL_QUANTITIES: dict[str, tuple[str, float, float]] = {
    "blood_glucose": ("mg/dL", 10, 1000),
    "body_temperature": ("Cel", 25, 45),
    "skin_temperature": ("Cel", 15, 45),
    "heart_rate": ("bpm", 20, 300),
    "spo2": ("%", 40, 100),
    "respiratory_rate": ("/min", 2, 80),
    "blood_pressure_systolic": ("mm[Hg]", 30, 300),
    "blood_pressure_diastolic": ("mm[Hg]", 10, 200),
    "mean_arterial_pressure": ("mm[Hg]", 15, 250),
    "weight": ("kg", 0.3, 500),
    "lh_level": ("[IU]/L", 0, 500),
    "insulin_dose": ("[IU]", 0, 200),
}
_UNIT_ALIASES = {
    "c": "Cel",
    "°c": "Cel",
    "degc": "Cel",
    "celsius": "Cel",
    "cel": "Cel",
    "bpm": "bpm",
    "beats/min": "bpm",
    "/min": "/min",
    "breaths/min": "/min",
    "%": "%",
    "percent": "%",
    "mg/dl": "mg/dL",
    "mmol/l": "mmol/L",
    "mmhg": "mm[Hg]",
    "mm hg": "mm[Hg]",
    "mm[hg]": "mm[Hg]",
    "kg": "kg",
    "iu/l": "[IU]/L",
    "iu": "[IU]",
    "u": "[IU]",
}


def normalize_quantity(text: str) -> str:
    q = str(text).strip()
    if q.startswith("x-"):
        return q
    q = re.sub(r"[^a-z0-9]+", "_", q.lower()).strip("_")
    aliases = {
        "sp_o2": "spo2",
        "oxygen_saturation": "spo2",
        "glucose": "blood_glucose",
        "temperature": "body_temperature",
        "pulse_rate": "heart_rate",
        "pulse": "heart_rate",
        "systolic": "blood_pressure_systolic",
        "diastolic": "blood_pressure_diastolic",
    }
    return aliases.get(q, q)


def normalize_unit(text: str) -> str:
    u = str(text).strip()
    return _UNIT_ALIASES.get(u.lower(), u)


METHODS = ("hand", "infer", "llm", "spec", "synthetic")
VERIFICATION = ("none", "offline", "active")
EVAL_CATEGORIES = ("custom_known", "synthetic_variant", "standard_spec", "blind")


class SemanticsError(ProtocolError):
    pass


def _width(ftype: str) -> int | None:
    if ftype in INT_TYPES:
        return INT_TYPES[ftype][0]
    if ftype in SIGNED_TYPES:
        return SIGNED_TYPES[ftype][0]
    if ftype in MEDFLOAT_TYPES:
        return MEDFLOAT_TYPES[ftype]
    return None


# ---------------------------------------------------------------------------
# provenance and clinical tags
# ---------------------------------------------------------------------------


@dataclass
class Provenance:
    method: str = "hand"
    evidence: list[str] = field(default_factory=list)
    confidence: float | None = None
    verified: str = "none"
    notes: str = ""

    @classmethod
    def from_dict(cls, d: dict | None, where: str) -> Provenance | None:
        if d is None:
            return None
        method = str(d.get("method", "hand"))
        if method not in METHODS:
            raise SemanticsError(f"{where}: provenance.method {method!r} not in {METHODS}")
        verified = str(d.get("verified", "none"))
        if verified not in VERIFICATION:
            raise SemanticsError(f"{where}: provenance.verified {verified!r} not in {VERIFICATION}")
        confidence = d.get("confidence")
        if confidence is not None and not 0.0 <= float(confidence) <= 1.0:
            raise SemanticsError(f"{where}: provenance.confidence must be within 0..1")
        return cls(
            method=method,
            evidence=[str(e) for e in d.get("evidence") or []],
            confidence=None if confidence is None else float(confidence),
            verified=verified,
            notes=str(d.get("notes", "")),
        )

    def to_dict(self) -> dict:
        out: dict[str, Any] = {"method": self.method}
        if self.evidence:
            out["evidence"] = self.evidence
        if self.confidence is not None:
            out["confidence"] = self.confidence
        out["verified"] = self.verified
        if self.notes:
            out["notes"] = self.notes
        return out


@dataclass
class ClinicalTag:
    """What a field measures and which decisions downstream depend on it."""

    quantity: str
    unit: str = ""
    plausible_range: tuple[float, float] | None = None
    decisions: list[str] = field(default_factory=list)

    @classmethod
    def from_dict(cls, d: dict, where: str) -> ClinicalTag:
        if not d.get("quantity"):
            raise SemanticsError(f"{where}: clinical tag needs a quantity")
        rng = d.get("plausible_range")
        if rng is not None:
            if len(rng) != 2 or float(rng[0]) >= float(rng[1]):
                raise SemanticsError(
                    f"{where}: plausible_range must be [low, high] with low < high"
                )
            rng = (float(rng[0]), float(rng[1]))
        quantity = normalize_quantity(d["quantity"])
        if quantity not in CLINICAL_QUANTITIES and not quantity.startswith("x-"):
            raise SemanticsError(
                f"{where}: clinical quantity {d['quantity']!r} is not one of "
                f"{', '.join(CLINICAL_QUANTITIES)}; prefix anything else with 'x-'"
            )
        return cls(
            quantity=quantity,
            unit=normalize_unit(d.get("unit", "")),
            plausible_range=rng,
            decisions=[str(x) for x in d.get("decisions") or []],
        )

    @property
    def reference_limits(self) -> tuple[float, float] | None:
        entry = CLINICAL_QUANTITIES.get(self.quantity)
        if entry is None or (self.unit and self.unit != entry[0]):
            return None  # unknown quantity, or a unit the limits are not in
        return entry[1], entry[2]

    def to_dict(self) -> dict:
        out: dict[str, Any] = {"quantity": self.quantity}
        if self.unit:
            out["unit"] = self.unit
        if self.plausible_range:
            out["plausible_range"] = list(self.plausible_range)
        if self.decisions:
            out["decisions"] = self.decisions
        return out


# ---------------------------------------------------------------------------
# payload fields
# ---------------------------------------------------------------------------


@dataclass
class PayloadField:
    name: str
    type: str
    offset: int
    length: int | None = None  # bytes/ascii; None = rest of payload
    semantic: str = ""
    scale: float | None = None
    enum: dict[int, str] = field(default_factory=dict)
    clinical: ClinicalTag | None = None
    provenance: Provenance | None = None
    description: str = ""

    @property
    def size(self) -> int | None:
        return _width(self.type) if self.type not in VARIABLE_TYPES else self.length

    @property
    def type_class(self) -> str:
        """Coarse type for scoring: unsigned/signed/float/bytes/ascii plus width."""
        if self.type in INT_TYPES:
            return f"uint{INT_TYPES[self.type][0] * 8}"
        if self.type in SIGNED_TYPES:
            return f"sint{SIGNED_TYPES[self.type][0] * 8}"
        if self.type in MEDFLOAT_TYPES:
            return self.type
        return self.type

    @property
    def endian(self) -> str | None:
        if self.type in INT_TYPES and INT_TYPES[self.type][0] > 1:
            return INT_TYPES[self.type][1]
        if self.type in SIGNED_TYPES and SIGNED_TYPES[self.type][0] > 1:
            return SIGNED_TYPES[self.type][1]
        if self.type in MEDFLOAT_TYPES:
            return "little"
        return None

    def to_dict(self) -> dict:
        out: dict[str, Any] = {"name": self.name, "type": self.type, "offset": self.offset}
        if self.length is not None:
            out["length"] = self.length
        for key in ("semantic", "description"):
            if getattr(self, key):
                out[key] = getattr(self, key)
        if self.scale is not None:
            out["scale"] = self.scale
        if self.enum:
            out["enum"] = {f"0x{k:02X}": v for k, v in self.enum.items()}
        if self.clinical:
            out["clinical"] = self.clinical.to_dict()
        if self.provenance:
            out["provenance"] = self.provenance.to_dict()
        return out

    # -- value codec --------------------------------------------------------

    def decode(self, chunk: bytes) -> Any:
        if self.type in INT_TYPES:
            value: Any = int.from_bytes(chunk, INT_TYPES[self.type][1])
        elif self.type in SIGNED_TYPES:
            value = int.from_bytes(chunk, SIGNED_TYPES[self.type][1], signed=True)
        elif self.type == "sfloat":
            value = _decode_sfloat(chunk)
        elif self.type == "float":
            value = _decode_float11073(chunk)
        elif self.type == "ascii":
            return chunk.decode("ascii", errors="replace")
        else:
            return chunk
        if self.scale is not None and isinstance(value, (int, float)):
            value = value * self.scale
        return value

    def encode(self, value: Any) -> bytes:
        if self.type in VARIABLE_TYPES:
            data = value.encode("ascii") if isinstance(value, str) else bytes(value)
            if self.length is not None and len(data) != self.length:
                raise SemanticsError(f"field {self.name!r} is {self.length}B, got {len(data)}B")
            return data
        if self.type in MEDFLOAT_TYPES:
            return (_encode_sfloat if self.type == "sfloat" else _encode_float11073)(float(value))
        if self.scale is not None:
            value = round(float(value) / self.scale)
        width, endian = INT_TYPES.get(self.type) or SIGNED_TYPES[self.type]
        try:
            return int(value).to_bytes(width, endian, signed=self.type in SIGNED_TYPES)
        except OverflowError:
            raise SemanticsError(
                f"value {value} does not fit {self.type} field {self.name!r}"
            ) from None


def _decode_sfloat(chunk: bytes) -> float:
    raw = int.from_bytes(chunk, "little")
    mantissa = raw & 0x0FFF
    exponent = raw >> 12
    if mantissa >= 0x0800:
        mantissa -= 0x1000
    if exponent >= 0x8:
        exponent -= 0x10
    if mantissa in (0x07FF, 0x0800, 0x07FE, 0x0802) and exponent == 0:
        return math.nan
    return mantissa * (10.0**exponent)


def _encode_sfloat(value: float) -> bytes:
    for exponent in range(-8, 8):
        mantissa = round(value / (10.0**exponent))
        if -2046 <= mantissa <= 2045 and math.isclose(
            mantissa * 10.0**exponent, value, rel_tol=1e-3, abs_tol=1e-9
        ):
            return (((exponent & 0xF) << 12) | (mantissa & 0x0FFF)).to_bytes(2, "little")
    raise SemanticsError(f"{value} cannot be represented as an IEEE-11073 SFLOAT")


def _decode_float11073(chunk: bytes) -> float:
    raw = int.from_bytes(chunk, "little")
    mantissa = raw & 0xFFFFFF
    exponent = struct.unpack("b", bytes([raw >> 24]))[0]
    if mantissa >= 0x800000:
        mantissa -= 0x1000000
    return mantissa * (10.0**exponent)


def _encode_float11073(value: float) -> bytes:
    for exponent in range(-8, 8):
        mantissa = round(value / (10.0**exponent))
        if -0x7FFFFD <= mantissa <= 0x7FFFFD and math.isclose(
            mantissa * 10.0**exponent, value, rel_tol=1e-6, abs_tol=1e-12
        ):
            return ((mantissa & 0xFFFFFF) | ((exponent & 0xFF) << 24)).to_bytes(4, "little")
    raise SemanticsError(f"{value} cannot be represented as an IEEE-11073 FLOAT")


def _parse_field(d: dict, offset: int, where: str) -> PayloadField:
    if "name" not in d or "type" not in d:
        raise SemanticsError(f"{where}: payload field needs name and type")
    ftype = str(d["type"]).lower()
    if ftype not in PAYLOAD_TYPES:
        raise SemanticsError(
            f"{where}.{d['name']}: unknown type {ftype!r}; known: {', '.join(sorted(PAYLOAD_TYPES))}"
        )
    here = f"{where}.{d['name']}"
    length = d.get("length")
    if length is not None and ftype not in VARIABLE_TYPES:
        raise SemanticsError(f"{here}: length only applies to bytes/ascii fields")
    semantic = str(d.get("semantic", ""))
    if semantic and semantic not in SEMANTIC_LABELS and not semantic.startswith("x-"):
        raise SemanticsError(
            f"{here}: semantic {semantic!r} is not in the vocabulary; use one of "
            "SEMANTIC_LABELS or prefix a custom label with 'x-'"
        )
    return PayloadField(
        name=str(d["name"]),
        type=ftype,
        offset=int(d.get("offset", offset)),
        length=None if length is None else int(length),
        semantic=semantic,
        scale=None if d.get("scale") is None else float(d["scale"]),
        enum={as_int(k): str(v) for k, v in (d.get("enum") or {}).items()},
        clinical=ClinicalTag.from_dict(d["clinical"], here) if d.get("clinical") else None,
        provenance=Provenance.from_dict(d.get("provenance"), here),
        description=str(d.get("description", "")),
    )


# ---------------------------------------------------------------------------
# messages
# ---------------------------------------------------------------------------


@dataclass
class MessageSpec:
    """One message. Framed protocols identify it by `cmd`; GATT-native profiles
    (Glucose, Blood Pressure, ...) by the characteristic `uuid` it travels on,
    because there each characteristic value is a whole message."""

    cmd: int | None
    direction: str
    name: str = ""
    payload: list[PayloadField] = field(default_factory=list)
    # Values of frame fields other than cmd/payload that this message always
    # carries - a direction flag, say. Needed to build the frame at all.
    header: dict[str, int] = field(default_factory=dict)
    # For a response: the request command it answers, when the protocol gives
    # replies their own opcode (0x01 -> 0x81, say). None means the same cmd.
    reply_to: int | None = None
    uuid: str | None = None
    provenance: Provenance | None = None

    @property
    def key(self) -> tuple:
        return (self.cmd if self.cmd is not None else self.uuid, self.direction)

    @property
    def label(self) -> str:
        ident = f"0x{self.cmd:02X}" if self.cmd is not None else (self.uuid or "?")
        return f"{ident}/{self.direction}"

    @property
    def fixed_length(self) -> int | None:
        if not self.payload:
            return 0
        last = max(self.payload, key=lambda f: f.offset)
        return None if last.size is None else last.offset + last.size

    @classmethod
    def from_dict(cls, d: dict) -> MessageSpec:
        if d.get("cmd") is None and not d.get("uuid"):
            raise SemanticsError(
                f"message needs cmd (framed protocol) or uuid (GATT-native): {d!r}"
            )
        cmd = as_int(d["cmd"]) if d.get("cmd") is not None else None
        uuid = norm_uuid(d["uuid"]) if d.get("uuid") else None
        ident = f"0x{cmd:02X}" if cmd is not None else uuid
        direction = str(d.get("direction", "request"))
        if direction not in DIRECTIONS:
            raise SemanticsError(f"message {ident}: direction {direction!r} not in {DIRECTIONS}")
        where = f"messages[{ident}/{direction}]"
        if d.get("reply_to") is not None and direction != "response":
            raise SemanticsError(f"{where}: reply_to only applies to responses")

        fields: list[PayloadField] = []
        offset = 0
        for raw in d.get("payload") or []:
            spec = _parse_field(raw, offset, where)
            fields.append(spec)
            if spec.size is not None:
                offset = spec.offset + spec.size

        names: set[str] = set()
        ordered = sorted(fields, key=lambda f: f.offset)
        for i, spec in enumerate(ordered):
            if spec.name in names:
                raise SemanticsError(f"{where}: duplicate field name {spec.name!r}")
            names.add(spec.name)
            if spec.size is None and i != len(ordered) - 1:
                raise SemanticsError(
                    f"{where}.{spec.name}: only the last field may run to the end of the payload"
                )
            if (
                i
                and ordered[i - 1].size is not None
                and (ordered[i - 1].offset + ordered[i - 1].size > spec.offset)
            ):
                raise SemanticsError(
                    f"{where}: fields {ordered[i - 1].name!r} and {spec.name!r} overlap"
                )

        return cls(
            cmd=cmd,
            direction=direction,
            name=str(d.get("name", "")),
            payload=ordered,
            header={str(k): as_int(v) for k, v in (d.get("header") or {}).items()},
            reply_to=as_int(d["reply_to"]) if d.get("reply_to") is not None else None,
            uuid=uuid,
            provenance=Provenance.from_dict(d.get("provenance"), where),
        )

    def to_dict(self) -> dict:
        out: dict[str, Any] = {}
        if self.cmd is not None:
            out["cmd"] = f"0x{self.cmd:02X}"
        if self.uuid:
            out["uuid"] = self.uuid
        out["direction"] = self.direction
        if self.name:
            out["name"] = self.name
        if self.header:
            out["header"] = {k: f"0x{v:02X}" for k, v in self.header.items()}
        if self.reply_to is not None:
            out["reply_to"] = f"0x{self.reply_to:02X}"
        out["payload"] = [f.to_dict() for f in self.payload]
        if self.provenance:
            out["provenance"] = self.provenance.to_dict()
        return out

    def decode(self, payload: bytes) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for spec in self.payload:
            end = len(payload) if spec.size is None else spec.offset + spec.size
            if end > len(payload):
                raise SemanticsError(
                    f"{self.name or self.label}: payload is {len(payload)}B, "
                    f"field {spec.name!r} needs bytes up to {end}"
                )
            out[spec.name] = spec.decode(payload[spec.offset : end])
        return out

    def encode(self, values: dict[str, Any]) -> bytes:
        out = bytearray()
        for spec in self.payload:
            if len(out) < spec.offset:
                out += b"\x00" * (spec.offset - len(out))
            if spec.name not in values:
                raise SemanticsError(f"{self.name or self.label}: no value for {spec.name!r}")
            out += spec.encode(values[spec.name])
        return bytes(out)

    def boundaries(self) -> set[int]:
        """Byte offsets where a field starts or ends, for a given payload length."""
        cuts: set[int] = set()
        for spec in self.payload:
            cuts.add(spec.offset)
            if spec.size is not None:
                cuts.add(spec.offset + spec.size)
        return cuts


# ---------------------------------------------------------------------------
# state machine
# ---------------------------------------------------------------------------


@dataclass
class Transition:
    source: str
    target: str
    on_cmd: int
    direction: str = "request"

    @property
    def key(self) -> tuple[str, int, str, str]:
        return (self.source, self.on_cmd, self.direction, self.target)


@dataclass
class StateMachine:
    initial: str
    states: list[str]
    transitions: list[Transition] = field(default_factory=list)
    provenance: Provenance | None = None

    @classmethod
    def from_dict(cls, d: dict) -> StateMachine:
        states = [str(s) for s in d.get("states") or []]
        if not states:
            raise SemanticsError("state_machine needs at least one state")
        initial = str(d.get("initial", states[0]))
        if initial not in states:
            raise SemanticsError(f"state_machine.initial {initial!r} is not a declared state")
        transitions = []
        for t in d.get("transitions") or []:
            source, target = str(t.get("from")), str(t.get("to"))
            for s in (source, target):
                if s not in states:
                    raise SemanticsError(f"state_machine transition uses undeclared state {s!r}")
            direction = str(t.get("direction", "request"))
            if direction not in DIRECTIONS:
                raise SemanticsError(
                    f"state_machine transition direction {direction!r} not in {DIRECTIONS}"
                )
            transitions.append(Transition(source, target, as_int(t["on_cmd"]), direction))
        return cls(
            initial=initial,
            states=states,
            transitions=transitions,
            provenance=Provenance.from_dict(d.get("provenance"), "state_machine"),
        )

    def to_dict(self) -> dict:
        out: dict[str, Any] = {
            "initial": self.initial,
            "states": self.states,
            "transitions": [
                {
                    "from": t.source,
                    "on_cmd": f"0x{t.on_cmd:02X}",
                    "direction": t.direction,
                    "to": t.target,
                }
                for t in self.transitions
            ],
        }
        if self.provenance:
            out["provenance"] = self.provenance.to_dict()
        return out


# ---------------------------------------------------------------------------
# entry points
# ---------------------------------------------------------------------------


@dataclass
class Semantics:
    messages: list[MessageSpec] = field(default_factory=list)
    state_machine: StateMachine | None = None

    def message(self, cmd: int, direction: str) -> MessageSpec | None:
        return next((m for m in self.messages if m.key == (cmd, direction)), None)

    def reply_for(self, request_cmd: int) -> MessageSpec | None:
        """The response a request gets: same cmd, or one declaring reply_to."""
        for m in self.messages:
            if m.direction == "response" and (
                m.reply_to == request_cmd or (m.reply_to is None and m.cmd == request_cmd)
            ):
                return m
        return None


def parse_semantics(protocol_config: dict | None) -> Semantics | None:
    """The v2 blocks of a `protocol:` block, or None when it has none."""
    if not protocol_config or not has_semantics(protocol_config):
        return None
    messages = [MessageSpec.from_dict(m) for m in protocol_config.get("messages") or []]
    seen: set[tuple[int, str]] = set()
    for m in messages:
        if m.key in seen:
            raise SemanticsError(f"duplicate message {m.label}")
        seen.add(m.key)
    sm = protocol_config.get("state_machine")
    return Semantics(messages=messages, state_machine=StateMachine.from_dict(sm) if sm else None)


def has_semantics(protocol_config: dict | None) -> bool:
    return bool(protocol_config) and any(
        protocol_config.get(k) for k in ("messages", "state_machine")
    )


def validate_evaluation(block: dict | None) -> list[str]:
    if not block:
        return []
    category = block.get("category")
    if category not in EVAL_CATEGORIES:
        return [f"evaluation.category {category!r} not in {EVAL_CATEGORIES}"]
    return []
