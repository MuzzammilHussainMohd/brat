"""One directory per experiment run, holding everything needed to reproduce it.

    runs/20261103T151200Z-glucosense-3f9a1c2e/
      manifest.json      code version, config, input hashes, timing, totals
      llm_calls.jsonl    every model call: prompt, response, model, tokens, cost
      artifacts/         intermediate outputs (evidence bundles, hypotheses, profile)
      scores.json        what `brat score` made of the result

The directory name carries a hash of the config and inputs, so two runs of the
same experiment are easy to find side by side; `run_index` separates repeats.
"""

from __future__ import annotations

import hashlib
import json
import platform
import subprocess
import time
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .. import __version__
from .llm.client import CallRecord, canonical


def sha256_file(path: str | Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 16), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _git_commit() -> str | None:
    repo = Path(__file__).resolve().parent
    try:
        commit = subprocess.run(
            ["git", "-C", str(repo), "rev-parse", "HEAD"], capture_output=True, text=True, timeout=5
        ).stdout.strip()
        dirty = subprocess.run(
            ["git", "-C", str(repo), "status", "--porcelain", "--untracked-files=no"],
            capture_output=True,
            text=True,
            timeout=5,
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None
    return f"{commit}{'-dirty' if dirty else ''}" if commit else None


class Run:
    def __init__(
        self,
        root: str | Path,
        label: str,
        config: dict[str, Any],
        inputs: dict[str, str | Path] | None = None,
        run_index: int = 0,
    ) -> None:
        self.inputs = {
            name: {"path": str(path), "sha256": sha256_file(path)}
            for name, path in (inputs or {}).items()
        }
        fingerprint = hashlib.sha256(
            canonical(
                {"config": config, "inputs": {k: v["sha256"] for k, v in self.inputs.items()}}
            ).encode()
        ).hexdigest()[:8]
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        safe = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in label)
        self.dir = Path(root).expanduser() / f"{stamp}-{safe}-{fingerprint}-r{run_index}"
        (self.dir / "artifacts").mkdir(parents=True, exist_ok=False)

        self._t0 = time.monotonic()
        self.totals = {
            "calls": 0,
            "cached_calls": 0,
            "failed_attempts": 0,
            "input_tokens": 0,
            "output_tokens": 0,
            "cost_usd": 0.0,
            "cost_known": True,
        }
        self.manifest: dict[str, Any] = {
            "brat_version": __version__,
            "git_commit": _git_commit(),
            "python": platform.python_version(),
            "started": datetime.now(UTC).isoformat(timespec="seconds"),
            "label": label,
            "run_index": run_index,
            "config_fingerprint": fingerprint,
            "config": config,
            "inputs": self.inputs,
        }
        self._write_manifest()

    def log_call(self, record: CallRecord) -> None:
        with open(self.dir / "llm_calls.jsonl", "a") as fh:
            fh.write(json.dumps(asdict(record)) + "\n")
        t = self.totals
        t["calls"] += 1
        t["cached_calls"] += int(record.cached)
        t["failed_attempts"] += int(not record.valid)
        if not record.cached:
            t["input_tokens"] += record.usage.get("input_tokens", 0)
            t["output_tokens"] += record.usage.get("output_tokens", 0)
            if record.cost_usd is None:
                t["cost_known"] = False
            else:
                t["cost_usd"] += record.cost_usd

    def artifact(self, name: str) -> Path:
        return self.dir / "artifacts" / name

    def write_json(self, name: str, data: Any) -> Path:
        path = self.dir / name
        path.write_text(json.dumps(data, indent=2, default=str))
        return path

    def finish(self, status: str = "ok", error: str | None = None) -> Path:
        totals = dict(self.totals)
        if not totals.pop("cost_known"):
            totals["cost_usd"] = None
        self.manifest.update(
            ended=datetime.now(UTC).isoformat(timespec="seconds"),
            wall_time_s=round(time.monotonic() - self._t0, 3),
            status=status,
            error=error,
            totals=totals,
        )
        return self._write_manifest()

    def _write_manifest(self) -> Path:
        return self.write_json("manifest.json", self.manifest)
