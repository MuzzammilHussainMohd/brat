# BRAT Architecture

## Overview

BRAT v0.5+ uses a layered architecture with strict import rules:

```
cli/  →  commands/  →  core/backends/hw/model/
```

- **cli/**: Typer + Rich CLI layer. Builds commands from registry.
- **commands/**: Command logic. MUST NOT import typer, rich, or bleak.
- **core/**: Configuration, context, safety, evidence, errors.
- **model/**: Pydantic v2 data models. Imports nothing from BRAT.
- **backends/**: RadioBackend implementations (BlueZ, Replay, Virtual).
- **hw/**: Adapter discovery, stable IDs, diagnostics.

## Package Layout

```
src/brat/
├── __init__.py            # __version__ only
├── __main__.py            # python -m brat
├── api.py                 # Programmatic API
├── cli/
│   ├── app.py             # Typer app, global options
│   ├── output.py          # Rich console, format selection
│   └── banner.py          # Banner and bratty voice
├── commands/
│   ├── base.py            # Command Protocol, registry
│   ├── adapter.py         # adapter.list, adapter.show
│   └── legacy/            # Shimmed existing commands
├── model/
│   ├── address.py         # BdAddr, AddressType
│   ├── adapter.py         # AdapterInfo
│   ├── device.py          # AdvRecord, Device
│   ├── gatt.py            # Service, Characteristic
│   ├── finding.py         # Finding, Severity, Confidence
│   └── envelope.py        # Envelope[T] result wrapper
├── core/
│   ├── config.py          # TOML configuration
│   ├── context.py         # RunContext
│   ├── safety.py          # Action levels, scope, audit
│   ├── evidence.py        # Run directory store
│   └── errors.py          # BratError hierarchy
├── backends/
│   ├── base.py            # RadioBackend Protocol
│   ├── bluez.py           # BlueZ via bleak
│   ├── replay.py          # Session replay
│   └── virtual.py         # Bumble virtual controller
├── hw/
│   ├── adapters.py        # Discovery, stable IDs
│   └── doctor.py          # Diagnostics
├── learn/                 # Protocol inference (unchanged)
└── profiles/              # Shipped YAML profiles
```

## Command Architecture

Commands follow a Protocol pattern:

```python
class Command(Protocol[Req, Res]):
    name: str
    summary: str
    level: ActionLevel
    request_model: type[Req]
    result_model: type[Res]

    async def run(self, req: Req, ctx: RunContext) -> CommandOutcome[Res]: ...
```

Commands return `CommandOutcome`, the framework wraps it into `Envelope`.

## Safety Model

Four action levels:

| Level | Examples | Gate |
|-------|----------|------|
| OBSERVE | doctor, scan | None |
| CONFIGURE | adapter setup | Logged |
| INTERACT | enum, posture | Allowed by default |
| MODIFY | impersonate, inject | `--allow-modify` + scope |

## Backends

Three radio backends:

| Backend | Use Case |
|---------|----------|
| BlueZ | Real hardware via bleak |
| Replay | Recorded session playback |
| Virtual | Bumble for testing |

**Note:** Legacy commands (scan, enum, posture, clone, impersonate, inject, drive)
bypass RadioBackend and use bleak directly. The `--backend virtual` flag works
only for rebuilt commands (adapter.*). Legacy commands will be rebuilt on
RadioBackend in SPEC-01+.

## Running Commands

CLI:
```bash
brat adapter list
brat --format json adapter list
```

Python API:
```python
from brat.api import run
from brat.commands.base import EmptyRequest
from brat.core import create_context

ctx = create_context()
envelope = await run("adapter.list", EmptyRequest(), ctx)
```
