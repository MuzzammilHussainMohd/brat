"""Stage 2a evidence extraction: inventory, bytecode scan, slicing, bundling, scoring.

Unit tests use synthetic zips, fake instructions and a fake jadx tree, so they
need neither APKs nor jadx. The integration tests at the bottom run the real
pipeline on the lab APKs when they are present ($BRAT_LAB_APKS, default
local/lab/apks in the repo, which is git-ignored) and skip otherwise.
"""

import json
import os
import struct
import zipfile
from pathlib import Path

import pytest

from brat.learn.evidence.analyze import (
    Analysis,
    Anchor,
    MethodRef,
    _scan_method,
    outer_class,
    slice_for,
)
from brat.learn.evidence.bundle import method_source
from brat.learn.evidence.inventory import HERMES_MAGIC, inspect_apk
from brat.learn.evidence.score import R8Mapping, score_evidence

FIXTURES = Path(__file__).parent / "fixtures"
GLUCOSE_MEASUREMENT = "00002a18-0000-1000-8000-00805f9b34fb"


def _apk(tmp_path, files: dict[str, bytes]) -> str:
    path = tmp_path / "app.apk"
    with zipfile.ZipFile(path, "w") as zf:
        for name, data in files.items():
            zf.writestr(name, data)
    return str(path)


# -- inventory ----------------------------------------------------------------


def test_plain_android_app_is_dex_analysable(tmp_path):
    inv = inspect_apk(
        _apk(
            tmp_path,
            {
                "classes.dex": b"dex\n035\x00 ... 3f6b0a11-6d21-4c8e-9b7a-2e1d5c0f4a01 ...",
                "classes2.dex": b"dex\n035\x00 00002A18-0000-1000-8000-00805f9b34fb",
                "lib/arm64-v8a/libblecore.so": b"\x7fELF",
                "res/drawable/icon.png": b"3f6b0a11-6d21-4c8e-9b7a-2e1d5c0f4a01",  # not scanned
            },
        )
    )
    assert inv.dex_files == ["classes.dex", "classes2.dex"]
    assert inv.frameworks == [] and inv.dex_covers_ble
    assert set(inv.uuids) == {"3f6b0a11-6d21-4c8e-9b7a-2e1d5c0f4a01", GLUCOSE_MEASUREMENT}
    assert inv.uuids[GLUCOSE_MEASUREMENT].short == "2a18"
    assert inv.native_libs[0].ble_hint and inv.abis == ["arm64-v8a"]


def test_flutter_app_is_flagged_as_outside_dex(tmp_path):
    inv = inspect_apk(
        _apk(
            tmp_path,
            {
                "classes.dex": b"dex",
                "lib/arm64-v8a/libflutter.so": b"\x7fELF",
                "lib/arm64-v8a/libapp.so": b"\x7fELF 0000180d-0000-1000-8000-00805f9b34fb",
                "assets/flutter_assets/AssetManifest.json": b"{}",
            },
        )
    )
    assert "flutter" in inv.frameworks and not inv.dex_covers_ble
    assert "0000180d-0000-1000-8000-00805f9b34fb" in inv.uuids  # found in libapp.so
    assert any("Dart" in note for note in inv.notes)


@pytest.mark.parametrize(
    "head, kind", [(HERMES_MAGIC + b"\x00" * 8, "hermes"), (b"var __BUNDLE__=1;", "javascript")]
)
def test_react_native_bundle_kind_is_detected(tmp_path, head, kind):
    inv = inspect_apk(_apk(tmp_path, {"classes.dex": b"dex", "assets/index.android.bundle": head}))
    assert inv.frameworks == ["react-native"] and inv.js_bundle == kind
    assert any("Hermes" in n for n in inv.notes) == (kind == "hermes")


def test_xamarin_utf16_uuids_are_found(tmp_path):
    uuid = "6e400001-b5a3-f393-e0a9-e50e24dcca9e"
    inv = inspect_apk(
        _apk(
            tmp_path,
            {
                "classes.dex": b"dex",
                "assemblies/Patch.Ble.dll": b"MZ\x00"
                + uuid.upper().encode("utf-16-le")
                + b"\x00\x00",
                "lib/arm64-v8a/libmonodroid.so": b"\x7fELF",
            },
        )
    )
    assert "xamarin" in inv.frameworks and uuid in inv.uuids
    assert inv.uuids[uuid].files == ["assemblies/Patch.Ble.dll"]


