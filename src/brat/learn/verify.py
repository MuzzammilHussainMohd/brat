"""Stage 4 (offline): check a hypothesis against every captured frame.

Model output is never trusted as given. A framing hypothesis survives only if
every distinct frame decodes, passes its checksum, and rebuilds byte for byte
from the decoded values - the last check is what catches a misplaced length
field that happens to parse. A message hypothesis survives only if every
observed message is described, decodes at its declared length, and keeps its
values inside declared enums and plausible ranges.

Failures come back as concrete counterexamples (frame hex plus what went
wrong), which is exactly what the next attempt is told.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from ..core.protocol import ProtocolEngine, ProtocolError
from ..core.semantics import SemanticsError, parse_semantics
from .trace import Trace

MAX_COUNTEREXAMPLES = 6
# Share of observations allowed outside a field's plausible range before the
# range (or the field's type/scale/offset) is judged wrong.
RANGE_TOLERANCE = 0.2


@dataclass
class Verdict:
    passed: bool | None  # None: nothing to check against
    checked: int = 0
    failures: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    verified_fields: set[tuple] = field(default_factory=set)  # (message key, field name)

    def feedback(self) -> str:
        lines = self.failures[:MAX_COUNTEREXAMPLES]
        if len(self.failures) > MAX_COUNTEREXAMPLES:
            lines.append(f"... and {len(self.failures) - MAX_COUNTEREXAMPLES} more failures")
        return "\n".join(f"- {line}" for line in lines)

    def to_dict(self) -> dict:
        return {
            "passed": self.passed,
            "checked": self.checked,
            "failures": self.failures,
            "notes": self.notes,
            "verified_fields": sorted(f"{k}:{n}" for k, n in self.verified_fields),
        }


def _distinct(trace: Trace | None):
    seen = set()
    for e in trace.events if trace else []:
        if e.data and (e.dir, e.uuid, e.data) not in seen:
            seen.add((e.dir, e.uuid, e.data))
            yield e


def verify_framing(config: dict, trace: Trace | None) -> Verdict:
    try:
        engine = ProtocolEngine(config)
    except (ProtocolError, ValueError) as exc:
        return Verdict(False, failures=[f"the framing does not build: {exc}"])
    frames = list(_distinct(trace))
    if not frames:
        return Verdict(None, notes=["no captured frames: framing is unverified"])

    verdict = Verdict(True)
    for e in frames:
        verdict.checked += 1
        raw = e.data
        frame = engine.codec.parse(raw, strict=True)
        if frame is None:
            loose = engine.codec.parse(raw, strict=False)
            why = (
                "checksum does not match"
                if loose is not None
                else "does not parse (constants, lengths or size wrong)"
            )
            verdict.failures.append(f"{e.dir} frame {raw.hex()}: {why}")
            continue
        if frame.raw != raw:
            verdict.failures.append(
                f"{e.dir} frame {raw.hex()}: only the first {len(frame.raw)} of {len(raw)} bytes are described"
            )
            continue
        try:
            rebuilt = engine.codec.build(dict(frame.values))
        except ProtocolError as exc:
            verdict.failures.append(
                f"{e.dir} frame {raw.hex()}: decodes but cannot be rebuilt ({exc})"
            )
            continue
        if rebuilt != raw:
            verdict.failures.append(f"{e.dir} frame {raw.hex()}: rebuilds as {rebuilt.hex()}")
    verdict.passed = not verdict.failures
    return verdict


def _candidates(semantics, ident, traffic_dir: str):
    allowed = ("request",) if traffic_dir == "c2p" else ("response", "push")
    return [m for m in semantics.messages if m.key[0] == ident and m.direction in allowed]


def verify_messages(protocol: dict, trace: Trace | None) -> Verdict:
    try:
        engine = ProtocolEngine(protocol)
        semantics = parse_semantics(protocol)
    except (ProtocolError, SemanticsError, ValueError) as exc:
        return Verdict(False, failures=[f"the message description is invalid: {exc}"])
    if semantics is None:
        return Verdict(False, failures=["no messages were described"])
    frames = list(_distinct(trace))
    if not frames:
        return Verdict(None, notes=["no captured frames: message layouts are unverified"])

    verdict = Verdict(True)
    out_of_range: dict[tuple, list[int]] = {}
    names = {m.key: m.name or m.label for m in semantics.messages}
    seen_keys = set()
    for e in frames:
        frame = engine.decode(e.data)
        if frame is None or not frame.checksum_ok:
            continue
        ident = frame.cmd if frame.cmd is not None else e.uuid
        verdict.checked += 1
        matches = _candidates(semantics, ident, e.dir)
        label = f"cmd 0x{ident:02X}" if isinstance(ident, int) else f"characteristic {ident}"
        if not matches:
            who = "phone" if e.dir == "c2p" else "device"
            verdict.failures.append(
                f"no message describes {label} sent by the {who} (frame {e.data.hex()})"
            )
            continue
        message = next(
            (m for m in matches if all(frame.values.get(k) == v for k, v in m.header.items())), None
        )
        if message is None:
            verdict.failures.append(
                f"{label}: header values {dict(frame.values)} match no declared header"
            )
            continue
        seen_keys.add(message.key)
        payload = frame.payload
        fixed = message.fixed_length
        if fixed is not None and len(payload) != fixed:
            verdict.failures.append(
                f"{message.name or label}: declared payload is {fixed} bytes, observed {len(payload)} "
                f"(payload {payload.hex()})"
            )
            continue
        try:
            values = message.decode(payload)
        except SemanticsError as exc:
            verdict.failures.append(f"{message.name or label}: {exc} (payload {payload.hex()})")
            continue
        for spec in message.payload:
            value = values.get(spec.name)
            key = (message.key, spec.name)
            if spec.enum and isinstance(value, int) and value not in spec.enum:
                verdict.failures.append(
                    f"{message.name or label}.{spec.name}: value 0x{value:X} is not in its enum (payload {payload.hex()})"
                )
                continue
            if spec.clinical and isinstance(value, (int, float)):
                # Two checks: the model's own range, and reference limits it
                # cannot loosen (so widening a range never rescues a wrong layout).
                for which, bounds in (
                    ("stated", spec.clinical.plausible_range),
                    ("reference", spec.clinical.reference_limits),
                ):
                    if bounds:
                        tally = out_of_range.setdefault(key + (which,), [0, 0])
                        tally[1] += 1
                        if not bounds[0] <= value <= bounds[1]:
                            tally[0] += 1
            verdict.verified_fields.add(key)

    for (msg_key, name, which), (bad, total) in out_of_range.items():
        if total and bad / total > RANGE_TOLERANCE:
            if which == "reference":
                why = (
                    "fall outside the limits any real measurement of this quantity can take - "
                    "the type, byte order, scale or offset is wrong"
                )
            else:
                why = "fall outside the stated plausible range - the type, scale, offset or range is wrong"
            verdict.failures.append(
                f"{names[msg_key]}.{name}: {bad} of {total} observed values {why}"
            )
            verdict.verified_fields.discard((msg_key, name))
    for m in semantics.messages:
        for spec in m.payload:
            c = spec.clinical
            if (
                c
                and c.plausible_range
                and c.reference_limits
                and (
                    c.plausible_range[0] < c.reference_limits[0]
                    or c.plausible_range[1] > c.reference_limits[1]
                )
            ):
                verdict.notes.append(
                    f"{m.name or m.label}.{spec.name}: stated range {list(c.plausible_range)} is wider than "
                    f"the reference limits {list(c.reference_limits)} for {c.quantity}"
                )

    unobserved = [m.name or m.label for m in semantics.messages if m.key not in seen_keys]
    if unobserved:
        verdict.notes.append(f"declared but never observed (unverified): {', '.join(unobserved)}")
    if semantics.state_machine:
        known = {m.cmd for m in semantics.messages if m.cmd is not None}
        for t in semantics.state_machine.transitions:
            if t.on_cmd not in known:
                verdict.failures.append(
                    f"state machine transition on 0x{t.on_cmd:02X}, which no message declares"
                )
    verdict.passed = not verdict.failures
    return verdict
