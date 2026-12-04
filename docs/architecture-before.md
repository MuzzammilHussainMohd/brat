# BRAT Architecture Before Refactor

This document captures the existing BRAT codebase structure before the SPEC-00 refactor.
Created as the first step of the foundation spec, per §13.

## Package Layout

```
src/brat/
├── __init__.py          # Version only (__version__ = "0.1.0")
├── __main__.py          # `python -m brat` → cli.main()
├── cli.py               # Monolithic CLI: argparse, dispatch, all in one file (540 lines)
├── commands/            # One module per command
│   ├── __init__.py      # Empty docstring only
│   ├── clone.py         # Device → profile YAML (564 lines)
│   ├── doctor.py        # Environment/adapter checks (649 lines)
│   ├── drive.py         # Send protocol commands to device (757 lines)
│   ├── enumerate.py     # GATT tree walk (241 lines)
│   ├── impersonate.py   # Rogue peripheral (337 lines)
│   ├── inject.py        # Rogue peripheral + data injection (313 lines)
│   ├── learn.py         # ML-assisted protocol learning CLI (243 lines)
│   ├── posture.py       # Security posture assessment (1,331 lines - largest)
│   ├── profiles.py      # Profile management (list, show, validate) (158 lines)
│   ├── protocol.py      # Protocol decode/infer CLI (369 lines)
│   ├── scan.py          # BLE scanning (305 lines)
│   └── score.py         # Ground-truth scoring (84 lines)
├── core/                # Shared utilities
│   ├── __init__.py      # Empty docstring
│   ├── ble.py           # Central-side BLE helpers (bleak wrapper) (422 lines)
│   ├── checksum.py      # CRC algorithms (152 lines) ★ KEEP
│   ├── consent.py       # First-run gate + --confirm requirement (130 lines)
│   ├── console.py       # Terminal output (ANSI colors, tables) (198 lines)
│   ├── findings.py      # Finding/Severity/Confidence models (164 lines)
│   ├── infer.py         # Frame layout inference from captures (313 lines)
│   ├── peripheral.py    # Peripheral-side BLE (bless wrapper) (1,423 lines - largest)
│   ├── profile.py       # YAML profile loading/validation (589 lines)
│   ├── protocol.py      # Frame codec (parse/build) (764 lines) ★ KEEP
│   ├── report.py        # Report envelope + renderers (205 lines)
│   ├── secrets.py       # Credential detection in characteristic values (135 lines)
│   ├── semantics.py     # Schema v2: message meanings, clinical tags (653 lines) ★ KEEP
│   └── uuids.py         # UUID normalization, SIG lookup (510 lines)
├── learn/               # ML-assisted protocol learning ★ KEEP AS-IS
│   ├── __init__.py
│   ├── emit.py          # Profile generation from inferences
│   ├── hypothesis.py    # LLM prompting for protocol inference
│   ├── pipeline.py      # Learn loop orchestration
│   ├── runs.py          # Run directory management
│   ├── score.py         # Ground-truth scoring
│   ├── synth.py         # Synthetic traffic generation
│   ├── trace.py         # Captured frame format
│   ├── verify.py        # Hypothesis verification
│   ├── evidence/        # APK analysis
│   │   ├── analyze.py   # Bytecode analysis
│   │   ├── bundle.py    # Evidence bundling
│   │   ├── inventory.py # APK inventory
│   │   ├── score.py     # Evidence scoring
│   │   └── toolchain.py # jadx/androguard detection
│   └── llm/             # LLM backends
│       ├── anthropic_backend.py
│       ├── client.py    # Provider-neutral client
│       ├── file_exchange.py
│       └── openai_compat.py
└── profiles/            # Shipped example profiles ★ KEEP
    ├── example_nus_device.yaml
    ├── example_wearable.yaml
    └── glucosense.yaml
```

## Module Relationships

### Entry Point Flow

```
cli.py::main()
  ├── build_parser() → argparse.ArgumentParser
  ├── args = parser.parse_args()
  ├── Console() → core/console.py
  ├── first_run_gate() → core/consent.py (for transmitting commands)
  ├── importlib.import_module(f".commands.{name}") → dynamic import
  ├── asyncio.run(module.execute(args, console)) → command-specific
  └── emit(report, format, console) → core/report.py
```

### Command Pattern (Current)

Each command exports:
- `async def execute(args, console) -> Report` - main logic
- `def render(report, console) -> None` - optional text renderer

Commands receive raw `argparse.Namespace` and return a `Report` dataclass.
No formal interface; pattern is implicit.

### Core Dependencies

```
cli.py
  └── imports: core/{console, consent, findings, profile, protocol, report}

commands/*
  └── imports: core/*, sometimes learn/*

core/ble.py (central-side)
  └── imports: bleak, core/uuids

core/peripheral.py (peripheral-side)
  └── imports: bless (optional), core/{protocol, profile, uuids}

core/protocol.py
  └── imports: core/checksum only (self-contained)

core/profile.py
  └── imports: core/{protocol, semantics, uuids}

learn/*
  └── imports: core/{profile, protocol, semantics}
```

## Key Classes and Data Structures

### Report System (`core/report.py`)

```python
@dataclass
class Report:
    command: str
    target: str | None
    started: str                    # ISO timestamp
    data: dict[str, Any]           # Command-specific payload
    findings: FindingSet
    notes: list[str]

    def to_dict() -> dict          # Canonical JSON shape
```

