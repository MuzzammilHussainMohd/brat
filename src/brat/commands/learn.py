"""`brat learn` - model-assisted protocol learning.

    brat learn evidence app.apk -d out/            # app code -> evidence bundles
    brat learn score-evidence out/ truth.yaml      # how much of the codec was found
    brat learn run --evidence out/ --trace cap.jsonl --llm model.yaml -d runs/
                                                   # hypotheses -> verified profile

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
    if args.learn_action == "run":
        return _run(args, console)
    return _evidence(args, console)


def _run(args, console: Console) -> Report:
    from pathlib import Path

    from ..core.profile import load_profile
    from ..learn.hypothesis import Evidence
    from ..learn.llm import LLMClient, LLMConfig, ResponseCache
    from ..learn.pipeline import learn, write_profile
    from ..learn.runs import Run
    from ..learn.trace import load_any

    if args.exchange:
        config = LLMConfig(
            provider="file", model=args.model or "file-exchange", exchange_dir=args.exchange
        )
    elif args.llm:
        config = LLMConfig.load(args.llm)
    else:
        raise ValueError("learn run needs --llm CONFIG.yaml or --exchange DIR")

    trace = None if args.no_traffic or not args.trace else load_any(args.trace)
    base = load_profile(args.profile) if args.profile else None
    evidence = Evidence.load(None if args.no_static else args.evidence, trace)

    inputs = {}
    if args.trace and not args.no_traffic:
        inputs["trace"] = args.trace
    if args.evidence and not args.no_static:
        inputs["evidence_manifest"] = str(Path(args.evidence) / "manifest.json")
    if base is not None:
        inputs["profile"] = str(base.path)
    run = Run(
        args.out_dir,
        args.slug,
        {
            "llm": config.identity(),
            "max_iterations": args.max_iterations,
            "verify": not args.no_verify,
            "ablation": {"static": not args.no_static, "traffic": not args.no_traffic},
        },
        {k: v for k, v in inputs.items() if Path(v).exists()},
        run_index=args.run_index,
    )
    cache = None if args.no_cache else ResponseCache(args.cache)
    client = LLMClient(config, cache=cache, log=run.log_call)
    result = learn(
        evidence,
        client,
        args.slug,
        base_profile=base,
        max_iterations=args.max_iterations,
        verify=not args.no_verify,
        run_index=args.run_index,
    )

    data = {"action": "run", "run_dir": str(run.dir), **result.to_dict()}
    if result.profile:
        data["profile_path"] = str(write_profile(result.profile, run.dir / "profile.yaml"))
        if args.truth:
            from ..core.profile import Profile
            from ..learn.score import HEADLINE_METRICS, _dig, score

            scored = score(
                Profile.from_dict(result.profile),
                load_profile(args.truth),
                frames=trace.frames() if trace else None,
            )
            scored["headline"] = {n: _dig(scored, p) for n, p in HEADLINE_METRICS.items()}
            run.write_json("scores.json", scored)
            data["scores"] = scored["headline"]
    run.write_json("result.json", data)
    run.finish(status=result.status)
    data["totals"] = run.manifest["totals"]
    report = Report(command="learn", target=args.slug)
    report.data = data
    for note in result.notes:
        report.note(note)
    return report


def _evidence(args, console: Console) -> Report:
    from ..learn.evidence.bundle import extract
    from ..learn.evidence.toolchain import find_toolchain

    toolchain = find_toolchain(args.jadx)
    if args.output == "text":
        console.info(
            f"Analysing {args.apk} (jadx {toolchain.jadx_version}, androguard {toolchain.androguard_version}) ..."
        )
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
    report.data = {
        "action": "score-evidence",
        **score_evidence(args.evidence_dir, args.truth, args.mapping),
    }
    return report


def _fmt(value) -> str:
    return "-" if value is None else (f"{value:.2f}" if isinstance(value, float) else str(value))


def render(report: Report, console: Console) -> None:
    data = report.data
    if data["action"] == "run":
        console.header("LEARN")
        console.kv("status", data["status"])
        console.kv("run folder", data["run_dir"])
        if data.get("pending"):
            console.warn(f"waiting for an answer: {data['pending']}")
            console.info(
                "Write the matching .response.json next to it, then run the same command again."
            )
        rows = [
            [
                a["task"],
                str(a["iteration"]),
                {True: "passed", False: "rejected", None: "unverified"}[a["verdict"]["passed"]],
                str(len(a["verdict"]["failures"])),
            ]
            for a in data["attempts"]
        ]
        if rows:
            console.write()
            console.table(["TASK", "ATTEMPT", "VERIFICATION", "FAILURES"], rows)
        if data.get("emulation"):
            em = data["emulation"]
            console.kv(
                "emulation replay",
                f"{em.get('ok', 0)}/{em.get('requests', 0)} captured requests answered correctly",
            )
        if data.get("profile_path"):
            console.kv("profile", data["profile_path"])
        if data.get("scores"):
            console.write()
            console.table(["METRIC", "SCORE"], [[k, _fmt(v)] for k, v in data["scores"].items()])
        totals = data.get("totals") or {}
        console.kv(
            "model calls", f"{totals.get('calls', 0)} ({totals.get('cached_calls', 0)} cached)"
        )
        return
    if data["action"] == "score-evidence":
        console.header("EVIDENCE SCORE")
        console.kv("app", str(data["app"]))
        console.kv("category", str(data["category"]))
        console.kv("obfuscated", "yes (scored through R8 mapping)" if data["obfuscated"] else "no")
        rows = [
            [
                e["name"],
                _fmt(e["required_recall"]),
                _fmt(e["context_recall"]),
                _fmt(e["precision"]),
                str(e["chars"]),
                ", ".join(m.rsplit(".", 1)[-1] for m in e["missed"]) or "-",
            ]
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
    console.kv(
        "obfuscation", f"{cov['obfuscation_ratio']:.0%} of app classes have 1-2 letter names"
    )
    console.kv(
        "BLE call sites",
        ", ".join(f"{k} {v}" for k, v in sorted(cov["anchors_by_role"].items())) or "none",
    )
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
    console.ok(
        f"Written to {data['out_dir']}: bundles/, coverage.json, inventory.json, manifest.json"
    )
