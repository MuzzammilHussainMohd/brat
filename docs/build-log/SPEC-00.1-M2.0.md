# SPEC-00.1 M2.0: M1 Follow-ups

## What this milestone added

M2.0 replaces hollow tests with actual behavior tests and fixes packaging issues. The replay divergence test now records a session with a fake backend, edits the recorded write bytes, replays it, and asserts `REPLAY_DIVERGED` is raised. The roundtrip test records scan/connect/read events and verifies replay produces identical data. The interrupt test spawns a subprocess, sends SIGINT, and verifies exit code 130. The dry-run test verifies the safety gate provides the flag for commands to check. Packaging was fixed by adding `[tool.uv] environments = ["sys_platform == 'linux'"]` to work around the bleak/bless Windows winrt dependency conflict. Lazy bless import now raises `AdapterError(exit=3)` with the hint `uv sync --extra peripheral`. The `brat.commands.schema` module was added to the mypy strict list.

## How the pieces connect

```
Session recording/replay:
  SessionWriter.write(op, **data) → {"t": ..., "op": "write", "uuid": ..., "value": "..."}
  ReplayBackend.open() → loads events
  ReplayConnection.write_characteristic() → compares value to recorded
                                          → raises ReplayDivergedError if different

Interrupt handling:
  CLI main() → try: app() except KeyboardInterrupt → sys.exit(130)
  Subprocess test: Popen → send_signal(SIGINT) → assert returncode == 130

Lazy bless import:
  core.peripheral._require_bless() → try import bless
                                   → except ImportError: raise AdapterError(exit=3)

uv packaging:
  [tool.uv] environments = ["sys_platform == 'linux'"]
  → uv resolves only for Linux, avoiding Windows bleak/bless conflict
```

## Key code to read

1. **src/brat/backends/replay.py:235-252** - `write_characteristic()` with divergence detection: compares actual write value to recorded value, raises `ReplayDivergedError` if they differ.

2. **tests/replay/test_replay_diverged.py:45-78** - Actual divergence test: records session with write, tampers with recorded bytes, replays, asserts `ReplayDivergedError` raised.

3. **tests/replay/test_record_replay.py:163-230** - Roundtrip test: records scan with 2 advertisements, replays, verifies both AdvRecords match.

4. **tests/unit/test_interrupt.py:51-80** - SIGINT subprocess test: creates script with SIGINT handler, spawns subprocess, sends signal, verifies exit 130.

5. **src/brat/core/peripheral.py:39-54** - Lazy bless import with proper error: `AdapterError(code="BLESS_NOT_INSTALLED", hint="uv sync --extra peripheral")`.

6. **pyproject.toml:4-6** - `[tool.uv] environments = ["sys_platform == 'linux'"]` to fix dependency resolution.

## Try it yourself

```bash
# uv sync now works without bless/bleak conflict
uv sync --extra dev
uv run pytest tests/replay/test_replay_diverged.py -v
# test_edited_write_bytes_raises_diverged PASSED
# test_matching_write_bytes_succeeds PASSED

uv run pytest tests/replay/test_record_replay.py::TestRecordReplayRoundtrip -v
# test_roundtrip_identical_envelope PASSED
# test_roundtrip_connection_and_read PASSED

uv run pytest tests/unit/test_interrupt.py::TestSIGINTBehavior -v
# test_sigint_during_long_command_exits_130 PASSED

# Verify no bleak/bless/bumble on import
uv run python -c "import brat, sys; print([m for m in sys.modules if m.startswith(('bleak','bless','bumble'))])"
# []
```

## New concepts

- **ReplayDivergedError** - Custom exception raised when replay diverges from recorded session. Contains `exit_code = 1` matching `REPLAY_DIVERGED` from errors.py. Used to detect when code behavior has changed from the recorded baseline.

- **subprocess SIGINT testing** - Pattern for testing signal handling: spawn subprocess with `Popen`, give it time to start, `send_signal(signal.SIGINT)`, `communicate(timeout=N)`, check `returncode`. Avoids signal-handling complications in the test process itself.

- **[tool.uv] environments** - uv configuration to limit dependency resolution to specific platforms. Prevents resolution failures from platform-specific conflicts (like bleak/bless both depending on conflicting winrt versions on Windows).

- **Lazy optional imports** - Pattern where optional dependencies are imported inside functions that need them, with try/except that raises a helpful error. Keeps base `import brat` fast and free of optional deps.

## Decisions you made

1. **ReplayDivergedError as separate exception** - Created a new exception class rather than raising `REPLAY_DIVERGED` directly, because the error needs to be raisable with a custom message while preserving the exit code.

2. **SessionWriter format at top level** - SessionWriter writes fields like `uuid`, `value` at the event's top level, not nested in `data`. Updated ReplayBackend to check both locations for compatibility.

3. **Platform-limited uv resolution** - Added `environments = ["sys_platform == 'linux'"]` rather than trying to fix the bleak/bless conflict. BRAT is Linux-focused; the Windows conflict is a bless bug.

4. **Subprocess interrupt test** - Used subprocess instead of in-process signal handling. This isolates the test from pytest's own signal handling and matches how users actually run the CLI.

## What's fragile

1. **Timing in subprocess test** - The `time.sleep(0.1)` before sending SIGINT assumes the subprocess starts within 100ms. On slow systems this could race.

2. **SessionWriter format detection** - ReplayBackend checks `"address" in event` to detect format. If a future event type has an `address` field but isn't an advertisement, this would mis-detect.

3. **bumble API type ignores** - Four `type: ignore[attr-defined]` for bumble imports that mypy's stubs don't know about. If bumble's API changes again, these may hide real errors.
