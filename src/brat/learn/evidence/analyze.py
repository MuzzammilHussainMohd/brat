"""Find the code that builds and parses BLE payloads, per characteristic UUID.

Anchors are calls into Android's Bluetooth API (`BluetoothGatt.writeCharacteristic`
and friends) and BLE wrapper libraries. Platform API names survive R8, so they
remain anchors in obfuscated apps even when every app class has been renamed.

UUIDs are tracked the way apps actually use them: a constant string (or, after
R8, a pair of 64-bit constants) is turned into a UUID object, stored in a static
field, and read wherever the characteristic is looked up. The methods that read
it are the seeds; the slice grows from them through the app's own call graph.

All of this is deterministic. The output is a list of methods with reasons,
which `bundle.py` turns into decompiled source.
"""

from __future__ import annotations

import re
import struct
import uuid as uuidlib
from collections import defaultdict, deque
from dataclasses import dataclass, field

UUID_RE = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)

# (class descriptor regex, method name regex, role). Platform API first.
PLATFORM_SINKS: list[tuple[str, str, str]] = [
    (r"Landroid/bluetooth/BluetoothGatt;", r"^writeCharacteristic$", "write"),
    (r"Landroid/bluetooth/BluetoothGattCharacteristic;", r"^setValue$", "write"),
    (r"Landroid/bluetooth/BluetoothGatt;", r"^readCharacteristic$", "read"),
    (
        r"Landroid/bluetooth/BluetoothGattCharacteristic;",
        r"^(getValue|getIntValue|getFloatValue|getStringValue)$",
        "read",
    ),
    (r"Landroid/bluetooth/BluetoothGatt;", r"^setCharacteristicNotification$", "subscribe"),
    (r"Landroid/bluetooth/BluetoothGatt;", r"^writeDescriptor$", "subscribe"),
]
# App-side overrides that receive data.
CALLBACK_SOURCES = r"^(onCharacteristicChanged|onCharacteristicRead)$"

# BLE wrapper libraries: (name, Dalvik package prefixes, method regex for sinks).
WRAPPERS: list[tuple[str, tuple[str, ...], str]] = [
    (
        "nordic-android-ble-library",
        ("Lno/nordicsemi/android/ble/",),
        r"^(writeCharacteristic|readCharacteristic|enableNotifications|enableIndications|setNotificationCallback|setIndicationCallback)$",
    ),
    (
        "nordic-kotlin-ble-library",
        ("Lno/nordicsemi/kotlin/ble/",),
        r"^(write|read|subscribe|setNotifying)$",
    ),
    (
        "rxandroidble",
        ("Lcom/polidea/rxandroidble",),
        r"^(writeCharacteristic|readCharacteristic|setupNotification|setupIndication)$",
    ),
    ("blessed", ("Lcom/welie/blessed/",), r"^(writeCharacteristic|readCharacteristic|setNotify)$"),
    ("kable", ("Lcom/juul/kable/",), r"^(write|read|observe)$"),
    ("fastble", ("Lcom/clj/fastble/",), r"^(write|read|notify|indicate)$"),
    ("sweetblue", ("Lcom/idevicesinc/sweetblue/",), r"^(write|read|enableNotify)$"),
    (
        "react-native-ble-plx",
        ("Lcom/polidea/reactnativeble/", "Lcom/bleplx/"),
        r"^(write|read|monitor)",
    ),
    ("react-native-ble-manager", ("Lit/innove/",), r"^(write|read|startNotification)"),
    ("flutter-blue-plus", ("Lcom/lib/flutter_blue_plus/",), r"^(onMethodCall)$"),
    ("flutter-reactive-ble", ("Lcom/signify/hue/flutterreactiveble/",), r"^(write|read|subscribe)"),
    ("nordic-scanner-compat", ("Lno/nordicsemi/android/support/v18/scanner/",), r"^$"),
]

# Code that is never the app's own. Wrapper packages are added to this.
LIBRARY_PREFIXES: tuple[str, ...] = (
    "Landroid/",
    "Landroidx/",
    "Ljava/",
    "Ljavax/",
    "Lkotlin/",
    "Lkotlinx/",
    "Lcom/google/",
    "Ldagger/",
    "Lhilt_aggregated_deps/",
    "Lokhttp3/",
    "Lokio/",
    "Lretrofit2/",
    "Lio/reactivex/",
    "Lorg/jetbrains/",
    "Lorg/intellij/",
    "Lcom/squareup/",
    "Ltimber/",
    "Lcoil/",
    "Lio/ktor/",
    "Lorg/slf4j/",
    "Lcom/github/",
    "Lcom/airbnb/",
    "Lcom/facebook/",
    "Lio/flutter/",
    "Lno/nordicsemi/android/common/",
    "Lno/nordicsemi/android/log/",
    "Lno/nordicsemi/android/ui/",
    "Lno/nordicsemi/android/analytics/",
    "Lno/nordicsemi/android/permissions",
)