# -- bytecode scan ----------------------------------------------------------------


class _Ins:
    def __init__(self, name, output):
        self._name, self._output = name, output

    def get_name(self):
        return self._name

    def get_output(self):
        return self._output


class _Method:
    def __init__(self, *ins):
        self._ins = [_Ins(*i) for i in ins]

    def get_instructions(self):
        return iter(self._ins)


def test_scan_ties_a_string_uuid_to_the_field_it_is_stored_in():
    scan = _scan_method(
        _Method(
            ("const-string", 'v0, "3F6B0A11-6D21-4C8E-9B7A-2E1D5C0F4A01"'),
            (
                "invoke-static",
                "v0, Ljava/util/UUID;->fromString(Ljava/lang/String;)Ljava/util/UUID;",
            ),
            ("move-result-object", "v0"),
            ("sput-object", "v0, Lcom/x/Protocol;->COMMAND Ljava/util/UUID;"),
        )
    )
    assert scan.uuids == {"3f6b0a11-6d21-4c8e-9b7a-2e1d5c0f4a01"}
    assert scan.stored == {"Lcom/x/Protocol;->COMMAND": "3f6b0a11-6d21-4c8e-9b7a-2e1d5c0f4a01"}
    assert scan.writes == {"Lcom/x/Protocol;->COMMAND"}
    assert not scan.reads and scan.byte_score == 0 and not scan.ui


def test_scan_recovers_a_uuid_r8_folded_into_two_longs():
    msb = 0x00002A1800001000
    lsb = struct.unpack(">q", bytes.fromhex("800000805f9b34fb"))[0]
    scan = _scan_method(
        _Method(
            ("new-instance", "v0, Ljava/util/UUID;"),
            ("const-wide", f"v1, {msb}"),
            ("const-wide", f"v3, {lsb}"),
            ("invoke-direct", "v0, v1, v2, v3, v4, Ljava/util/UUID;-><init>(J J)V"),
            ("sput-object", "v0, La/b;->a Ljava/util/UUID;"),
        )
    )
    assert scan.uuids == {GLUCOSE_MEASUREMENT}
    assert scan.stored == {"La/b;->a": GLUCOSE_MEASUREMENT}


def test_scan_counts_byte_handling_ui_and_field_reads():
    scan = _scan_method(
        _Method(
            ("sget-object", "v0, Lcom/x/Protocol;->DATA Ljava/util/UUID;"),
            ("aget-byte", "v1, v2, v3"),
            ("and-int/lit16", "v1, v1, 255"),
            ("shl-int/lit8", "v1, v1, 8"),
            ("invoke-virtual", "v4, Ljava/nio/ByteBuffer;->getShort()S"),
            (
                "invoke-virtual",
                "v5, v6, Landroid/widget/TextView;->setText(Ljava/lang/CharSequence;)V",
            ),
        )
    )
    assert scan.reads == {"Lcom/x/Protocol;->DATA"}
    assert scan.byte_score == 4 and scan.ui


# -- slicing ----------------------------------------------------------------


def _m(cls, name, desc="()V"):
    return MethodRef(cls, name, desc)


