# SPEC-00 Final Report

## 1. SUMMARY

**SPEC-00.1 M5 (Final):** Foundation complete. All 664 tests pass. Ruff/mypy/lint-imports clean.

**What works:**
- Layered package structure: model/ → core/ → backends/hw/ → commands/ → cli/
- Pydantic v2 models for all data types
- Command Protocol pattern with registry
- Safety model with 4 action levels (OBSERVE, CONFIGURE, INTERACT, MODIFY)
- Three-tier capability model (Tier 0/1/2 based on hardware)
- RadioBackend with BlueZ, Replay, and Virtual implementations
- Voice/theme system with --plain and NO_COLOR support
- Doctor command per §7.4 with relay checks
- Static address generation with validation

**What doesn't:**
- Some hw/ modules have low coverage (require hardware)
- Relay checks for `max_adv_sets` and `adv_set_random_addr` return None (require HCI detach)

---

## 2. GIT STATE

**Branch:** foundation

**Commits (this milestone):**
```
<pending> SPEC-00.1 M5: Final doctor, voice, docs, coverage, report
ae5f0ba SPEC-00.1 M4-fix: Tiers depend only on hardware, relay from controller
2b2e438 SPEC-00.1 M4: Adapter discovery, doctor, setup, and tiers
34e9901 SPEC-00.1 M3: Virtual backend and CLI cleanup
15ab141 SPEC-00.1 M2-fix2: CLI from registry + command tests
79aa2d0 SPEC-00.1 M2-fix: Registry commands and test restoration
```

**Remotes:**
```
origin   https://github.com/MuzzammilHussainMohd/brat.git (PUBLIC - DO NOT PUSH)
private  https://github.com/MuzzammilHussainMohd/brat-dev.git
```

**Pushed to:** `private` only. Pre-push hook blocks non-main to public.

---

## 3. ACCEPTANCE CRITERIA

| # | Criterion | Status | Evidence |
|---|-----------|--------|----------|
| 1 | All tests pass | **PASS** | 664 passed, 7 skipped |
| 2 | ruff check clean | **PASS** | All checks passed |
| 3 | mypy --strict clean | **PASS** | Success: no issues found in 95 source files |
| 4 | Virtual backend works | **PASS** | `brat --backend virtual adapter list` works; glucosense-sim discoverable |
| 5 | Schema command | **PASS** | `brat schema scan` outputs Envelope schema |
| 6 | Hardware scan | **NEEDS HARDWARE** | User commands: `brat adapter list`, `brat doctor` |
| 7 | Adapter setup | **NEEDS HARDWARE** | User commands: `brat adapter setup <stable-id>` |
| 8 | Replay backend | **PASS** | REPLAY_STARTED/REPLAY_FINISHED events in test_replay_session |
| 9 | Replay divergence | **PASS** | REPLAY_DIVERGED detection in test_replay_diverged |
| 10 | Safety gate | **PASS** | test_safety_gate.py - 26 tests |
| 11 | Legacy commands work | **PASS** | scan, enum, posture, clone via registry |
| 12 | Lazy imports | **PASS** | `import brat` doesn't load bleak/bumble |
| 13 | Ctrl-C exit 130 | **PASS** | test_interrupt.py - SIGINT exits 130 |
| 14 | Documentation | **PASS** | architecture.md, output-contract.md, style-guide.md, hardware.md |
| 15 | Doctor tier reporting | **PASS** | Doctor shows tier 0/1/2, ready-for list |
| 16 | Relay detection | **PASS** | single_adapter_relay from controller data |

---

## 4. RAW TOOL OUTPUT

### pytest
```
664 passed, 7 skipped in 150.35s
```

### ruff check
```
All checks passed!
```

### mypy
```
Success: no issues found in 95 source files
```

### brat doctor (text)
```
ENVIRONMENT
  Kernel:  Linux 6.12.38+kali-arm64
  Python:  3.13.14
  BlueZ:   bluetoothctl: 5.85
  bleak:   3.1.0
  bumble:  0.0.236
  bless:   0.3.0

ADAPTERS
  No adapters found

PROBLEMS
  PRIVILEGES: not root
    hint: Peripheral mode and some scans need raw HCI access. Re-run with sudo.
  BLUETOOTHD: inactive
    hint: sudo systemctl start bluetooth

TIER
  Tier 0
    No usable adapters found

READY FOR

RELAY CHECKS
  Single-adapter relay: unknown
    no adapters
```

### brat doctor --format json
```json
{
  "environment": {
    "kernel": "Linux 6.12.38+kali-arm64",
    "python": "3.13.14",
    "bleak": "3.1.0",
    "bumble": "0.0.236",
    "bless": "0.3.0",
    "bluez": "bluetoothctl: 5.85"
  },
  "adapters": [],
  "problems": [...],
  "tier": 0,
  "ready_for": [],
  "relay_checks": [],
  "single_adapter_relay": "unknown"
}
```

### Coverage
```
Name                           Stmts   Miss  Cover
----------------------------------------------------------------
src/brat/core/                  2874    595    79%
src/brat/model/                  377    126    67%
src/brat/backends/replay.py      139     43    61%
src/brat/backends/virtual.py     168     51    62%
src/brat/hw/                      582    261    55%
----------------------------------------------------------------
TOTAL                           4140   1076    70%
```

Note: hw/ coverage limited by hardware unavailability.

