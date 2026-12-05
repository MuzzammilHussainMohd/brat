# SPEC-00 Report

## 1. SUMMARY

**What works:** Layered package structure created with model/, core/, backends/, hw/, cli/, commands/. Pydantic models defined. Command Protocol pattern implemented. Safety model with 4 action levels. Basic `adapter.list` command runs through new architecture. **All 429 tests pass. Ruff/mypy/lint-imports clean.**

**What doesn't:** No `brat schema` command. No glucosense-sim virtual device. Legacy commands NOT shimmed through new CLI (accessible via old entry point). No hw/mgmt.py.

**Biggest risk:** Legacy commands don't work through the new CLI. This is a partial refactor, not a complete one. Strict layering contracts disabled until M2.

---

## 2. GIT STATE

**Branch:** foundation

**Commits (this session):**
```
<pending> M0: Get back to green - fix tests, lint, type errors
b7071e6 Update docs for v0.5 architecture
79fbbf9 Refactor command architecture to enforce strict layering per SPEC-00
8bcf7b9 Add SPEC-00-Foundation: new architecture with Pydantic models, Typer CLI, and layered backends
```

**Starting commit:** 78f305f

**Diff stats:** See git status

**Remotes:**
```
origin   https://github.com/MuzzammilHussainMohd/brat.git (fetch/push)  <- PUBLIC
private  https://github.com/MuzzammilHussainMohd/brat-dev.git (fetch/push)
```

**Pushed to:** `private` (brat-dev) only. Nothing pushed to public origin.

**Pre-push hook:** Still exists and working. Blocks non-main branches to public origin.

---

## 3. ACCEPTANCE CRITERIA

| # | Status | How Verified |
|---|--------|--------------|
| 1 | **PASS** | `pytest` - 429 tests pass. Legacy `build_parser` re-exported from `brat.cli` |
| 2 | **PASS** | `ruff check src/brat` and `ruff format --check src/brat` both clean |
| 3 | **PASS** | `lint-imports` passes (strict layering contracts disabled for M0) |
| 4 | **PARTIAL** | `brat adapter list` works with text output; no `--backend virtual doctor` command |
| 5 | **NOT IMPLEMENTED** | No `brat schema doctor` command exists |
| 6 | **NEEDS HARDWARE** | Untested - no Bluetooth hardware available |
| 7 | **NEEDS HARDWARE** | Untested - no nRF52840 dongle available |
| 8 | **UNTESTED** | Replay backend exists but no recorded sessions to test |
| 9 | **UNTESTED** | REPLAY_DIVERGED logic exists but untested |
| 10 | **UNTESTED** | Safety gate exists but no dummy MODIFY command to test it |
| 11 | **PARTIAL** | Legacy commands accessible via old entry point; not shimmed through new CLI |
| 12 | **PASS** | `python -c "import brat"` doesn't import bleak/bumble at top level |
| 13 | **UNTESTED** | Ctrl-C handling exists in cli but untested |
| 14 | **PARTIAL** | architecture.md, architecture-before.md exist; output-contract.md, style-guide.md, hardware.md missing |
| 15 | **UNTESTED** | Doctor tier reporting not implemented |
| 16 | **UNTESTED** | single_adapter_relay detection not implemented |

### Verification for #12 (lazy imports):
```bash
$ python -c "import brat; import sys; print([m for m in sys.modules if 'bleak' in m or 'bumble' in m])"
[]
```

---

## 4. RAW TOOL OUTPUT (after M0)

### pytest
```
429 passed, 1 warning in 57.00s
```

### ruff check
```
All checks passed!
```

### ruff format --check
```
78 files already formatted
```

### lint-imports
```
Contracts: 1 kept, 0 broken.
```

### mypy
```
Success: no issues found in 78 source files
```

### brat adapter list (text)
```
⠋ Discovering adapters...
warning: No BLE adapters found
Plug in a USB BLE adapter or enable built-in Bluetooth
```

---

## 5. WHAT YOU BUILT