# Instructions that show a method is assembling or picking apart bytes.
BYTE_OPS = re.compile(
    r"^(and-int/lit8|and-int/lit16|shl-int|shl-int/lit8|shr-int|shr-int/lit8|ushr-int|ushr-int/lit8|"
    r"int-to-byte|aget-byte|aput-byte|shl-long|shr-long|ushr-long|or-int/2addr|or-int)$"
)
BYTE_CALLS = re.compile(
    r"Ljava/nio/ByteBuffer;|Ljava/nio/ByteOrder;|Ljava/util/Arrays;->copyOfRange|"
    r"BluetoothGattCharacteristic;->getIntValue|BluetoothGattCharacteristic;->getFloatValue|"
    r"Ljava/lang/(Short|Integer|Long);->reverseBytes"
)

# Objects whose methods run later, invoked by a library rather than the app:
# lambdas, coroutine bodies, flow collectors, listeners. Constructing one is the
# only trace of the call in bytecode, and after R8 merges lambdas their class
# names say nothing - so this is decided by what they extend and implement.
CALLBACK_SUPERS = re.compile(
    r"^L(kotlin/jvm/internal/Lambda|kotlin/coroutines/jvm/internal/(SuspendLambda|RestrictedSuspendLambda|ContinuationImpl|BaseContinuationImpl));$"
)
CALLBACK_INTERFACES = re.compile(
    r"^L(kotlin/jvm/functions/|kotlinx/coroutines/|java/lang/Runnable;|java/util/concurrent/Callable;|"
    r"java/util/function/|io/reactivex/|.*(Listener|Callback|Observer|Collector);)"
)

# Calls that put text on screen: where units, labels and alert thresholds live.
UI_CALLS = re.compile(
    r"->(getString|setText|makeText)\(|Landroid/app/Notification|Landroidx/core/app/NotificationCompat"
)


def is_library(class_name: str, extra: tuple[str, ...] = ()) -> bool:
    return class_name.startswith(LIBRARY_PREFIXES + extra)


def outer_class(class_name: str) -> str:
    """Lcom/a/Foo$bar$1; -> Lcom/a/Foo;"""
    return class_name.split("$", 1)[0].rstrip(";") + ";"


def dotted(class_name: str) -> str:
    return class_name[1:-1].replace("/", ".") if class_name.startswith("L") else class_name


@dataclass(frozen=True)
class MethodRef:
    cls: str
    name: str
    descriptor: str

    @property
    def key(self) -> str:
        return f"{self.cls}->{self.name}{self.descriptor}"


@dataclass
class Anchor:
    method: MethodRef
    role: str  # write | read | subscribe | source
    via: str  # platform API or wrapper name it calls
    chain: list[str] = field(default_factory=list)


@dataclass
class Analysis:
    package: str
    app_classes: int
    obfuscation_ratio: float
    wrappers: dict[str, int]
    anchors: list[Anchor]
    uuid_users: dict[str, set[MethodRef]]
    uuid_fields: dict[str, list[str]]
    callees: dict[MethodRef, set[MethodRef]]
    byte_score: dict[MethodRef, int]
    ui_methods: set[MethodRef] = field(default_factory=set)
    # Classes whose methods a library invokes (lambdas, collectors, listeners).
    callback_classes: set[str] = field(default_factory=set)
    # Constructor -> the other methods of its class. Building an object is the
    # only bytecode trace of code that a library later runs on it.
    instantiates: dict[MethodRef, list[MethodRef]] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)


def _ref(method_analysis) -> MethodRef:
    return MethodRef(method_analysis.class_name, method_analysis.name, method_analysis.descriptor)


def _long_value(output: str) -> int | None:
    try:
        return int(output.split(",")[-1].strip())
    except ValueError:
        return None


def _uuid_from_longs(msb: int, lsb: int) -> str:
    raw = struct.pack(">qq", msb, lsb)
    return str(uuidlib.UUID(bytes=raw))


@dataclass
class MethodScan:
    uuids: set[str]
    stored: dict[str, str]  # field -> UUID stored in it
    reads: set[str]  # fields read
    writes: set[str]  # fields written
    byte_score: int
    ui: bool


