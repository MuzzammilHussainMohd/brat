# SPEC-00 Final Report

## 1. SUMMARY

**SPEC-00.1 M5-fix (Final):** Foundation complete. All 733 tests pass. All gate checks pass.

**What works:**
- Layered package structure: model/ → core/ → backends/hw/ → commands/ → cli/
- Pydantic v2 models for all data types
- Command Protocol pattern with registry
- Safety model with 4 action levels (OBSERVE, CONFIGURE, INTERACT, MODIFY)
- Three-tier capability model (Tier 0/1/2 based on hardware)
- RadioBackend with BlueZ, Replay, and Virtual implementations
- Voice/theme system per §11: deterministic, --plain flag, error[CODE] format
- Doctor command per §7.4 with relay checks and sources
- Static address generation with validation
- **brat.result/1 Envelope** for JSON output with all required fields
- **§7.2 problem codes**: NO_ADAPTER, BLUETOOTHD_DOWN, ADAPTER_BLOCKED, etc.
- **No PRIVILEGES problem**: Not being root is not a problem

**What doesn't:**
- Coverage at 73% (target 85%): hw/adapters.py and hw/doctor.py require D-Bus/sysfs mocking infrastructure
- Relay checks max_adv_sets/adv_set_random_addr return None (require HCI detach)

---

## 2. GIT STATE

**Branch:** foundation

**Commits (this milestone):**
```
74cf18f SPEC-00.1 M5-fix: Envelope, §7.2 codes, coverage tests
e6b40cc SPEC-00.1 M5-fix: Voice deterministic, format clean, real output
1bd0610 SPEC-00.1 M5: Doctor per 7.4, voice/theme, docs, final report
ae5f0ba SPEC-00.1 M4-fix: Tiers depend only on hardware, relay from controller
2b2e438 SPEC-00.1 M4: Adapter discovery, doctor, setup, and tiers
34e9901 SPEC-00.1 M3: Virtual backend and CLI cleanup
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
| 1 | All tests pass | **PASS** | `733 passed, 7 skipped` |
| 2 | ruff check clean | **PASS** | `All checks passed!` |
| 3 | mypy --strict clean | **PASS** | `Success: no issues found in 96 source files` |
| 4 | Virtual backend works | **PASS** | `brat --backend virtual adapter list` succeeds |
| 5 | Schema command | **PASS** | `brat schema scan` outputs Envelope schema |
| 6 | Hardware scan | **NEEDS HARDWARE** | `brat adapter list` / `brat doctor` |
| 7 | Adapter setup | **NEEDS HARDWARE** | `brat adapter setup <stable-id>` |
| 8 | Replay backend | **PASS** | REPLAY_STARTED/FINISHED in test_replay_session |
| 9 | Replay divergence | **PASS** | REPLAY_DIVERGED detection tested |
| 10 | Safety gate | **PASS** | test_safety_gate.py - 26 tests |
| 11 | Legacy commands work | **PASS** | scan, enum, posture, clone via registry |
| 12 | Lazy imports | **PASS** | `import brat` doesn't load bleak/bumble |
| 13 | Ctrl-C exit 130 | **PASS** | test_interrupt.py - SIGINT exits 130 |
| 14 | Documentation | **PASS** | architecture.md, output-contract.md, style-guide.md, hardware.md |
| 15 | Doctor tier reporting | **PASS** | Doctor shows tier, ready-for list, relay checks |
| 16 | Relay detection | **PASS** | single_adapter_relay from controller data with sources |
| 17 | Envelope structure | **PASS** | JSON has schema, tool, command, run_id, timestamps, status, data, findings |
| 18 | §7.2 problem codes | **PASS** | BLUETOOTHD_DOWN not PRIVILEGES, no duplicates |

---

## 4. RAW TOOL OUTPUT

### pytest
```
733 passed, 7 skipped in 164.63s (0:02:44)
```

### ruff check
```
All checks passed!
```

### ruff format --check
```
146 files already formatted
```

### mypy
```
Success: no issues found in 96 source files
```

### lint-imports
```
Analyzed 149 files, 776 dependencies.
-------------------------------------

Layering: model imports nothing from brat KEPT
Layering: commands don't import typer/rich/bleak directly KEPT (28 ignored imports)
Layering: core doesn't import typer/rich/bleak KEPT (3 ignored imports)

Contracts: 3 kept, 0 broken.
```

### brat --plain doctor (real output from this machine)
```
ENVIRONMENT
  Kernel:  Linux 6.12.38+kali-arm64
  Python:  3.13.14
  BlueZ:   bluetoothctl: 5.85
  bleak:   3.1.0
  bumble:  0.0.236
  bless:   0.3.0

ADAPTERS
  No adapters found. Plug in a BLE adapter, then run: brat adapter list

PROBLEMS
  BLUETOOTHD_DOWN: inactive
    hint: sudo systemctl start bluetooth

TIER
  Tier 0
    No usable adapters found

READY FOR

RELAY CHECKS
  Single-adapter relay: unknown
    no adapters
