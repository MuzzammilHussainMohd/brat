"""Turn an analysis into evidence bundles: bounded, readable, reproducible.

One bundle per characteristic UUID holds the decompiled source of the methods
that slice picked, ordered so the most informative code survives the size cap:
methods that use the UUID, then BLE call sites, then whatever does the most
byte manipulation. UI strings the code references ride along, because "%.2f °C"
next to a parser says more about a field than the parser does.

The output directory is self-describing (manifest.json records the APK hash and
tool versions) so a bundle can be traced back to exactly what produced it.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import xml.etree.ElementTree as ET
from datetime import UTC, datetime
from pathlib import Path

from .analyze import Analysis, MethodRef, analyze, dotted, outer_class, slice_for
from .inventory import Inventory, inspect_apk
from .toolchain import Toolchain

DEFAULT_MAX_CHARS = 40_000
# One method may not take more than this, so a single giant method (a UI tree,
# a generated state machine) cannot crowd every codec out of the bundle.
MAX_METHOD_CHARS = 4_000
_CLASS_FALLBACK_LINES = 150


def sha256_file(path: str | Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def decompile(apk: str, toolchain: Toolchain, cache_root: Path) -> Path:
    """Run jadx once per (APK, jadx version); reuse the result afterwards."""
    key = f"{sha256_file(apk)[:16]}-jadx{toolchain.jadx_version}"
    out = cache_root / key
    if (out / ".complete").exists():
        return out
    out.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, JAVA_OPTS=os.environ.get("JAVA_OPTS", "-Xmx3g"))
    proc = subprocess.run(
        [toolchain.jadx, "-d", str(out), "-j", "2", "--show-bad-code", "--log-level", "error", apk],
        capture_output=True,
        text=True,
        env=env,
    )
    if not (out / "sources").is_dir():
        raise RuntimeError(
            f"jadx produced no sources (exit {proc.returncode}): {proc.stderr[-500:]}"
        )
    # jadx exits non-zero when some methods fail to decompile; the rest is usable.
    (out / ".complete").write_text(
        json.dumps({"exit": proc.returncode, "stderr_tail": proc.stderr[-2000:]})
    )
    return out


def _string_resources(jadx_out: Path) -> dict[str, str]:
    path = jadx_out / "resources" / "res" / "values" / "strings.xml"
    if not path.exists():
        return {}
    try:
        root = ET.parse(path).getroot()
    except ET.ParseError:
        return {}
    return {el.get("name"): "".join(el.itertext()) for el in root.iter("string") if el.get("name")}


def _source_file(jadx_out: Path, cls: str) -> Path:
    name = outer_class(cls)[1:-1]
    # jadx moves classes without a package (common after R8) into "defpackage".
    return jadx_out / "sources" / ((name if "/" in name else f"defpackage/{name}") + ".java")


def _param_count(descriptor: str) -> int:
    inner = descriptor[descriptor.find("(") + 1 : descriptor.find(")")].strip()
    return len(inner.split()) if inner else 0


def _declared_params(text: str, start: int) -> int | None:
    open_at = text.find("(", start)
    close_at = text.find(")", open_at)
    if open_at < 0 or close_at < 0:
        return None
    inner = re.sub(r"<[^<>]*>", "", text[open_at + 1 : close_at]).strip()
    return len(inner.split(",")) if inner else 0


def _brace_block(text: str, start: int) -> str | None:
    open_at = text.find("{", start)
    if open_at < 0 or text.find(";", start, open_at) >= 0:
        return None
    depth = 0
    for i in range(open_at, len(text)):
        if text[i] == "{":
            depth += 1
        elif text[i] == "}":
            depth -= 1
            if depth == 0:
                line_start = text.rfind("\n", 0, start) + 1
                return text[line_start : i + 1]
    return None


def method_source(jadx_out: Path, ref: MethodRef) -> tuple[str, bool]:
    """(source text, True if it is the method alone rather than its whole class).

    Falls back to the start of the class when no declaration can be located;
    callers use `exact` to avoid repeating a class they already hold."""
    path = _source_file(jadx_out, ref.cls)
    if not path.exists():
        return "", False
    text = path.read_text(errors="replace")
    simple = ref.cls[1:-1].rsplit("/", 1)[-1].rsplit("$", 1)[-1]
    if ref.name == "<clinit>":
        pattern = re.compile(r"^\s*static\s*\{", re.MULTILINE)
    else:
        name = simple if ref.name == "<init>" else re.escape(ref.name)
        # A declaration, not a call: the name is not preceded by "." or "new ".
        pattern = re.compile(rf"^(?!.*\b(?:return|new)\b)[^\n.=]*\b{name}\s*\(", re.MULTILINE)
    blocks = []
    wanted = _param_count(ref.descriptor)
    for match in pattern.finditer(text):
        # R8 gives many methods one short name; the parameter count separates
        # most overloads.
        if ref.name != "<clinit>" and _declared_params(text, match.start()) not in (None, wanted):
            continue
        block = _brace_block(text, match.start())
        if block:
            blocks.append(block)
    if not blocks and ref.name not in ("<init>", "<clinit>"):
        # jadx renames methods it merges or must rename, and says so in a
        # comment directly above the declaration it emits under the new name.
        note = re.search(rf"renamed from: {re.escape(ref.name)}\b[^\n]*\n", text)
        if note:
            block = _brace_block(text, note.end())
            if block:
                blocks.append(text[text.rfind("\n", 0, note.start()) + 1 : note.end()] + block)
    if blocks:
        return "\n\n".join(blocks), True
    if ref.name not in ("<init>", "<clinit>"):
        declaration = re.search(
            rf"^[^\n]*\b{re.escape(ref.name)}\s*\([^)]*\)\s*;", text, re.MULTILINE
        )
        if declaration:
            return declaration.group().strip(), True
    lines = text.splitlines()
    clipped = "\n".join(lines[:_CLASS_FALLBACK_LINES])
    if len(lines) > _CLASS_FALLBACK_LINES:
        clipped += f"\n// ... {len(lines) - _CLASS_FALLBACK_LINES} more lines of {path.name}"
    return clipped, False


def _order(analysis: Analysis, picked: dict[MethodRef, str]) -> list[MethodRef]:
    """Seeds, then BLE call sites, then by call distance, then by byte handling.

    Distance comes first among the rest: under the size cap, the code nearest
    the characteristic is what must survive, and byte handling alone would let
    a distant library parser outrank the app's own."""

    def key(m: MethodRef):
        why = picked[m]
        if why == "uses UUID":
            tier, distance = 0, 0
        elif " via " in why:
            tier, distance = 1, 0
        else:
            found = re.search(r"\((?:depth|up) (\d+)\)", why)
            tier, distance = 2, int(found.group(1)) if found else 9
        return (tier, distance, -analysis.byte_score.get(m, 0), m.key)

    return sorted(picked, key=key)


