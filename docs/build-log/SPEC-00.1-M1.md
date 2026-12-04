# SPEC-00.1 M1: Contract and Plumbing

## What this milestone added

M1 completes the foundational "contract and plumbing" layer with full test coverage. The key deliverables are: (1) `brat schema <command>` to output JSON Schema for `Envelope[ResultModel]` of any registered command, plus `--models` for data model schemas; (2) all global options from §5.3 wired and tested; (3) stdout/stderr discipline verified; (4) exit codes 0-7,130 mapped centrally from `BratError` subclasses; (5) session recording and replay infrastructure tested; (6) safety gate with MODIFY action enforcement; (7) evidence store with `brat runs list` and `brat runs show`; (8) Ctrl-C handling for exit 130. Import contracts enforce layering: model/ imports nothing, commands/ forbids typer/rich/bleak, core/ forbids typer/rich/bleak. Strict typing enabled for new modules; Protocol compliance verified by mypy.

## How the pieces connect

```
CLI (app.py)
  ├── Global options → State (--format, --adapter, --backend, etc.)
  ├── Output (stdout/stderr) → data to stdout, errors to stderr
  ├── Error handler → BratError.exit_code → sys.exit()
  └── Commands → Registry → Command.run() → CommandOutcome → Envelope

Schema command flow:
  brat schema <cmd> → get_command_schema(cmd)
                    → Envelope[cmd.result_model].model_json_schema()

Safety gate flow:
  Command.run() → ctx.check_safety(level, target)
                → SafetyGate.check() → raises SafetyError(exit=6)

Evidence store flow:
  create_context(store=True) → EvidenceStore
                             → saves envelope.json, log.txt
  brat runs list → RunLister.list_runs() → RunInfo[]
```

## Key code to read

1. **src/brat/commands/schema.py:84-94** - `get_command_schema()` creates `Envelope[result_model]` and calls `model_json_schema()`. Shows how to generate typed envelope schemas dynamically.

2. **src/brat/cli/app.py:63-74** - Format auto-detection: `_detect_format()` returns TEXT on TTY, JSON otherwise; `_is_plain_requested()` checks NO_COLOR and BRAT_PLAIN.

3. **src/brat/core/errors.py:16-28** - `ExitCode` enum defines all exit codes; each `BratError` subclass sets its default.

4. **src/brat/cli/app.py:244-249** - `handle_error()` is the centralized error handler: `state.output.error()` → `sys.exit(err.exit_code)`.

5. **src/brat/core/safety.py:161-190** - `SafetyGate.check()`: OBSERVE/CONFIGURE pass, INTERACT passes, MODIFY requires allow_modify + scope.

6. **src/brat/core/evidence.py:155-234** - `RunLister` and module-level `list_runs()`, `get_run()` for the `brat runs` commands.

## Try it yourself

```bash
# List available schemas
./venv/bin/python -m brat schema
# Commands: adapter.list, adapter.show, schema
# Models: AdapterInfo, AdvRecord, ...

# Get command envelope schema
./venv/bin/python -m brat schema adapter.list | head -10
# {"$defs": {...}, "properties": {"schema": ..., "data": ...}}

# Get model schema
./venv/bin/python -m brat schema --models AdvRecord | head -10
# {"$defs": {...}, "properties": {"address": ...}}

# Unknown command → exit 2
./venv/bin/python -m brat schema not.a.command; echo "Exit: $?"
# error: Unknown command: not.a.command
# Exit: 2

# List runs (empty if first time)
./venv/bin/python -m brat runs list
# No runs found
```

## New concepts

- **Envelope[T] JSON Schema** - Pydantic generics let you create `Envelope[SomeResult]` at runtime and call `model_json_schema()` to get a typed schema where the `data` field matches `SomeResult`'s structure.

- **Exit code 130** - Standard Unix convention for SIGINT: 128 + signal_number. Ctrl-C is SIGINT (2), so 128+2=130.

- **NO_COLOR** - A cross-tool convention (no-color.org): when NO_COLOR is set (any value), disable ANSI colors. BRAT_PLAIN is BRAT-specific.

- **RunInfo** - Pydantic model summarizing a past run: run_id, path, command, status, started_at. Returned by `brat runs list/show`.

## Decisions you made

1. **Schema by command vs schema by model** - Used `brat schema <cmd>` for Envelope[ResultModel] (the useful one) and `--models` for raw data models. Commands are the primary use case.

2. **Exit code 2 for unknown schema** - UsageError maps to exit 2. This matches SPEC-00 §5.5 for "bad flags/args".

3. **BratError.with_hint() returns BratError** - The existing `with_hint()` creates a new BratError, not the original subclass. Exit code is preserved via the field.

## What's fragile

1. **Generic Envelope instantiation** - `Envelope[result_model]` works but loses strict type checking at the creation site. A type: ignore might be needed in strict mode.

2. **RunInfo datetime parsing** - `datetime.fromisoformat()` can fail on malformed dates in old envelope.json files. Currently caught by bare except.

3. **NO_COLOR check timing** - `_is_plain_requested()` reads env vars at callback time. If a wrapper sets NO_COLOR after import, it may be missed.