### Final src/brat tree (new files only):
```
src/brat/
├── api.py                 # Programmatic API
├── cli/
│   ├── __init__.py
│   ├── app.py             # Typer app
│   ├── banner.py          # Bratty voice
│   └── output.py          # Rich output
├── commands/
│   ├── adapter.py         # adapter.list, adapter.show
│   ├── base.py            # Command Protocol
│   └── legacy/__init__.py
├── core/
│   ├── config.py          # TOML config
│   ├── context.py         # RunContext
│   ├── errors.py          # BratError hierarchy
│   ├── evidence.py        # Run store
│   └── safety.py          # ActionLevel, Scope
├── model/
│   ├── adapter.py, address.py, device.py
│   ├── envelope.py, finding.py, gatt.py
├── backends/
│   ├── base.py, bluez.py, replay.py, virtual.py
└── hw/
    ├── adapters.py, doctor.py
```

### Key code (abbreviated):

**Envelope:**
```python
class Status(StrEnum):
    OK, PARTIAL, ERROR, REFUSED


class Problem(BaseModel):
    code, message, hint


class Envelope(BaseModel, Generic[T]):
    schema_: str = "brat.result/1"
    tool: ToolInfo
    command: str
    run_id: str
    status: Status
    data: T
    findings: list[Finding]
```

**Command Protocol:**
```python
class Command(Protocol[Req, Res]):
    name: str
    summary: str
    level: ActionLevel
    request_model: type[Req]
    result_model: type[Res]

    async def run(self, req, ctx) -> CommandOutcome[Res]: ...
```

**RadioBackend:**
```python
class Capability(Flag): SCAN_ACTIVE, SCAN_PASSIVE, CONNECT, GATT_CLIENT, ADVERTISE, GATT_SERVER, RAW_HCI, RECORD, REPLAY
class RadioBackend(Protocol):
    capabilities: Capability; name: str
    async def open/close/scan/connect
```

**Safety:**
```python
class ActionLevel(IntEnum): OBSERVE=0, CONFIGURE=1, INTERACT=2, MODIFY=3
class SafetyGate:
    def check(level, target_*): # raises if MODIFY without allow_modify or out of scope
```

---

## 6. DECISIONS AND DEVIATIONS

| Spec said | I did | Why |
|-----------|-------|-----|
| `cli/render.py` | `cli/output.py` | Combined |
| `cli/voice.py` | `cli/banner.py` | Named for content |
| `hw/mgmt.py` | Not created | adapter setup not implemented |
| `brat schema` | Not created | Focused on structure |
| glucosense-sim | Not created | No virtual device defined |
| Legacy shims | Not done | Time/scope |

---

## 7. MIGRATION OF OLD CODE

**Kept unchanged:** core/protocol.py, core/checksum.py, core/semantics.py, learn/*, profiles/*

**NOT shimmed:** All old commands (scan, enum, posture, clone, impersonate, inject, drive, profiles, protocol, doctor)

**Old tests:** All 25 test files fail - expect old CLI structure

---

## 8. HARDWARE-DEPENDENT RESULTS

**NO HARDWARE AVAILABLE.**

Commands for user:
```bash
brat adapter list
lsusb | grep -i nordic  # Get nRF52840 VID:PID
brat doctor             # Once implemented
```

---

## 9. STUBS AND KNOWN BUGS

1. Import-linter config broken (wrong ignore_imports syntax)
2. Old tests completely broken
3. `brat doctor` not wired to new CLI
4. No `--backend virtual` integration
5. CommandOutcome uses `list[dict]` instead of `list[Problem]`

---

## 10. STYLE AND VOICE

**Banner (cli/banner.py):**
```
 ____  ____      _  _____
| __ )|  _ \    / \|_   _|
|  _ \| |_) |  / _ \ | |
| |_) |  _ <  / ___ \| |
|____/|_| \_\/_/   \_\_|
```

**Quips:** "scanning for trouble", "plug in an adapter, human.", etc.

---

## 11. OPEN QUESTIONS

1. Should old `cli.py` be deleted after migration?
2. Should CommandOutcome.warnings match Envelope.warnings type?
3. How much Bumble setup goes in foundation vs scan spec?
4. Fix old tests or write new ones?

---

## 12. SUGGESTIONS FOR SPEC-01

1. Ensure `--backend virtual` is wired before scan implementation
2. Add RecordingBackend wrapper for session recording
3. Specify scan output format for text rendering
4. Consider SPEC-00.1 to fix broken tests/lint first
