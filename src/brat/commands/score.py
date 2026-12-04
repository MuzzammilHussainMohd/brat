"""`brat score` - how close is an inferred profile to ground truth?

    brat score inferred.yaml truth.yaml                  # frames synthesised from truth
    brat score inferred.yaml truth.yaml --trace cap.jsonl  # frames from a real capture

Ground truth needs a v2 `protocol.messages` block for payload, semantic and
state-machine scores; without one, only framing can be scored and a trace of
real traffic must be supplied.
"""

from __future__ import annotations

from ..core.console import Console
from ..core.profile import load_profile
from ..core.report import Report
from ..learn.score import HEADLINE_METRICS, _dig, score
from ..learn.trace import load_any


async def execute(args, console: Console) -> Report:
    inferred = load_profile(args.inferred)
    truth = load_profile(args.truth)
    frames = load_any(args.trace).frames() if args.trace else None
    report = Report(command="score", target=truth.slug)
    report.data = score(inferred, truth, frames=frames)
    report.data["headline"] = {
        name: _dig(report.data, path) for name, path in HEADLINE_METRICS.items()
    }
    if report.data["memorization_risk"]:
        report.note(
            "Ground truth is tagged standard_spec: a model may have memorised the published "
            "specification, so this score says little about inference and is left out of headline "
            "aggregates."
        )
    if truth.evaluation is None:
        report.note(
            "Ground truth has no evaluation.category, so aggregates will file it as uncategorised."
        )
    return report


def _fmt(value) -> str:
    if value is None:
        return "-"
    return f"{value:.3f}" if isinstance(value, float) else str(value)


def render(report: Report, console: Console) -> None:
    data = report.data
    console.header("SCORE")
    console.kv("inferred", data["inferred"])
    console.kv("ground truth", data["truth"])
    console.kv("category", data["category"] or "uncategorised")

    frame = data.get("frame")
    if frame:
        f = frame["frames"]
        console.kv(
            "frames", f"{f['decoded']}/{f['total']} decoded, {f['checksum_ok']} checksum-valid"
        )
        crc = frame["checksum"]
        console.kv(
            "checksum",
            ", ".join(
                f"{k} {'ok' if v else ('-' if v is None else 'WRONG')}" for k, v in crc.items()
            ),
        )
        roles = frame["roles"]
        console.kv(
            "roles (decoded)",
            ", ".join(
                f"{k} {'ok' if v else ('-' if v is None else 'WRONG')}" for k, v in roles.items()
            ),
        )
    else:
        console.kv("frames", "inferred profile has no protocol block")

    console.write()
    console.table(
        ["METRIC", "SCORE"], [[name, _fmt(value)] for name, value in data["headline"].items()]
    )
