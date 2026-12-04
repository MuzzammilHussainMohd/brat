# SPEC-00-Foundation Implementation Report

## Status: Phase 1 Complete

This document summarizes the implementation of SPEC-00-Foundation for BRAT v0.5.0.

## Implemented Components

### 1. Package Layout (§3)

Created the new layered package structure:

```
src/brat/
├── __init__.py          # Version 0.5.0.dev0
├── cli/                 # CLI layer (Typer + Rich)
│   ├── __init__.py
│   ├── app.py           # Typer app, global flags
│   ├── banner.py        # Banner, bratty voice
│   └── output.py        # Rich console, format selection
├── commands/            # Command implementations
│   ├── __init__.py
│   ├── base.py          # @command decorator, Command protocol
│   ├── adapter.py       # adapter list/show commands
│   └── legacy/          # Legacy command shims
│       ├── __init__.py
│       └── scan_shim.py
├── core/                # Core infrastructure
│   ├── __init__.py
│   ├── config.py        # TOML configuration
│   ├── context.py       # RunContext
│   ├── errors.py        # Error hierarchy, exit codes
│   ├── evidence.py      # Evidence store, session recording
│   └── safety.py        # Action levels, scope, audit log
├── model/               # Pydantic data models
│   ├── __init__.py
│   ├── address.py       # BdAddr, AddressType
│   ├── adapter.py       # AdapterInfo, AdapterRole
│   ├── device.py        # AdvRecord, Device
│   ├── envelope.py      # Envelope[T], ToolInfo
│   ├── finding.py       # Severity, Confidence, Finding
│   └── gatt.py          # Service, Characteristic, CharProps
├── backends/            # Radio backends
│   ├── __init__.py
│   ├── base.py          # RadioBackend Protocol, Capability
│   ├── bluez.py         # BlueZ via bleak
│   ├── replay.py        # Session replay
│   └── virtual.py       # Bumble virtual controller
└── hw/                  # Hardware abstraction
    ├── __init__.py
    ├── adapters.py      # Adapter discovery, stable IDs
    └── doctor.py        # Diagnostics
```

### 2. Pydantic Models (§4.1)

All models use `ConfigDict(frozen=True, extra="forbid")`:

- **address.py**: `BdAddr`, `AddressType` (PUBLIC, RANDOM_STATIC, RANDOM_RPA, RANDOM_NRPA, UNKNOWN)
- **adapter.py**: `AdapterInfo` with stable_id (`usb:<VID>:<PID>:<serial>` or `usb-path:<sysfs>`)
- **device.py**: `AdvRecord`, `Device` for scan results
- **gatt.py**: `Service`, `Characteristic`, `Descriptor`, `CharProps` flags
- **finding.py**: `Severity`, `Confidence`, `Evidence`, `Finding`
- **envelope.py**: `Envelope[T]` with generic data, `ToolInfo`, `Status`

### 3. Error Codes (§5.5)

Implemented in `core/errors.py`:

| Exit Code | Category | Error Classes |
|-----------|----------|---------------|
| 0 | OK | - |
| 1 | INTERNAL | Bug/unexpected |
| 2 | USAGE | Bad flags/args |
| 3 | ADAPTER | Hardware problems |
| 4 | PERMISSION | D-Bus, capabilities |
| 5 | TARGET | Device not found, timeout |
| 6 | SAFETY | Gate refused action |
| 7 | PARTIAL | Some work succeeded |
| 130 | INTERRUPTED | Ctrl-C |

### 4. Safety Model (§5.6)

Implemented in `core/safety.py`:

| Level | Actions | Gate |
|-------|---------|------|
| OBSERVE | scan, doctor, adapter list | None |
| CONFIGURE | adapter setup | Logged |
| INTERACT | enum, posture | Default allowed |
| MODIFY | impersonate, inject, drive | `--allow-modify` + scope |

**Scope** supports:
- `addresses = ["AA:BB:CC:DD:EE:FF", "11:22:33:*"]`
- `names = ["MyDevice-*"]`
- `profiles = ["glucosense"]`

**Audit log**: `~/.local/state/brat/audit.jsonl` (cannot be disabled)

### 5. Configuration (§5.7)

TOML config at `$XDG_CONFIG_HOME/brat/config.toml`:

```toml
[adapters.my-sniffer]
stable_id = "usb:1234:5678:ABC123"
role = "peripheral"

[scope]
addresses = ["AA:BB:CC:DD:EE:FF"]
names = ["TestDevice-*"]
profiles = ["my_profile"]

[output]
default_format = "text"
plain = false

[llm]
provider = "anthropic"
model = "claude-sonnet-4-20250514"
```

Precedence: CLI flag > env var (BRAT_*) > config file > default

### 6. Radio Backends (§6)

Three backends implemented:

| Backend | Use Case | Capabilities |
|---------|----------|--------------|
| BlueZ | Real hardware | SCAN_ACTIVE, SCAN_PASSIVE, CONNECT, GATT_CLIENT, RECORD |
| Replay | Testing | REPLAY, SCAN_PASSIVE, CONNECT, GATT_CLIENT |
| Virtual | CI/dev | SCAN_ACTIVE, SCAN_PASSIVE, CONNECT, GATT_CLIENT, ADVERTISE, GATT_SERVER |

### 7. CLI Layer (§4)

Typer-based CLI with:

- Global flags: `--format`, `--plain`, `--adapter`, `--backend`, `--allow-modify`, `--dry-run`
- Commands: `adapter list`, `adapter show`, `scan` (shim)
- Output formats: text (Rich), json, jsonl
- Bratty voice in human output only

### 8. Command Architecture (§5)

`@command` decorator provides:
- Envelope wrapping with run_id, timestamps
- Safety level checking
- Error handling
- Audit logging

### 9. Evidence Store (§5.4)

Run directories at `~/.local/share/brat/runs/<YYYYMMDD>/<run_id>/`:

- `envelope.json`: Command result
- `session.jsonl`: Recorded session
- `log.txt`: Debug log
- `<artifacts>`: Command-specific files

## pyproject.toml Updates

- Python ≥3.11
- Build backend: hatchling
- Dependencies: typer, rich, pydantic, bumble, bleak, python-ulid, tomli-w
- Entry point: `brat = "brat.cli.app:cli"`
- Ruff + mypy configuration
- import-linter contracts for layer enforcement

## Open Questions

1. **Legacy command migration**: The existing commands (scan, enum, posture, etc.) use the old argparse/Console/Report pattern. Full migration will require updating each command to use `@command` decorator and return `Envelope[T]`.

2. **Tests**: Unit tests for new components are deferred to the next phase.

3. **Documentation**: User documentation and architecture guide are deferred.

## Verification

All new modules import successfully:
```python
from src.brat.model import BdAddr, AddressType, AdapterInfo, Device, Service, Envelope, Finding
from src.brat.core import BratConfig, RunContext, ActionLevel, SafetyGate, EvidenceStore, BratError
from src.brat.backends import Capability, RadioBackend, create_backend
from src.brat.hw import discover_adapters, run_diagnostics
from src.brat.cli import app, Output, OutputFormat
from src.brat.commands import command, run_async
```

CLI help works:
```
$ python -c "from src.brat.cli.app import app; from src.brat import commands; app(['--help'])"
```

## Next Steps

1. Write unit tests for new components (task #11)
2. Complete legacy command migration
3. Write user documentation (task #12)
4. Implement remaining commands (config, runs, etc.)
