"""What is inside an APK, read straight from the zip without decompiling.

The first question for any companion app is whether its BLE code is in Java/
Kotlin bytecode at all. A Flutter app keeps it in compiled Dart, a React Native
app in a JavaScript (or Hermes bytecode) bundle, a Xamarin/MAUI app in .NET
assemblies - and static slicing of dex sees almost none of it. This module
answers that question, lists native libraries, and finds Bluetooth UUIDs in
every file regardless of format, so the coverage report can say honestly what
was and was not analysable.
"""

from __future__ import annotations

import fnmatch
import re
import zipfile
from dataclasses import dataclass, field
from pathlib import PurePosixPath

# Hermes bytecode files start with this 8-byte magic (0x1F1903C103BC1FC6, LE).
HERMES_MAGIC = bytes.fromhex("c61fbc03c103191f")

UUID_ASCII = re.compile(
    rb"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
)
UUID_UTF16 = re.compile(
    rb"(?:[0-9a-fA-F]\x00){8}-\x00(?:[0-9a-fA-F]\x00){4}-\x00(?:[0-9a-fA-F]\x00){4}-\x00"
    rb"(?:[0-9a-fA-F]\x00){4}-\x00(?:[0-9a-fA-F]\x00){12}"
)
# Bluetooth SIG base UUID suffix: a match is a standard 16-bit UUID in long form.
SIG_SUFFIX = "-0000-1000-8000-00805f9b34fb"

# (framework, glob patterns on zip entry names). First match per framework wins.
FRAMEWORK_MARKERS: dict[str, list[str]] = {
    "flutter": ["lib/*/libflutter.so", "assets/flutter_assets/*"],
    "react-native": [
        "assets/index.android.bundle",
        "lib/*/libreactnativejni.so",
        "lib/*/libreactnative.so",
    ],
    "xamarin": [
        "assemblies/*",
        "lib/*/libmonodroid.so",
        "lib/*/libmonosgen-2.0.so",
        "lib/*/libxamarin-app.so",
    ],
    "cordova": ["assets/www/cordova.js", "assets/www/index.html"],
    "capacitor": ["assets/capacitor.config.json", "assets/public/index.html"],
    "unity": ["lib/*/libunity.so", "lib/*/libil2cpp.so"],
    "kotlin": ["kotlin/*", "META-INF/*.kotlin_module"],
}

# What each framework means for static dex analysis.
FRAMEWORK_COVERAGE: dict[str, str] = {
    "flutter": "BLE logic is compiled Dart (libapp.so); dex slicing cannot see it - runtime evidence needed",
    "react-native": "BLE logic is in the JavaScript bundle; dex holds only the native BLE bridge",
    "xamarin": "BLE logic is in .NET assemblies; dex holds only generated Java bindings",
    "cordova": "BLE logic is in web assets (JavaScript); dex holds only the plugin bridge",
    "capacitor": "BLE logic is in web assets (JavaScript); dex holds only the plugin bridge",
    "unity": "logic is in IL2CPP native code; dex slicing cannot see it",
}


@dataclass
class NativeLib:
    path: str
    abi: str
    size: int

    @property
    def name(self) -> str:
        return PurePosixPath(self.path).name

    @property
    def ble_hint(self) -> bool:
        return bool(re.search(r"ble|bluetooth|gatt", self.name, re.IGNORECASE))


@dataclass
class UuidHit:
    uuid: str
    files: list[str] = field(default_factory=list)

    @property
    def is_sig(self) -> bool:
        return self.uuid.endswith(SIG_SUFFIX)

    @property
    def short(self) -> str | None:
        return self.uuid[4:8] if self.is_sig and self.uuid.startswith("0000") else None


@dataclass
class Inventory:
    path: str
    size: int
    entries: int
    dex_files: list[str]
    frameworks: list[str]
    js_bundle: str | None  # "hermes" | "javascript" | None
    native_libs: list[NativeLib]
    uuids: dict[str, UuidHit]
    notes: list[str] = field(default_factory=list)

    @property
    def abis(self) -> list[str]:
        return sorted({lib.abi for lib in self.native_libs})

    @property
    def dex_covers_ble(self) -> bool:
        """False when a cross-platform framework keeps BLE logic outside dex."""
        return not any(f in FRAMEWORK_COVERAGE for f in self.frameworks)

    def to_dict(self) -> dict:
        return {
            "path": self.path,
            "size": self.size,
            "entries": self.entries,
            "dex_files": self.dex_files,
            "frameworks": self.frameworks,
            "js_bundle": self.js_bundle,
            "dex_covers_ble": self.dex_covers_ble,
            "abis": self.abis,
            "native_libs": [
                {"path": lib.path, "abi": lib.abi, "size": lib.size, "ble_hint": lib.ble_hint}
                for lib in self.native_libs
            ],
            "uuids": {
                u: {"files": h.files, "sig_short": h.short} for u, h in sorted(self.uuids.items())
            },
            "notes": self.notes,
        }


# Files worth scanning for UUIDs. Images, fonts and the like are skipped.
_SCAN_SUFFIXES = (
    ".dex",
    ".so",
    ".bundle",
    ".js",
    ".hbc",
    ".dll",
    ".blob",
    ".json",
    ".xml",
    ".txt",
    ".arsc",
)
_MAX_SCAN_BYTES = 64 * 1024 * 1024


def _scan_uuids(data: bytes) -> set[str]:
    found = {m.group().decode().lower() for m in UUID_ASCII.finditer(data)}
    found |= {m.group().decode("utf-16-le").lower() for m in UUID_UTF16.finditer(data)}
    return found


def inspect_apk(path: str) -> Inventory:
    with zipfile.ZipFile(path) as zf:
        infos = zf.infolist()
        names = [i.filename for i in infos]

        frameworks = [
            fw
            for fw, patterns in FRAMEWORK_MARKERS.items()
            if any(fnmatch.fnmatch(n, p) for p in patterns for n in names)
        ]

        js_bundle = None
        if "assets/index.android.bundle" in names:
            head = zf.read("assets/index.android.bundle")[:8]
            js_bundle = "hermes" if head == HERMES_MAGIC else "javascript"

        native = []
        for info in infos:
            parts = info.filename.split("/")
            if len(parts) == 3 and parts[0] == "lib" and parts[2].endswith(".so"):
                native.append(NativeLib(info.filename, parts[1], info.file_size))

        uuids: dict[str, UuidHit] = {}
        notes: list[str] = []
        for info in infos:
            if not info.filename.lower().endswith(_SCAN_SUFFIXES):
                continue
            if info.file_size > _MAX_SCAN_BYTES:
                notes.append(f"skipped UUID scan of {info.filename} ({info.file_size} bytes)")
                continue
            for uuid in _scan_uuids(zf.read(info)):
                uuids.setdefault(uuid, UuidHit(uuid)).files.append(info.filename)

    dex = sorted(n for n in names if re.fullmatch(r"classes\d*\.dex", n))
    for fw in frameworks:
        if fw in FRAMEWORK_COVERAGE:
            notes.append(f"{fw}: {FRAMEWORK_COVERAGE[fw]}")
    if js_bundle == "hermes":
        notes.append(
            "react-native bundle is Hermes bytecode: UUIDs and strings were scanned, but "
            "its logic needs a Hermes decompiler, which this tool does not include"
        )
    return Inventory(
        path=str(path),
        size=sum(i.file_size for i in infos),
        entries=len(infos),
        dex_files=dex,
        frameworks=frameworks,
        js_bundle=js_bundle,
        native_libs=native,
        uuids=uuids,
        notes=notes,
    )
