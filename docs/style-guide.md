# BRAT Style Guide

## Code Style

### Python

- **Target**: Python 3.11+
- **Formatter**: ruff format
- **Linter**: ruff check
- **Type checker**: mypy --strict

### Imports

```python
from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import TYPE_CHECKING

from pydantic import BaseModel

from ..core import BratConfig
from ..model.adapter import AdapterInfo

if TYPE_CHECKING:
    from ..backends.base import RadioBackend
```

Order: stdlib → third-party → local (relative).

### Naming

| Type | Style | Example |
|------|-------|---------|
| Classes | PascalCase | `AdapterInfo` |
| Functions | snake_case | `discover_adapters` |
| Constants | UPPER_SNAKE | `TIER_1_COMMANDS` |
| Private | _underscore | `_validate_input` |
| Protocols | PascalCase | `Command`, `RadioBackend` |

### Type Hints

Always use type hints. Use `Annotated` for Pydantic fields:

```python
class AdapterInfo(BaseModel):
    index: Annotated[str, Field(description="HCI index")]
    stable_id: Annotated[str, Field(description="Persistent identifier")]
```

### Docstrings

Minimal docstrings. Code should be self-documenting:

```python
def discover_adapters() -> list[AdapterInfo]:
    """Discover all BLE adapters on the system."""
```

No docstrings for private functions unless complex.

## CLI Style

### Commands

- **Names**: kebab-case (`adapter-list` via `adapter list`)
- **Arguments**: UPPER_CASE in help (`ADDRESS`, `TIMEOUT`)
- **Options**: --long-name, -s (short)

### Output

#### Text Mode (TTY)

- Rich formatting with colors
- Spinners for long operations
- Tables for structured data
- Attitude lines (banner, quips)

#### Plain Mode (--plain, NO_COLOR)

- No colors, no spinners
- No banner, no attitude
- Raw text suitable for grep/pipes

#### JSON Mode (--format json)

- Single JSON object to stdout
- Errors to stderr as JSON
- No human-readable decorations

## Colors

Theme colors (from `cli/voice.py`):

| Use | Color | Rich Tag |
|-----|-------|----------|
| Accent | Cyan | `[cyan]` |
| Voice | Magenta | `[magenta]` |
| Success | Green | `[green]` |
| Warning | Yellow | `[yellow]` |
| Error | Red | `[red]` |
| Dim | Dim | `[dim]` |

## Security

### Subprocess

Never use `shell=True`. Always validate arguments:

```python
cmd = ["btmgmt", "--index", index, "info"]
subprocess.run(cmd, shell=False, capture_output=True)
```

### Permissions

Never run sudo. On permission failure, exit 4 with the exact command:

```python
raise PermissionError(
    code="PERMISSION_DENIED",
    message=f"Permission denied: {shlex.join(cmd)}",
    hint=f"Run with elevated privileges: sudo {shlex.join(cmd)}"
)
```

### Input Validation

Validate all external input. Use Pydantic models:

```python
class ScanRequest(BaseModel):
    timeout: float = Field(ge=1.0, le=300.0, default=8.0)
    address: str | None = Field(pattern=r"^([0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}$")
```

## Testing

### Test Structure

```
tests/
├── unit/           # Fast, no hardware
├── integration/    # May need mocks
└── conftest.py     # Shared fixtures
```

### Naming

```python
def test_discover_adapters_returns_list():
    ...

def test_scan_timeout_raises_on_invalid():
    ...
```

### Coverage

Target ≥85% on:
- core/
- model/
- backends/replay.py
- backends/virtual.py
- hw/

## Git

### Commits

Imperative mood, 72 chars max first line:

```
Add adapter setup command with static address

Implements btmgmt static-addr for Zephyr dongles. Addresses are
deterministic from stable_id using SHA-256.
```

### Branches

- `main`: Release-ready
- `foundation`: SPEC-00 development
- `feature/*`: Feature branches

## Error Handling

### Error Hierarchy

```
BratError
├── UsageError (exit 2)
├── AdapterError (exit 3)
├── PermissionError (exit 4)
├── TargetError (exit 5)
└── SafetyError (exit 6)
```

### Error Messages

Include a hint when actionable:

```python
raise UsageError(
    code="INVALID_FORMAT",
    message=f"Invalid format: {fmt}",
    hint="Valid formats: text, json, jsonl"
)
```