### Findings (`core/findings.py`)

```python
class Severity(Enum):              # INFO, LOW, MEDIUM, HIGH, CRITICAL
class Confidence(Enum):            # CONFIRMED, INFERRED

@dataclass
class Finding:
    check: str                     # e.g. "link.no-encryption"
    title: str
    severity: Severity
    confidence: Confidence
    target: str | None
    evidence: dict[str, Any]
    remediation: str
    references: list[str]

class FindingSet:                  # Collection with sorting, filtering
```

### BLE Central (`core/ble.py`)

```python
class GattResult(Enum):            # SUCCESS, AUTH_REQUIRED, ENCRYPTION_REQUIRED, etc.
class AddressType(Enum):           # PUBLIC, RANDOM_STATIC, RPA, NRPA, UNKNOWN

@dataclass
class ScanResult:                  # One scanned device
@dataclass
class ServiceInfo:                 # GATT service
@dataclass
class CharacteristicInfo:          # GATT characteristic

async def scan() -> list[ScanResult]
async def enumerate_gatt(client) -> list[ServiceInfo]
```

### Protocol Engine (`core/protocol.py`)

```python
@dataclass
class FieldSpec:                   # One frame field definition
@dataclass
class Frame:                       # Decoded frame with values

class FrameCodec:                  # Parse/build frames from field list
class ProtocolEngine:              # Full protocol: codec + rules
    def decode(data) -> Frame
    def responses_for(frame) -> list[(delay, bytes, label)]
```

### Profile System (`core/profile.py`)

```python
@dataclass
class Profile:
    slug: str
    name: str
    match: MatchSpec               # Device recognition
    advertising: AdvertisingSpec   # What to broadcast
    services: list[ServiceSpec]    # GATT tree
    security: SecuritySpec         # Expected posture
    protocol_config: dict | None   # Protocol definition

    @property
    def protocol() -> ProtocolEngine  # Lazy built
```

### Peripheral (`core/peripheral.py`)

```python
class BratPeripheral:
    async def serve(profile, engine, blobs, callbacks) -> None
    # Wraps bless, handles advertisement + GATT server + protocol responses
```

## Output Formats

Three formats via `--output`:
- `text` - Human-readable, styled with ANSI
- `json` - Full Report.to_dict() 
- `jsonl` - Header line + one line per finding

JSON is canonical; text is a view over it.

## Safety Mechanisms

1. **First-run gate** (`core/consent.py`):
   - One-time acknowledgement stored in `~/.config/brat/acknowledged`
   - Required before any transmitting command

2. **Per-command --confirm**:
   - `impersonate`, `inject`, `drive` require explicit `--confirm`
   - Without it, commands describe what they would do (dry-run behavior)

## Configuration

No config file currently. Everything via CLI args or environment:
- `BRAT_PROFILE_PATH` - Profile search paths
- `NO_COLOR` - Disable colors
- LLM config in `learn/` uses YAML files

## Tests Structure

```
tests/
├── fakes/               # Mock D-Bus for peripheral tests
├── fixtures/            # Test data (profiles, APKs, ground truth)
├── test_*.py            # One file per module/command
```

~24 test files, mostly unit tests. Some require real bless/D-Bus.

## Things I Cannot Explain (Flagged for Clarification)

1. **Why `core/infer.py` exists separately from `learn/`?**
   - Appears to be older frame inference, before the ML pipeline
   - Used by `brat protocol infer` command
   - May be redundant with `learn/hypothesis.py`

2. **Why `core/secrets.py` credential detection?**
   - Scans characteristic values for JWT, API keys, etc.
   - Used by `posture.py` but not prominently documented
   - Useful feature but feels disconnected

3. **The `core/peripheral.py` complexity (1,423 lines)**
   - Largest core module by far
   - Wraps bless with extensive workarounds
   - Many edge cases for BlueZ/bless quirks
   - Decision P-1 (bless vs Bumble) may simplify this

4. **Score command vs learn/score.py**
   - `commands/score.py` is 84 lines, calls `learn/score.py`
   - Duplication of naming could confuse

## Total Line Counts

- `cli.py`: 540
- `commands/`: 4,924
- `core/`: 5,154
- `learn/`: 4,602
- **Total**: ~15,220 lines

## Files to Keep Unchanged (per spec)

- `core/protocol.py` - Frame codec, well-tested
- `core/checksum.py` - CRC algorithms, verified against specs
- `core/semantics.py` - Schema v2, research-critical
- `learn/` - Entire package, only import paths change
- `profiles/` - Example YAML files

## Files to Delete (become dead)

- `cli.py` - Replaced by `cli/app.py` (Typer)
- `core/console.py` - Replaced by Rich
- `core/report.py` - Replaced by `model/envelope.py`
- Most of `core/findings.py` - Migrated to `model/finding.py`
- `core/consent.py` - Reworked into `core/safety.py`

## Notes for Implementation

1. The current CLI is tightly coupled to argparse - Typer migration will touch every command's argument handling

2. `core/peripheral.py` has battle-tested workarounds for bless quirks - preserve this knowledge even if bless is eventually replaced

3. The `learn/` package is self-contained and should migrate cleanly

4. Profile search paths will need to respect new XDG conventions

5. The first-run consent text should become the responsible-use notice in the new safety model