def _scan_method(encoded) -> MethodScan:
    """UUIDs a method materialises, fields it stores them in, fields it reads,
    its byte score, and whether it writes to the UI. Field reads are collected here rather than taken from
    androguard's field cross-references, which come back empty in practice."""
    uuids: set[str] = set()
    stored: dict[str, str] = {}
    reads: set[str] = set()
    writes: set[str] = set()
    score = 0
    ui = False
    pending: str | None = None
    longs: list[int] = []
    for ins in encoded.get_instructions():
        name = ins.get_name()
        out = ins.get_output()
        if BYTE_OPS.match(name) or (name.startswith("invoke") and BYTE_CALLS.search(out)):
            score += 1
        if name.startswith("invoke") and UI_CALLS.search(out):
            ui = True
        if name.startswith("const-string"):
            text = out.split(",", 1)[-1].strip().strip('"')
            if UUID_RE.match(text):
                pending = text.lower()
                uuids.add(pending)
        elif name.startswith("const-wide"):
            value = _long_value(out)
            if value is not None:
                longs = (longs + [value])[-2:]
        elif (
            name.startswith("invoke")
            and len(longs) == 2
            and (
                "Ljava/util/UUID;-><init>(J J)V" in out
                or re.search(r"Lkotlin/uuid/Uuid.*\(J J\)", out)
            )
        ):
            msb, lsb = longs
            pending = _uuid_from_longs(msb, lsb)
            uuids.add(pending)
            longs = []
        elif name in ("sput-object", "iput-object") and pending:
            target = out.split(",")[-1].strip()
            stored[target.split(" ")[0]] = pending
            pending = None
        if name.startswith(("sget", "iget")):
            reads.add(out.split(",")[-1].strip().split(" ")[0])
        elif name.startswith(("sput", "iput")):
            writes.add(out.split(",")[-1].strip().split(" ")[0])
    return MethodScan(uuids, stored, reads, writes, score, ui)


