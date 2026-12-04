# SPEC-00.1 M1: Contract and Plumbing

## What this milestone added

M1 completes the foundational "contract and plumbing" layer of BRAT's new architecture. The headline deliverable is the `brat schema` command, which exposes JSON schemas for all Pydantic models - enabling tooling integration and documentation generation. Beyond the schema command, M1 verified that all the plumbing pieces from SPEC-00 are correctly wired: stdout/stderr separation (data to stdout, errors/warnings to stderr), consistent exit codes (0 success, 1 error, 130 for Ctrl-C), session recording via the SessionRecorder Protocol, the ReplayBackend for hardware-free testing, the SafetyGate for action-level enforcement, and the EvidenceStore for run artifacts. The import contracts are enforced: model/ imports nothing from brat, commands/ cannot import typer/rich/bleak directly, and core/ cannot import typer/rich. These contracts ensure the layered architecture stays clean as the codebase grows.

## How the pieces connect

```
CLI (app.py) ─┬─> Output (output.py) ─> stdout/stderr
              │
              └─> Command (commands/schema.py)
                       │
                       └─> Model schemas (model/*.py)
                              └─> Pydantic model_json_schema()

Command execution flow:
app.py ─> create_context() ─> RunContext
                                 ├── config (BratConfig)
                                 ├── backend_factory ─> RadioBackend
                                 ├── evidence (EvidenceStore)
                                 └── safety (SafetyGate)

Backend recording:
BlueZBackend(recorder) ─> SessionRecorder.record_*()
ReplayBackend(path) ─> reads JSONL ─> replays events
```

## Key code to read

1. **src/brat/commands/schema.py:63-75** - `get_schema()` function that maps type names to Pydantic models and calls `model_json_schema()`. Shows how to expose internal types for tooling without coupling to implementation.

2. **src/brat/cli/output.py:43-52** - stdout/stderr console setup. The `_console` goes to stdout for data, `_err_console` goes to stderr for errors/warnings. This separation is critical for shell pipelines.

3. **src/brat/cli/app.py:420-423** - Error handling and exit codes. BratError → `handle_error()`, KeyboardInterrupt → exit 130. Consistent exit codes let shell scripts check success.

4. **src/brat/backends/base.py:222-273** - SessionRecorder Protocol defines the recording contract. Any recorder implementation can plug in without changing backend code.

5. **src/brat/core/context.py:133-144** - `check_safety()` method that wraps SafetyGate. Commands call this before dangerous operations; the gate checks action level against allowed scope.

6. **pyproject.toml:195-237** - Import contracts via import-linter. The `ignore_imports` lists document exactly which legacy modules still violate contracts and why.

## Try it yourself

```bash
# List available schemas
./venv/bin/python -m brat schema
# Output: AdapterInfo, AdvRecord, BdAddr, ...

# Get JSON schema for a specific type
./venv/bin/python -m brat schema AdvRecord | head -20
# Output: JSON Schema with $defs, properties, required fields

# Unknown schema shows error and hint
./venv/bin/python -m brat schema NotAType
# Output: error: Unknown schema: NotAType
#         Available: AdapterInfo, AdvRecord, ...

# Verify exit codes
./venv/bin/python -m brat schema NotAType; echo "Exit code: $?"
# Output: Exit code: 1
```

## New concepts

- **JSON Schema** - A vocabulary for describing JSON data structures. Pydantic models have `model_json_schema()` which generates JSON Schema from the model's type annotations. Tools like OpenAPI, JSON editors, and documentation generators consume this format.

- **Exit codes** - Unix convention where 0 means success, non-zero means failure. 1 is generic error, 130 is SIGINT (128 + signal 2). Scripts use `$?` or `&&`/`||` to check results.

- **stdout/stderr separation** - Unix convention: program output goes to stdout (fd 1), diagnostics/errors go to stderr (fd 2). This lets you pipe output while still seeing errors: `brat scan | jq .` shows JSON on stdout while errors print separately.

- **SessionRecorder Protocol** - A structural typing contract (Python Protocol) that defines what methods a recorder must have. Any class with matching methods can be used - no inheritance required.

## Decisions you made

1. **TYPE_CHECKING import for RunContext in schema.py** - The schema command doesn't use the context at runtime, so the import is guarded. This avoids the import chain `schema → context → backends → bleak` while still satisfying the Protocol signature for mypy.

2. **Field named `json_schema` not `schema`** - Pydantic's BaseModel already has a `.schema` method (deprecated but present). Using `json_schema` avoids the name collision and is more explicit.

3. **Excluded enums (Status, Severity) from schema list** - Only BaseModel subclasses can call `model_json_schema()`. Enums would need different handling and aren't commonly needed as standalone schemas.

## What's fragile

1. **Lazy schema loading** - `_load_schemas()` runs on first call and populates a module-level dict. If model imports fail (missing dependency, circular import), it fails at runtime not import time. A test that calls `list_schemas()` would catch this.

2. **Contract exemption accumulation** - The `ignore_imports` list in pyproject.toml has 16 entries now. Each legacy module migration should remove its exemption, but there's no automated check that the list shrinks over time.

3. **Exit code consistency** - Each command that calls `typer.Exit(1)` is a potential inconsistency. A centralized error handler would be safer, but requires refactoring all command error paths.