def test_slice_follows_seeds_anchors_callers_callees_and_ui():
    discover = _m("Lp/Link;", "onServicesDiscovered")
    send = _m("Lp/Link;", "send", "(I [B)V")
    start = _m("Lp/Link;", "startStreaming", "(I)V")
    encode = _m("Lp/Codec;", "encode", "(I [B)[B")
    crc = _m("Lp/Crc;", "compute", "([B I I)I")
    show = _m("Lp/Screen;", "show", "(Lp/Reading;)V")
    screen_on = _m("Lp/Screen;", "onReading", "(Lp/Reading;)V")
    unrelated = _m("Lq/Other;", "work")
    analysis = Analysis(
        package="p",
        app_classes=6,
        obfuscation_ratio=0.0,
        wrappers={},
        anchors=[Anchor(send, "write", "android.bluetooth.BluetoothGatt.writeCharacteristic")],
        uuid_users={"u": {discover}},
        uuid_fields={"u": ["Lp/Proto;->CMD"]},
        callees={send: {encode}, encode: {crc}, start: {send}, discover: {screen_on}},
        byte_score=dict.fromkeys(
            (discover, send, start, encode, crc, show, screen_on, unrelated), 0
        ),
        ui_methods={show},
    )
    picked = slice_for(analysis, "u")
    assert picked[discover] == "uses UUID"
    assert picked[send].startswith("write via")
    assert picked[start].startswith("calls an anchor")
    assert picked[encode] == "called (depth 1)" and picked[crc] == "called (depth 2)"
    assert picked[show].startswith("shows data")  # UI of a class already picked
    assert unrelated not in picked
    assert slice_for(analysis, "unknown") == {}


def test_outer_class_strips_inner_and_lambda_suffixes():
    assert outer_class("Lcom/a/Foo$bar$1;") == "Lcom/a/Foo;"
    assert outer_class("Lh;") == "Lh;"


# -- source extraction ----------------------------------------------------------------

JADX_CLASS = """package defpackage;

/* loaded from: classes.dex */
public final class h {
    public final void a(int i) {
        b(i, new byte[0]);
    }

    public final void a(byte[] bArr, int i) {
        if (bArr.length > i) {
            this.c = bArr[i] & 255;
        }
    }

    /* JADX INFO: renamed from: show, reason: merged with bridge method [inline-methods] */
    public void lambda$onReading$2(Reading reading) {
        this.t.setText(getString(R.string.format_skin_temp, reading.c));
    }

    interface Listener {
        void onReading(Reading reading);
    }
}
"""


@pytest.fixture
def jadx_tree(tmp_path):
    src = tmp_path / "sources" / "defpackage"
    src.mkdir(parents=True)
    (src / "h.java").write_text(JADX_CLASS)
    return tmp_path


def test_overloads_are_told_apart_by_parameter_count(jadx_tree):
    source, exact = method_source(jadx_tree, MethodRef("Lh;", "a", "([B I)V"))
    assert exact and "bArr[i] & 255" in source and "new byte[0]" not in source


def test_methods_jadx_renamed_are_found_by_their_original_name(jadx_tree):
    source, exact = method_source(jadx_tree, MethodRef("Lh;", "show", "(LReading;)V"))
    assert exact and "R.string.format_skin_temp" in source and "renamed from: show" in source


def test_abstract_methods_yield_their_declaration_only(jadx_tree):
    source, exact = method_source(jadx_tree, MethodRef("Lh$Listener;", "onReading", "(LReading;)V"))
    assert exact and source == "void onReading(Reading reading);"


def test_missing_class_yields_nothing(jadx_tree):
    assert method_source(jadx_tree, MethodRef("Lnope/X;", "a", "()V")) == ("", False)


# -- scoring ----------------------------------------------------------------

MAPPING = """# compiler: R8
com.example.vitalpatch.Commands -> R8$$REMOVED$$CLASS$$0:
com.example.vitalpatch.FrameCodec -> c:
    int nextSeq -> a
com.example.vitalpatch.Gone -> R8$$REMOVED$$CLASS$$1:
com.example.vitalpatch.PatchLink -> h:
    1:4:void com.example.vitalpatch.FrameCodec.encode(int,byte[]):22:25 -> b
    1:1:byte[] com.example.vitalpatch.Commands.hello(int):12:12 -> b
    5:9:void send(int,byte[]):99:103 -> b
com.example.vitalpatch.Reading -> j:
com.example.vitalpatch.MainActivity -> com.example.vitalpatch.MainActivity:
"""


def _evidence_dir(tmp_path, methods, uuids=("u1", "u2")):
    d = tmp_path / "ev"
    (d / "bundles").mkdir(parents=True)
    bundle = {
        "uuid": uuids[0],
        "uuids": list(uuids),
        "chars": 1234,
        "methods": [{"class": c, "method": m} for c, m in methods],
    }
    (d / "bundles" / "u1.json").write_text(json.dumps(bundle))
    return d


