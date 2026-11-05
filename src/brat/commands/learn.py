"""`brat learn` - model-assisted protocol learning.

    brat learn evidence app.apk -d out/            # app code -> evidence bundles
    brat learn score-evidence out/ truth.yaml      # how much of the codec was found

`evidence` is Stage 2a: deterministic, no model involved. It writes one bundle
per characteristic UUID (decompiled methods that build or parse its bytes, plus
the UI strings they use), a coverage report saying what could not be analysed
and why, and a manifest recording the APK hash and exact tool versions.
"""

from __future__ import annotations

from ..core.console import Console
from ..core.report import Report


async def execute(args, console: Console) -> Report:
    if args.learn_action == "score-evidence":
        return _score(args)
    return _evidence(args, console)


def _evidence(args, console: Console) -> Report:
    from ..learn.evidence.bundle import extract
    from ..learn.evidence.toolchain import find_toolchain

    toolchain = find_toolchain(args.jadx)
    if args.output == "text":
        console.info(f"Analysing {args.apk} (jadx {toolchain.jadx_version}, androguard {toolchain.androguard_version}) ...")
    result = extract(
        args.apk,
        args.out_dir,
        toolchain,
        cache_root=args.cache,
        max_chars=args.max_chars,
        uuids=[u.lower() for u in args.uuid] if args.uuid else None,
    )
    report = Report(command="learn", target=args.apk)
    report.data = {"action": "evidence", "out_dir": args.out_dir, **result}
    for note in result["coverage"]["notes"]:
        report.note(note)
    return report


def _score(args) -> Report:
    from ..learn.evidence.score import score_evidence

    report = Report(command="learn", target=args.evidence_dir)
    report.data = {"action": "score-evidence", **score_evidence(args.evidence_dir, args.truth, args.mapping)}
    return report


def _fmt(value) -> str:
    return "-" if value is None else (f"{value:.2f}" if isinstance(value, float) else str(value))


def render(report: Report, console: Console) -> None:
    data = report.data
    if data["action"] == "score-evidence":
        console.header("EVIDENCE SCORE")
        console.kv("app", str(data["app"]))
        console.kv("category", str(data["category"]))
        console.kv("obfuscated", "yes (scored through R8 mapping)" if data["obfuscated"] else "no")
        rows = [
            [e["name"], _fmt(e["required_recall"]), _fmt(e["context_recall"]), _fmt(e["precision"]),
             str(e["chars"]), ", ".join(m.rsplit(".", 1)[-1] for m in e["missed"]) or "-"]
            for e in data["expectations"]
        ]
        console.write()
        console.table(["EXPECTATION", "RECALL", "CONTEXT", "PRECISION", "CHARS", "MISSED"], rows)
        console.write()
        console.kv("mean required recall", _fmt(data["mean_required_recall"]))
        return

    cov = data["coverage"]
    manifest = data["manifest"]
    console.header("EVIDENCE")
    console.kv("apk", manifest["apk"])
    console.kv("sha256", manifest["apk_sha256"])
    console.kv("package", manifest["package"])
    console.kv("verdict", cov["verdict"])
    console.kv("frameworks", ", ".join(cov["frameworks"]) or "plain Android")
    console.kv("BLE libraries", ", ".join(cov["wrappers"]) or "none (platform API)")
    console.kv("obfuscation", f"{cov['obfuscation_ratio']:.0%} of app classes have 1-2 letter names")
    console.kv("BLE call sites", ", ".join(f"{k} {v}" for k, v in sorted(cov["anchors_by_role"].items())) or "none")
    console.kv("UUIDs", f"{cov['uuids_in_files']} in files, {cov['uuids_in_code']} tied to code")
    rows = []
    for uuid, info in sorted(cov["bundles"].items()):
        if "same_as" in info:
            rows.append([uuid, "same bundle as " + info["same_as"][:8], "", ""])
        else:
            rows.append([uuid, str(info["methods"]), str(info["chars"]), str(info["dropped"])])
    if rows:
        console.write()
        console.table(["UUID", "METHODS", "CHARS", "DROPPED"], rows)
    console.write()
    console.ok(f"Written to {data['out_dir']}: bundles/, coverage.json, inventory.json, manifest.json")