def analyze(apk_path: str, max_caller_depth: int = 6) -> Analysis:
    from loguru import logger

    logger.remove()
    from androguard.misc import AnalyzeAPK

    apk, _, dx = AnalyzeAPK(apk_path)
    package = apk.get_package() or ""
    notes: list[str] = []

    internal = [c for c in dx.get_classes() if not c.is_external()]
    wrapper_prefixes = tuple(p for _, prefixes, _ in WRAPPERS for p in prefixes)
    wrappers = {
        name: sum(1 for c in internal if c.name.startswith(prefixes))
        for name, prefixes, _ in WRAPPERS
    }
    wrappers = {k: v for k, v in wrappers.items() if v}

    def app_code(class_name: str) -> bool:
        return not is_library(class_name, wrapper_prefixes)

    app = [c for c in internal if app_code(c.name)]
    short = sum(1 for c in app if len(outer_class(c.name)[1:-1].rsplit("/", 1)[-1]) <= 2)
    obfuscation = short / len(app) if app else 0.0

    # -- per-method scan: UUID materialisation, field stores, byte handling
    uuid_users: dict[str, set[MethodRef]] = defaultdict(set)
    field_uuid: dict[str, str] = {}
    field_readers: dict[str, set[MethodRef]] = defaultdict(set)
    field_writes: dict[MethodRef, set[str]] = {}
    byte_score: dict[MethodRef, int] = {}
    callees: dict[MethodRef, set[MethodRef]] = defaultdict(set)
    abstract: set[MethodRef] = set()
    ui_methods: set[MethodRef] = set()
    by_signature: dict[tuple[str, str], set[MethodRef]] = defaultdict(set)
    for cls in app:
        for ma in cls.get_methods():
            if ma.is_external():
                continue
            ref = _ref(ma)
            by_signature[(ref.name, ref.descriptor)].add(ref)
            if ma.get_method().get_code() is None:
                abstract.add(ref)
                continue
            scan = _scan_method(ma.get_method())
            byte_score[ref] = scan.byte_score
            if scan.ui:
                ui_methods.add(ref)
            for target in scan.reads:
                field_readers[target].add(ref)
            if scan.writes:
                field_writes[ref] = scan.writes
            for u in scan.uuids:
                uuid_users[u].add(ref)
            field_uuid.update(scan.stored)
            for callee_cls, callee, _ in ma.get_xref_to():
                if not callee.is_external() and app_code(callee_cls.name):
                    callees[ref].add(_ref(callee))

    # Constructing a callback object reaches its methods: that is how a lambda
    # body (often the parser) gets run, by a coroutine or flow, not by the app.
    methods_of: dict[str, list[MethodRef]] = defaultdict(list)
    for m in byte_score:
        methods_of[m.cls].append(m)
    callback_classes: set[str] = set()
    instantiates: dict[MethodRef, list[MethodRef]] = {}
    for cls in app:
        supers = {cls.extends} | set(cls.implements or ())
        if any(
            CALLBACK_SUPERS.match(s or "") or CALLBACK_INTERFACES.match(s or "") for s in supers
        ):
            callback_classes.add(cls.name)
        others = [m for m in methods_of.get(cls.name, ()) if m.name not in ("<init>", "<clinit>")]
        for ctor in (m for m in methods_of.get(cls.name, ()) if m.name == "<init>"):
            instantiates[ctor] = others

    # A call to an interface or abstract method reaches every implementation:
    # listener.onReading(r) is how a parsed value gets to the screen. Only in
    # classes that really are subtypes of the declaring type - after R8, a
    # name and signature like `h(Ljava/lang/Object;)` is shared by hundreds of
    # unrelated methods, and matching on that alone floods the slice.
    direct_supers = {c.name: {c.extends, *(c.implements or ())} for c in app}
    subtype_cache: dict[str, set[str]] = {}

    def all_supers(name: str) -> set[str]:
        if name not in subtype_cache:
            subtype_cache[name] = set()
            found, stack = set(), list(direct_supers.get(name, ()))
            while stack:
                s = stack.pop()
                if s and s not in found:
                    found.add(s)
                    stack.extend(direct_supers.get(s, ()))
            subtype_cache[name] = found
        return subtype_cache[name]

    for caller, targets in callees.items():
        for target in list(targets):
            if target in abstract:
                targets.update(
                    m
                    for m in by_signature[(target.name, target.descriptor)]
                    if m not in abstract and target.cls in all_supers(m.cls)
                )

    # Readers of a field holding a UUID use that UUID.
    uuid_fields: dict[str, list[str]] = defaultdict(list)
    for target, u in field_uuid.items():
        uuid_fields[u].append(target)
        uuid_users[u].update(field_readers.get(target, ()))

    # Kotlin reads a file-level `private val` through a generated accessor
    # (access$getX$p) in a separate ...Kt class; the accessor's callers are the
    # real users. Release builds usually inline it, debug builds never do.
    callers_of: dict[MethodRef, set[MethodRef]] = defaultdict(set)
    for caller, targets in callees.items():
        for target in targets:
            callers_of[target].add(caller)
    for users in uuid_users.values():
        for m in list(users):
            if m.name.startswith("access$") or re.match(r"^get[A-Z_]", m.name):
                users.update(callers_of.get(m, ()))

    # One field hop: a method that looks a characteristic up by UUID usually
    # keeps the result in a field, and a different method subscribes or writes
    # through that field (prepare() finds it, initialize() uses it).
    for users in uuid_users.values():
        for m in list(users):
            if m.name == "<clinit>":
                continue
            for written in field_writes.get(m, ()):
                users.update(
                    r
                    for r in field_readers.get(written, ())
                    if r.name not in ("<init>", "<clinit>")
                )

    # -- anchors
    anchors: list[Anchor] = []

    def climb(start, role: str, via: str) -> None:
        """Walk callers up from a library-internal call site to app code."""
        seen = set()
        queue = deque([(start, [])])
        while queue:
            ma, chain = queue.popleft()
            if len(chain) > max_caller_depth:
                continue
            for caller_cls, caller, _ in ma.get_xref_from():
                ref = _ref(caller)
                if ref in seen:
                    continue
                seen.add(ref)
                step = chain + [ref.key]
                if app_code(caller_cls.name):
                    anchors.append(Anchor(ref, role, via, step))
                elif not caller.is_external():
                    queue.append((caller, step))

    for cls_re, name_re, role in PLATFORM_SINKS:
        for sink in dx.find_methods(classname=cls_re, methodname=name_re):
            climb(sink, role, f"{dotted(sink.class_name)}.{sink.name}")
    for wrapper, prefixes, name_re in WRAPPERS:
        if wrapper not in wrappers or name_re == "^$":
            continue
        for prefix in prefixes:
            for sink in dx.find_methods(classname="^" + re.escape(prefix), methodname=name_re):
                role = (
                    "read"
                    if re.match(
                        r"^(read|subscribe|observe|monitor|setNotif|enableNot|setupNot)", sink.name
                    )
                    else "write"
                )
                for caller_cls, caller, _ in sink.get_xref_from():
                    if app_code(caller_cls.name):
                        anchors.append(Anchor(_ref(caller), role, f"{wrapper}:{sink.name}"))
    for ma in dx.find_methods(methodname=CALLBACK_SOURCES):
        if not ma.is_external() and app_code(ma.class_name):
            anchors.append(Anchor(_ref(ma), "source", "BluetoothGattCallback"))

    # De-duplicate anchors on (method, role, via).
    unique: dict[tuple, Anchor] = {}
    for a in anchors:
        unique.setdefault((a.method, a.role, a.via), a)
    anchors = list(unique.values())

    if obfuscation > 0.5:
        notes.append(
            f"{obfuscation:.0%} of app classes have 1-2 character names: the app is obfuscated, "
            "so library code cannot be told apart from app code by name"
        )
    if not uuid_users:
        notes.append(
            "no characteristic UUIDs were found in app code: they may be built at runtime, "
            "come from a server, or live outside dex (see the framework notes)"
        )
    if not anchors:
        notes.append("no BLE API call sites were found in dex")

    return Analysis(
        package=package,
        app_classes=len(app),
        obfuscation_ratio=round(obfuscation, 3),
        wrappers=wrappers,
        anchors=anchors,
        uuid_users=dict(uuid_users),
        uuid_fields=dict(uuid_fields),
        callees=dict(callees),
        byte_score=byte_score,
        ui_methods=ui_methods,
        callback_classes=callback_classes,
        instantiates=instantiates,
        notes=notes,
    )


