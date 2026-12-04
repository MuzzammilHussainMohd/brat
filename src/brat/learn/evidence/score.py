"""Score evidence bundles against the classes known to hold the codec.

Ground truth names classes in source terms. For an obfuscated build, R8's
mapping file translates them to what the APK actually contains. A class R8
inlined or merged away no longer exists, so it cannot be found by anyone and
is reported separately instead of counting as a miss.

    recall     share of required classes present in the bundles for those UUIDs
    precision  share of bundle classes that are required or context classes
    chars      how much text the bundles cost (what a model would have to read)
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import yaml

_MAPPING_LINE = re.compile(r"^(\S+) -> (\S+):$")
# A member line whose method is qualified with another class is an inline
# frame: that class's code now lives inside this method.
_INLINE_FRAME = re.compile(
    r"^\s+(?:\d+:\d+:)?\S+ ([\w$.]+)\.[\w$<>]+\(.*\)(?::\d+(?::\d+)?)? -> (\S+)$"
)


class R8Mapping:
    def __init__(self, path: str | Path) -> None:
        self.rename: dict[str, str] = {}
        # (obfuscated class, obfuscated method) -> original classes inlined into it
        self.inlined: dict[tuple[str, str], set[str]] = {}
        current = None
        for line in Path(path).read_text().splitlines():
            match = _MAPPING_LINE.match(line)
            if match:
                original, renamed = match.groups()
                self.rename[original] = "REMOVED" if "R8$$REMOVED" in renamed else renamed
                current = renamed
                continue
            frame = _INLINE_FRAME.match(line)
            if frame and current:
                self.inlined.setdefault((current, frame.group(2)), set()).add(frame.group(1))


def load_mapping(path: str | Path) -> dict[str, str]:
    """Original class name -> obfuscated name (or "REMOVED") from an R8 mapping."""
    return R8Mapping(path).rename


def _outer(name: str) -> str:
    return name.split("$", 1)[0]


def _load_bundles(evidence_dir: Path) -> dict[str, dict]:
    """UUID -> bundle, following `same_as` links."""
    bundles = {}
    for path in (evidence_dir / "bundles").glob("*.json"):
        bundle = json.loads(path.read_text())
        for u in bundle.get("uuids", [bundle.get("uuid")]):
            bundles[u] = bundle
    return bundles


def score_evidence(
    evidence_dir: str | Path, truth_path: str | Path, mapping: str | Path | None = None
) -> dict:
    evidence_dir = Path(evidence_dir)
    truth = yaml.safe_load(Path(truth_path).read_text())
    r8 = R8Mapping(mapping) if mapping else None
    rename = r8.rename if r8 else {}
    bundles = _load_bundles(evidence_dir)

    def translate(name: str) -> str | None:
        if not rename:
            return name
        return rename.get(name)  # None: not in the mapping at all

    results = []
    for exp in truth["expectations"]:
        found_bundles = {id(bundles[u]): bundles[u] for u in exp["uuids"] if u in bundles}
        classes = {_outer(m["class"]) for b in found_bundles.values() for m in b["methods"]}
        chars = sum(b["chars"] for b in found_bundles.values())
        # Original classes whose code R8 inlined into a method that is present.
        absorbed: set[str] = set()
        if r8:
            for b in found_bundles.values():
                for m in b["methods"]:
                    absorbed |= r8.inlined.get((m["class"], m["method"]), set())

        hit, missed, gone, via_inline = [], [], [], []
        for original in exp["required"]:
            actual = translate(original)
            if actual not in (None, "REMOVED") and actual in classes:
                hit.append(original)
            elif original in absorbed:
                hit.append(original)
                via_inline.append(original)
            elif actual in (None, "REMOVED"):
                gone.append(original)
            else:
                missed.append(original)
        context = [c for c in exp.get("context", []) if translate(c) not in (None, "REMOVED")]
        context_hit = [c for c in context if translate(c) in classes]

        relevant = {translate(c) for c in exp["required"] + exp.get("context", [])} - {
            None,
            "REMOVED",
        }
        scorable = len(hit) + len(missed)
        results.append(
            {
                "name": exp["name"],
                "uuids_with_bundle": sorted(u for u in exp["uuids"] if u in bundles),
                "uuids_without_bundle": sorted(u for u in exp["uuids"] if u not in bundles),
                "required_recall": len(hit) / scorable if scorable else None,
                "context_recall": len(context_hit) / len(context) if context else None,
                "precision": len(classes & relevant) / len(classes) if classes else None,
                "bundle_classes": len(classes),
                "chars": chars,
                "found": hit,
                "found_via_inlining": via_inline,
                "missed": missed,
                "inlined_or_removed": gone,
            }
        )

    recalls = [r["required_recall"] for r in results if r["required_recall"] is not None]
    return {
        "app": truth.get("app"),
        "category": truth.get("category"),
        "obfuscated": bool(rename),
        "mean_required_recall": sum(recalls) / len(recalls) if recalls else None,
        "expectations": results,
    }