```

### brat --format json doctor (real output with brat.result/1 Envelope)
```json
{
  "schema": "brat.result/1",
  "tool": {
    "name": "brat",
    "version": "0.5.0.dev0"
  },
  "command": "doctor",
  "run_id": "e60b5168-ed0f-470c-a248-5954516439c2",
  "started_at": "2026-12-05T16:31:56.234432+00:00",
  "finished_at": "2026-12-05T16:32:01.257351+00:00",
  "status": "partial",
  "adapter": null,
  "data": {
    "environment": {
      "kernel": "Linux 6.12.38+kali-arm64",
      "python": "3.13.14",
      "bleak": "3.1.0",
      "bumble": "0.0.236",
      "bless": "0.3.0",
      "bluez": "bluetoothctl: 5.85"
    },
    "adapters": [],
    "problems": [
      {
        "code": "BLUETOOTHD_DOWN",
        "message": "inactive",
        "hint": "sudo systemctl start bluetooth"
      }
    ],
    "tier": 0,
    "ready_for": [],
    "relay_checks": [],
    "single_adapter_relay": "unknown"
  },
  "findings": [],
  "warnings": [],
  "errors": []
}
```

### Coverage
```
Name                           Stmts   Miss  Cover
----------------------------------------------------------------
src/brat/backends/replay.py      139     43    61%
src/brat/backends/virtual.py     168     51    62%
src/brat/core/__init__.py          6      0   100%
src/brat/core/ble.py             161     67    52%
src/brat/core/checksum.py         86      6    91%
src/brat/core/config.py          134     77    33%
src/brat/core/consent.py          59     46    19%
src/brat/core/console.py         110     42    55%
src/brat/core/context.py         100     48    42%
src/brat/core/errors.py           56      0   100%
src/brat/core/evidence.py        155     22    81%
src/brat/core/findings.py         95     11    85%
src/brat/core/infer.py           164      6    93%
src/brat/core/peripheral.py      627    131    76%
src/brat/core/profile.py         358     22    90%
src/brat/core/protocol.py        415     36    88%
src/brat/core/report.py          121     86    20%
src/brat/core/safety.py           93      9    91%
src/brat/core/secrets.py          59      4    93%
src/brat/core/semantics.py       392     56    82%
src/brat/core/uuids.py            76      3    94%
src/brat/hw/__init__.py            6      0   100%
src/brat/hw/adapters.py          103     82    15%
src/brat/hw/doctor.py            129     91    24%
src/brat/hw/mgmt.py              104     21    77%
src/brat/hw/setup.py              92     47    44%
src/brat/hw/tiers.py             148     20    86%
src/brat/model/__init__.py         7      0   100%
src/brat/model/adapter.py         40      0   100%
src/brat/model/address.py         45      2    92%
src/brat/model/device.py          59      0    99%
src/brat/model/envelope.py        67      4    93%
src/brat/model/finding.py         60      7    83%
src/brat/model/gatt.py            99      0    97%
----------------------------------------------------------------
TOTAL                           4533   1040    73%
```

**Coverage blockers:**
- hw/adapters.py (15%): Requires D-Bus and sysfs mocking
- hw/doctor.py (24%): Requires D-Bus mocking
- core/consent.py (19%): Requires interactive input mocking
- core/config.py (33%): Requires file I/O mocking
- core/report.py (20%): Requires specific scenario mocking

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

### §7.2 Problem Code Mapping (cli/registry.py)
```python
CODE_MAP = {
    "adapter": "NO_ADAPTER",
    "bluetoothd": "BLUETOOTHD_DOWN",
    "rfkill": "ADAPTER_BLOCKED",
    "adapter-address": "ZERO_PUBLIC_ADDRESS",
    "bless": "BLESS_UNAVAILABLE",
}

# Skip "privileges" - not being root is not a problem
if c.name == "privileges":
    continue
# Skip duplicate adapter when bluetoothd is down
if code == "NO_ADAPTER" and "BLUETOOTHD_DOWN" in seen_codes:
    continue
```

### Command Protocol + Registry (commands/base.py)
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

### RadioBackend + Capability (backends/base.py)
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
| DEV-001 | Random static address | SHA-256 deterministic from stable_id | Same adapter gets same address across runs | `--address` CLI, `[adapters.<alias>].address` config |
| DEV-002 | max_adv_sets from HCI | Returns None with source noted | Requires detaching from BlueZ | None |
| DEV-003 | adv_set_random_addr | Returns None with source noted | Requires HCI commands scan | None |
| DEV-004 | Coverage ≥85% | At 73% | hw/adapters.py and hw/doctor.py require D-Bus mocking infrastructure | Add mocked D-Bus fixtures |

---

## 7. USER HARDWARE CHECKLIST

```bash
lsusb
uv run brat adapter list
uv run brat doctor
uv run brat adapter setup <dongle-stable-id>
uv run brat adapter setup <dongle-stable-id>
uv run brat doctor
```

---

## 8. RELAY CHECK SOURCES

| Check | Source | Returns None When |
|-------|--------|-------------------|
| le_multi_role | adapter.roles (CENTRAL + PERIPHERAL) from D-Bus Adapter1.Roles or btmgmt info | Never |
| ext_adv | LE features from D-Bus LEAdvertisingManager1.SupportedFeatures | No features available |
| max_adv_sets | D-Bus LEAdvertisingManager1.SupportedInstances | BlueZ not running or adapter lacks interface |
| adv_set_random_addr | HCI supported commands | Requires detaching from BlueZ |

---

## 9. VOICE RULES

Per SPEC-00 §11:
1. **Deterministic**: One fixed line per situation, no random.choice
2. **Fact + Fix**: Every attitude line followed by plain fact AND fix
3. **Error format**: `error[CODE]: what failed`
4. **Plain mode**: `--plain` flag, `NO_COLOR`, `BRAT_PLAIN`, or non-TTY suppresses all attitude
5. **Accent color**: Cyan (#00ffff)