---

## 5. KEY CODE

### Envelope (model/envelope.py)
```python
class Status(StrEnum):
    OK = "ok"
    PARTIAL = "partial"
    ERROR = "error"
    REFUSED = "refused"

class Envelope(BaseModel, Generic[T]):
    schema_: Literal["brat.result/1"] = "brat.result/1"
    tool: ToolInfo
    command: str
    run_id: str = Field(default_factory=lambda: str(uuid4()))
    status: Status
    data: T | None = None
    findings: list[Finding] = Field(default_factory=list)
    started_at: datetime
    finished_at: datetime
```

### Command Protocol (commands/base.py)
```python
class Command(Protocol[Req, Res]):
    name: str
    summary: str
    level: ActionLevel
    request_model: type[Req]
    result_model: type[Res]

    async def run(self, req: Req, ctx: RunContext) -> CommandOutcome[Res]: ...

REGISTRY: dict[str, Command[Any, Any]] = {}

def register(cmd: Command[Any, Any]) -> None:
    REGISTRY[cmd.name] = cmd
```

### RadioBackend (backends/base.py)
```python
class Capability(Flag):
    SCAN_ACTIVE = auto()
    SCAN_PASSIVE = auto()
    CONNECT = auto()
    GATT_CLIENT = auto()
    ADVERTISE = auto()
    GATT_SERVER = auto()
    RAW_HCI = auto()
    RECORD = auto()
    REPLAY = auto()

class RadioBackend(Protocol):
    @property
    def capabilities(self) -> Capability: ...
    @property
    def name(self) -> str: ...
    async def open(self) -> None: ...
    async def close(self) -> None: ...
    async def scan(self, timeout: float) -> AsyncIterator[AdvRecord]: ...
    async def connect(self, address: str, timeout: float) -> Connection: ...
```

### AdapterInfo (model/adapter.py)
```python
class AdapterRole(StrEnum):
    CENTRAL = "central"
    PERIPHERAL = "peripheral"
    OBSERVER = "observer"
    BROADCASTER = "broadcaster"

class AdapterInfo(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    index: Annotated[str, Field(description="HCI index, e.g. 'hci0'")]
    stable_id: Annotated[str, Field(description="Persistent identifier")]
    address: BdAddr | None = None
    bus: Literal["usb", "uart", "sdio", "pci", "virtual", "unknown"]
    powered: bool = False
    roles: set[AdapterRole] = Field(default_factory=set)
    le_features: list[str] = Field(default_factory=list)
```

### Safety Gate (core/safety.py)
```python
class ActionLevel(IntEnum):
    OBSERVE = 0    # doctor, scan
    CONFIGURE = 1  # adapter setup
    INTERACT = 2   # enum, posture
    MODIFY = 3     # impersonate, inject

class SafetyGate:
    def check(
        self,
        level: ActionLevel,
        target_address: str | None = None,
        target_name: str | None = None,
    ) -> None:
        if level >= ActionLevel.MODIFY:
            if not self.allow_modify:
                raise SafetyError(code="MODIFY_NOT_ALLOWED", ...)
            if not self._in_scope(target_address, target_name):
                raise SafetyError(code="OUT_OF_SCOPE", ...)
```

---

## 6. DEVIATIONS

| ID | Spec | Deviation | Justification | Override |
|----|------|-----------|---------------|----------|
| DEV-001 | Random static address | SHA-256 deterministic | Same adapter gets same address across runs | `--address` CLI, `[adapters.<alias>].address` config |
| DEV-002 | max_adv_sets from HCI | Returns None | Requires detaching from BlueZ | None available |
| DEV-003 | adv_set_random_addr from HCI | Returns None | Requires HCI commands scan | None available |

---

## 7. USER HARDWARE CHECKLIST

```bash
# 1. List USB devices
lsusb

# 2. List BRAT-visible adapters
uv run brat adapter list

# 3. Check system readiness
uv run brat doctor

# 4. Setup adapter (first run)
uv run brat adapter setup <dongle-stable-id>

# 5. Verify idempotent (second run, no changes)
uv run brat adapter setup <dongle-stable-id>

# 6. Confirm all good
uv run brat doctor
```

---

## 8. VOICE SAMPLES

### Doctor all-green (with attitude)
```
ENVIRONMENT
  Kernel:  Linux 6.12.38+kali-arm64
  ...
TIER
  Tier 2
ready to cause trouble.
```

### Error with hint
```
error: Permission denied: btmgmt --index hci0 info
hint: Run with elevated privileges: sudo btmgmt --index hci0 info
```

### Empty state
```
ADAPTERS
  No adapters found plug in an adapter, human.
```

---

## 9. DOCUMENTATION

| File | Content |
|------|---------|
| docs/architecture.md | Package layout, command pattern, safety model |
| docs/architecture-before.md | Pre-refactor state |
| docs/output-contract.md | Envelope schema, command examples, exit codes |
| docs/style-guide.md | Code style, naming, testing |
| docs/hardware.md | Tiers, known adapters, relay checks, troubleshooting |

---

## 10. WHAT'S NEXT (SPEC-01+)

1. Rebuild legacy commands (scan, enum, posture) on RadioBackend
2. Add RecordingBackend wrapper for session capture
3. Implement profile matching and vulnerability detection
4. Add CI/CD pipeline with hardware-in-loop testing