def build_bundle(
    analysis: Analysis, jadx_out: Path, strings: dict[str, str], uuid: str, max_chars: int
) -> dict:
    picked = slice_for(analysis, uuid)
    methods, used, seen_blocks = [], 0, set()
    exact_classes: set[str] = set()
    truncated = 0
    ordered = _order(analysis, picked)
    sources = {ref: method_source(jadx_out, ref) for ref in ordered}
    for ref, (source, exact) in sources.items():
        if exact:
            exact_classes.add(outer_class(ref.cls))
    for ref in ordered:
        source, exact = sources[ref]
        if len(source) > MAX_METHOD_CHARS:
            source = (
                source[:MAX_METHOD_CHARS]
                + f"\n// ... truncated: {len(source) - MAX_METHOD_CHARS} more characters"
            )
        # A whole-class fallback adds nothing when that class's methods are
        # already present individually.
        if (
            not source
            or source in seen_blocks
            or (not exact and outer_class(ref.cls) in exact_classes)
        ):
            continue
        if used + len(source) > max_chars:
            truncated += 1
            continue
        seen_blocks.add(source)
        used += len(source)
        methods.append(
            {
                "class": dotted(ref.cls),
                "method": ref.name,
                "descriptor": ref.descriptor,
                "reason": picked[ref],
                "byte_score": analysis.byte_score.get(ref, 0),
                "exact": exact,
                "source": source,
            }
        )
    referenced = sorted(
        {m for entry in methods for m in re.findall(r"R\.string\.(\w+)", entry["source"])}
    )
    roles = sorted(
        {
            a.role
            for a in analysis.anchors
            if any(dotted(a.method.cls) == e["class"] for e in methods)
        }
    )
    return {
        "uuid": uuid,
        "fields": analysis.uuid_fields.get(uuid, []),
        "roles": roles,
        "methods": methods,
        "strings": {name: strings[name] for name in referenced if name in strings},
        "chars": used,
        "methods_dropped_for_size": truncated,
    }


