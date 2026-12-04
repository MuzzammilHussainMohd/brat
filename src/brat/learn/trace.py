"""One trace format for every source of observed traffic.

Session logs from `impersonate`, exchanges from `drive`, synthetic captures,
and later sniffer and Frida captures all describe the same thing - bytes moving
between a central and a peripheral, in order - but each records it differently.
Inference and verification read only this format, so adding a source means
writing one converter, not touching the pipeline.

File layout is JSON Lines: a header record, then one event per line.

    {"brat_trace": 1, "source": "session-log", "meta": {...}}
    {"seq": 0, "t": 0.0, "dir": "c2p", "op": "write", "uuid": "...", "hex": "7e00..."}

`dir` is c2p (central to peripheral) or p2c. `t` is seconds since the first
event, or null when the source does not record time.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

TRACE_VERSION = 1
DIRS = ("c2p", "p2c")
OPS = ("write", "write-noresp", "notify", "indicate", "read")


class TraceError(ValueError):
    pass


@dataclass
class Event:
    seq: int
    dir: str
    op: str
    data: bytes
    uuid: str | None = None
    t: float | None = None
    annotations: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict:
        out: dict[str, Any] = {
            "seq": self.seq,
            "t": self.t,
            "dir": self.dir,
            "op": self.op,
            "uuid": self.uuid,
            "hex": self.data.hex(),
        }
        if self.annotations:
            out["annotations"] = self.annotations
        return out

    @classmethod
    def from_dict(cls, d: dict) -> Event:
        if d.get("dir") not in DIRS:
            raise TraceError(f"event {d.get('seq')}: dir must be one of {DIRS}")
        if d.get("op") not in OPS:
            raise TraceError(f"event {d.get('seq')}: op must be one of {OPS}")
        return cls(
            seq=int(d["seq"]),
            dir=d["dir"],
            op=d["op"],
            data=bytes.fromhex(d.get("hex") or ""),
            uuid=d.get("uuid"),
            t=d.get("t"),
            annotations=d.get("annotations") or {},
        )


@dataclass
class Trace:
    source: str
    events: list[Event] = field(default_factory=list)
    meta: dict[str, Any] = field(default_factory=dict)

    def frames(self, direction: str | None = None) -> list[bytes]:
        return [e.data for e in self.events if e.data and (direction is None or e.dir == direction)]

    def save(self, path: str | Path) -> Path:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        lines = [
            json.dumps({"brat_trace": TRACE_VERSION, "source": self.source, "meta": self.meta})
        ]
        lines += [json.dumps(e.to_dict()) for e in self.events]
        p.write_text("\n".join(lines) + "\n")
        return p

    @classmethod
    def load(cls, path: str | Path) -> Trace:
        lines = [ln for ln in Path(path).expanduser().read_text().splitlines() if ln.strip()]
        if not lines:
            raise TraceError(f"{path}: empty trace")
        header = json.loads(lines[0])
        version = header.get("brat_trace")
        if version is None:
            raise TraceError(f"{path}: not a BRAT trace (no header record)")
        if int(version) > TRACE_VERSION:
            raise TraceError(f"{path}: trace version {version} is newer than this BRAT understands")
        return cls(
            source=str(header.get("source", "unknown")),
            meta=header.get("meta") or {},
            events=[Event.from_dict(json.loads(ln)) for ln in lines[1:]],
        )

    def to_session_log(self) -> dict:
        """The shape `impersonate --session-log` writes, for tools that read it."""
        entries = []
        for e in self.events:
            entries.append(
                {
                    "seq": e.seq,
                    "direction": "rx" if e.dir == "c2p" else "tx",
                    "uuid": e.uuid,
                    "length": len(e.data),
                    "hex": e.data.hex(),
                    "origin": "read-reply" if e.op == "read" else "protocol-response",
                }
            )
        return {
            "received": sum(1 for e in self.events if e.dir == "c2p"),
            "sent": sum(1 for e in self.events if e.dir == "p2c"),
            "entries": entries,
        }


# ---------------------------------------------------------------------------
# converters
# ---------------------------------------------------------------------------


def _clock_seconds(stamp: str | None) -> float | None:
    if not stamp:
        return None
    try:
        hh, mm, ss = stamp.split(":")
        return int(hh) * 3600 + int(mm) * 60 + float(ss)
    except ValueError:
        return None


def from_session_log(doc: dict) -> Trace:
    """Convert what `impersonate`/`inject --session-log` wrote.

    Their timestamps are wall-clock HH:MM:SS with no date, so a session that
    crosses midnight would run backwards; ordering comes from `seq`, and a
    clock that goes backwards is taken to have wrapped.
    """
    session = doc.get("session", doc)
    raw = sorted(session.get("entries", []), key=lambda e: e.get("seq", 0))
    events: list[Event] = []
    start: float | None = None
    previous: float | None = None
    wraps = 0.0
    for i, entry in enumerate(raw):
        clock = _clock_seconds(entry.get("timestamp"))
        t = None
        if clock is not None:
            if previous is not None and clock < previous:
                wraps += 86400.0
            previous = clock
            absolute = clock + wraps
            start = absolute if start is None else start
            t = round(absolute - start, 6)
        rx = entry.get("direction") == "rx"
        op = "write" if rx else ("read" if entry.get("origin") == "read-reply" else "notify")
        annotations = {
            k: entry[k] for k in ("label", "decoded", "frame_ok") if entry.get(k) is not None
        }
        events.append(
            Event(
                seq=i,
                dir="c2p" if rx else "p2c",
                op=op,
                data=bytes.fromhex(entry.get("hex") or ""),
                uuid=entry.get("uuid"),
                t=t,
                annotations=annotations,
            )
        )
    return Trace(
        source="session-log", events=events, meta={"connected_at": session.get("connected_at")}
    )


def from_drive_log(doc: dict) -> Trace:
    """Convert what `drive --session-log` wrote: we were the central there."""
    events: list[Event] = []
    for step in doc.get("steps", []):
        if step.get("sent"):
            events.append(
                Event(seq=len(events), dir="c2p", op="write", data=bytes.fromhex(step["sent"]))
            )
        for reply in step.get("replies", []):
            events.append(Event(seq=len(events), dir="p2c", op="notify", data=bytes.fromhex(reply)))
    return Trace(source="drive-log", events=events)


def load_any(path: str | Path) -> Trace:
    """Load a BRAT trace, or convert a session/drive log on the fly."""
    p = Path(path).expanduser()
    text = p.read_text()
    first = text.lstrip().split("\n", 1)[0]
    try:
        head = json.loads(first)
    except json.JSONDecodeError:
        head = None
    if isinstance(head, dict) and "brat_trace" in head:
        return Trace.load(p)

    doc = json.loads(text)
    if "steps" in doc:
        return from_drive_log(doc)
    if "entries" in doc or "entries" in (doc.get("session") or {}):
        return from_session_log(doc)
    raise TraceError(f"{p}: not a BRAT trace, session log, or drive log")