def test_r8_mapping_records_renames_removals_and_inline_frames(tmp_path):
    path = tmp_path / "mapping.txt"
    path.write_text(MAPPING)
    r8 = R8Mapping(path)
    assert r8.rename["com.example.vitalpatch.FrameCodec"] == "c"
    assert r8.rename["com.example.vitalpatch.Commands"] == "REMOVED"
    assert r8.inlined[("h", "b")] == {
        "com.example.vitalpatch.FrameCodec",
        "com.example.vitalpatch.Commands",
    }


def test_scoring_credits_inlined_code_and_separates_removed_classes(tmp_path):
    mapping = tmp_path / "mapping.txt"
    mapping.write_text(MAPPING)
    truth = tmp_path / "truth.yaml"
    truth.write_text(
        "app: x\ncategory: custom_known\nexpectations:\n"
        "  - name: channel\n    uuids: [u1, u3]\n"
        "    required: [com.example.vitalpatch.PatchLink, com.example.vitalpatch.FrameCodec,\n"
        "               com.example.vitalpatch.Commands, com.example.vitalpatch.Reading,\n"
        "               com.example.vitalpatch.Gone]\n"
        "    context: [com.example.vitalpatch.MainActivity]\n"
    )
    ev = _evidence_dir(tmp_path, [("h", "b"), ("h$1", "run"), ("x", "y")])
    result = score_evidence(ev, truth, mapping)
    e = result["expectations"][0]
    assert result["obfuscated"]
    assert e["found_via_inlining"] == [
        "com.example.vitalpatch.FrameCodec",
        "com.example.vitalpatch.Commands",
    ]
    assert e["missed"] == ["com.example.vitalpatch.Reading"]
    assert e["inlined_or_removed"] == ["com.example.vitalpatch.Gone"]
    assert e["required_recall"] == pytest.approx(3 / 4)
    assert e["context_recall"] == 0.0
    assert e["precision"] == pytest.approx(1 / 2)  # h relevant, x not
    assert e["uuids_without_bundle"] == ["u3"]


def test_unobfuscated_scoring_uses_names_directly(tmp_path):
    ev = _evidence_dir(
        tmp_path,
        [("com.example.vitalpatch.PatchLink", "send")],
        uuids=("3f6b0a11-6d21-4c8e-9b7a-2e1d5c0f4a01",),
    )
    e = score_evidence(ev, FIXTURES / "evidence" / "vitalpatch.yaml")["expectations"][0]
    assert e["found"] == ["com.example.vitalpatch.PatchLink"] and len(e["missed"]) == 4


# -- integration (real APKs, optional) ------------------------------------------

LAB = Path(
    os.environ.get("BRAT_LAB_APKS", Path(__file__).resolve().parents[1] / "local" / "lab" / "apks")
)


def _toolchain_or_skip():
    from brat.learn.evidence.toolchain import ToolchainError, find_toolchain

    try:
        return find_toolchain()
    except ToolchainError as exc:
        pytest.skip(str(exc))


@pytest.mark.parametrize(
    "variant, mapping", [("debug", None), ("release", "vitalpatch-release.mapping.txt")]
)
def test_vitalpatch_evidence_finds_the_whole_codec(tmp_path, variant, mapping):
    apk = LAB / f"vitalpatch-{variant}.apk"
    if not apk.exists():
        pytest.skip(f"{apk} not built")
    from brat.learn.evidence.bundle import extract

    result = extract(str(apk), tmp_path / "ev", _toolchain_or_skip(), tmp_path / "cache")
    assert result["coverage"]["uuids_in_code"] >= 3
    score = score_evidence(
        tmp_path / "ev",
        FIXTURES / "evidence" / "vitalpatch.yaml",
        LAB / mapping if mapping else None,
    )
    assert score["mean_required_recall"] == 1.0
    manifest = json.loads((tmp_path / "ev" / "manifest.json").read_text())
    assert manifest["toolchain"]["androguard_version"] == "4.1.4"