def coverage(inventory: Inventory, analysis: Analysis, bundles: dict[str, dict]) -> dict:
    in_files = set(inventory.uuids)
    in_code = set(analysis.uuid_users)
    roles: dict[str, int] = {}
    for a in analysis.anchors:
        roles[a.role] = roles.get(a.role, 0) + 1
    if not inventory.dex_covers_ble:
        verdict = (
            "partial: BLE logic is outside dex ("
            + ", ".join(f for f in inventory.frameworks if f not in ("kotlin",))
            + ")"
        )
    elif not bundles:
        verdict = "no evidence: no characteristic UUIDs were tied to code"
    elif analysis.obfuscation_ratio > 0.5:
        verdict = "analysable, obfuscated: names are meaningless, structure and constants remain"
    else:
        verdict = "analysable"
    return {
        "verdict": verdict,
        "frameworks": inventory.frameworks,
        "js_bundle": inventory.js_bundle,
        "native_libs": [lib.name for lib in inventory.native_libs],
        "native_ble_hints": [lib.path for lib in inventory.native_libs if lib.ble_hint],
        "wrappers": analysis.wrappers,
        "obfuscation_ratio": analysis.obfuscation_ratio,
        "app_classes": analysis.app_classes,
        "anchors_by_role": roles,
        "uuids_in_files": len(in_files),
        "uuids_in_code": len(in_code),
        "uuids_only_in_files": sorted(in_files - in_code),
        "uuids_only_in_code": sorted(in_code - in_files),
        "bundles": {
            u: (
                {"same_as": b["same_as"]}
                if "same_as" in b
                else {
                    "methods": len(b["methods"]),
                    "chars": b["chars"],
                    "dropped": b["methods_dropped_for_size"],
                }
            )
            for u, b in bundles.items()
        },
        "notes": inventory.notes + analysis.notes,
    }


def extract(
    apk: str,
    out_dir: str | Path,
    toolchain: Toolchain,
    cache_root: str | Path,
    max_chars: int = DEFAULT_MAX_CHARS,
    uuids: list[str] | None = None,
) -> dict:
    out = Path(out_dir)
    (out / "bundles").mkdir(parents=True, exist_ok=True)
    started = datetime.now(UTC).isoformat(timespec="seconds")

    inventory = inspect_apk(apk)
    analysis = analyze(apk)
    jadx_out = decompile(apk, toolchain, Path(cache_root).expanduser())
    strings = _string_resources(jadx_out)

    targets = sorted(uuids or analysis.uuid_users)
    bundles: dict[str, dict] = {}
    by_content: dict[str, str] = {}
    for u in targets:
        bundle = build_bundle(analysis, jadx_out, strings, u, max_chars)
        if not bundle["methods"]:
            continue
        # UUIDs looked up in the same method share a slice; store it once.
        signature = json.dumps(
            [(m["class"], m["method"], m["descriptor"]) for m in bundle["methods"]]
        )
        if signature in by_content:
            first = bundles[by_content[signature]]
            first["uuids"].append(u)
            first["fields"] += bundle["fields"]
            bundles[u] = {"same_as": by_content[signature]}
            (out / "bundles" / f"{by_content[signature]}.json").write_text(
                json.dumps(first, indent=1)
            )
            continue
        by_content[signature] = u
        bundle["uuids"] = [u]
        bundles[u] = bundle
        (out / "bundles" / f"{u}.json").write_text(json.dumps(bundle, indent=1))

    report = coverage(inventory, analysis, bundles)
    manifest = {
        "apk": str(apk),
        "apk_sha256": sha256_file(apk),
        "package": analysis.package,
        "toolchain": toolchain.to_dict(),
        "params": {"max_chars": max_chars, "uuids": uuids},
        "started": started,
        "finished": datetime.now(UTC).isoformat(timespec="seconds"),
        "jadx_output": str(jadx_out),
    }
    (out / "inventory.json").write_text(json.dumps(inventory.to_dict(), indent=1))
    (out / "coverage.json").write_text(json.dumps(report, indent=1))
    (out / "manifest.json").write_text(json.dumps(manifest, indent=1))
    return {"manifest": manifest, "coverage": report}