# A method called from more places than this is a utility (null checks,
# collection helpers, logging), not part of one characteristic's codec. Not
# walking into hubs keeps slices small in obfuscated builds, where library code
# cannot be recognised by name.
HUB_CALLERS = 25


def slice_for(
    analysis: Analysis, uuid: str, depth: int = 3, up: int = 2, hub: int = HUB_CALLERS
) -> dict[MethodRef, str]:
    """Methods relevant to one UUID, each with the reason it was included."""
    seeds = analysis.uuid_users.get(uuid, set())
    picked: dict[MethodRef, str] = dict.fromkeys(seeds, "uses UUID")
    seed_outers = {outer_class(m.cls) for m in seeds}

    for a in analysis.anchors:
        if outer_class(a.method.cls) in seed_outers and a.method not in picked:
            picked[a.method] = f"{a.role} via {a.via}"

    # Callers of an anchor decide *what* is sent (startStreaming -> send), so
    # walk a little way up from anchors before walking down.
    callers: dict[MethodRef, set[MethodRef]] = defaultdict(set)
    for caller, targets in analysis.callees.items():
        for target in targets:
            callers[target].add(caller)
    frontier = [m for m, why in picked.items() if why != "uses UUID"]
    for level in range(1, up + 1):
        nxt = []
        for m in frontier:
            for caller in callers.get(m, ()):
                if caller not in picked:
                    picked[caller] = f"calls an anchor (up {level})"
                    nxt.append(caller)
        frontier = nxt

    # Walking down. Constructing an object reaches the methods a library will
    # later run on it (a merged R8 lambda class has no other link to the
    # parser it contains). That costs one step - or none for objects that are
    # recognisably callbacks, since `flow.mapNotNull { parse(it) }` is one
    # logical call spread over several generated classes.
    cost: dict[MethodRef, int] = dict.fromkeys(picked, 0)
    queue = deque(picked)

    def visit(m: MethodRef, target: MethodRef, step: int, why: str) -> None:
        if len(callers.get(target, ())) > hub:
            return
        level = cost[m] + step
        if level > depth or cost.get(target, depth + 1) <= level:
            return
        cost[target] = level
        if target not in picked or picked[target].startswith(("called", "method of")):
            picked[target] = f"{why} (depth {level})"
        (queue.appendleft if step == 0 else queue.append)(target)

    while queue:
        m = queue.popleft()
        for callee in analysis.callees.get(m, ()):
            free = callee.cls in analysis.callback_classes and (
                callee.name == "<init>" or callee.cls == m.cls
            )
            visit(m, callee, 0 if free else 1, "called")
        if m.name == "<init>":
            step = 0 if m.cls in analysis.callback_classes else 1
            for method in analysis.instantiates.get(m, ()):
                visit(m, method, step, "method of an object constructed here")

    # Lambdas and inner classes of picked classes hold parsing code that the
    # call graph cannot connect (it runs from a library: coroutines, Rx, flows).
    outers = {outer_class(m.cls) for m in picked}
    for m in analysis.ui_methods:
        if m not in picked and outer_class(m.cls) in outers:
            picked[m] = "shows data in the UI of a picked class"
    for m in list(analysis.byte_score):
        if (
            m not in picked
            and "$" in m.cls
            and outer_class(m.cls) in outers
            and analysis.byte_score[m] > 0
        ):
            picked[m] = "inner/lambda of a picked class with byte handling"
    return picked
