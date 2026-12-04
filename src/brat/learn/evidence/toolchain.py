"""Locate the decompiler and record exact tool versions for run metadata.

An evidence bundle is only reproducible if the decompiler that produced it is
known exactly, so every run records jadx's, androguard's and Java's versions
next to the APK's hash.
"""

from __future__ import annotations

import importlib.metadata
import os
import shutil
import subprocess
from dataclasses import dataclass


class ToolchainError(RuntimeError):
    pass


@dataclass
class Toolchain:
    jadx: str
    jadx_version: str
    androguard_version: str
    java_version: str

    def to_dict(self) -> dict:
        return {
            "jadx": self.jadx,
            "jadx_version": self.jadx_version,
            "androguard_version": self.androguard_version,
            "java_version": self.java_version,
        }


def _first_line(cmd: list[str]) -> str:
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ToolchainError(f"could not run {cmd[0]}: {exc}") from None
    text = (out.stdout or out.stderr).strip()
    return text.splitlines()[0] if text else ""


def find_toolchain(jadx: str | None = None) -> Toolchain:
    """`jadx` may be a path; otherwise $BRAT_JADX, then PATH."""
    path = jadx or os.environ.get("BRAT_JADX") or shutil.which("jadx")
    if not path or not os.path.exists(path):
        raise ToolchainError(
            "jadx not found. Install it and put it on PATH, set BRAT_JADX, or pass --jadx."
        )
    try:
        androguard = importlib.metadata.version("androguard")
    except importlib.metadata.PackageNotFoundError:
        raise ToolchainError(
            "androguard is not installed: pip install 'brat-ble[evidence]'"
        ) from None
    return Toolchain(
        jadx=path,
        jadx_version=_first_line([path, "--version"]),
        androguard_version=androguard,
        java_version=_first_line(["java", "-version"]),
    )
