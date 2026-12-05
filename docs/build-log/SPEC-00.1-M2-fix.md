# SPEC-00.1 M2-fix: Registry Commands and Test Restoration

## What this milestone added

M2-fix restores the test count and implements proper registry-based commands for all legacy commands. Each legacy command is now a Command class in `src/brat/commands/legacy/` with Pydantic request/result models, registered in the registry, and callable via `brat.api.run()`. The CLI wires these commands through the registry. The learn extra now includes all required dependencies (anthropic, jsonschema, androguard).

## How the pieces connect

```
brat.api.run("doctor", EmptyRequest(), ctx)
         ↓
commands/base.py: get_command("doctor")
         ↓
commands/legacy/doctor.py: DoctorCommand.run()
         ↓
calls commands/doctor.execute(args, console)
         ↓
returns CommandOutcome[DoctorResult]
         ↓
api.py wraps in Envelope[DoctorResult]

CLI flow:
brat doctor → cli/legacy.py:doctor_cmd()
           → brat.api.run("doctor", ...)
           → Envelope → output
```

## Key code to read

1. **src/brat/commands/legacy/doctor.py:33-54** - Example Command wrapper pattern. Creates Namespace from request, calls execute(), converts Report to CommandOutcome.

2. **src/brat/commands/legacy/__init__.py:13-37** - Imports all command modules to trigger registration. Lists LEGACY_COMMANDS.

3. **src/brat/api.py:21-23** - `list_commands()` returns all registered command names.

4. **src/brat/cli/legacy.py:24-35** - Typer command that calls through registry: `api.run("doctor", EmptyRequest(), ctx)`.

5. **tests/legacy/test_registry.py:12-42** - Tests that all legacy commands are in the registry.

6. **pyproject.toml:42-46** - Learn extra now includes androguard.

## Try it yourself

```bash
# List all registered commands
uv run python -c "import brat.api as a; print(a.list_commands())"
# ['adapter.list', 'adapter.show', 'clone', 'doctor', 'drive', 'enum', ...]

# Run command via API
uv run python -c "
import asyncio
import brat.api as api
from brat.commands.base import EmptyRequest
from brat.core.context import RunContext

ctx = RunContext()
env = asyncio.run(api.run('profiles.list', EmptyRequest(), ctx))
print(f'Found {env.data.count} profiles')
"

# Run via CLI
uv run brat doctor

# Run tests
uv run pytest tests/legacy/ -v
```

## New concepts

- **Command wrapper pattern** - Legacy commands that use `execute(args, console)` are wrapped in Command classes that create a Namespace, call execute(), and convert the Report to CommandOutcome.

- **Registry-based CLI** - Typer commands call `brat.api.run()` to execute commands through the registry, ensuring consistent behavior between CLI and programmatic access.

## Decisions you made

1. **Commands in commands/legacy/** - Each legacy command gets its own module with Request/Result models and a Command class. The __init__.py imports all modules to trigger registration.

2. **Keep _legacy_cli.py** - The old argparse CLI is preserved for backward compatibility with existing tests that import `build_parser` and `main`.

3. **CLI wires through registry** - `cli/legacy.py` creates Typer commands that call `brat.api.run()`, not the execute() functions directly. This ensures commands always go through the registry.

4. **Learn extra includes androguard** - Merged the evidence extra into learn since `learn.evidence` needs androguard.

## What's fragile

1. **Namespace simulation** - The Command wrappers create Namespace objects to match what argparse produced. If a command accesses an unexpected attribute, it fails.

2. **Report to CommandOutcome conversion** - The wrappers assume report.data has certain keys. If the underlying command changes its output structure, the wrapper breaks.

3. **CLI coverage** - Only doctor, scan, and profiles are wired in cli/legacy.py. Other commands (posture, clone, etc.) are still accessible via _legacy_cli.py.
