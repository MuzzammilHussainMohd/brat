# SPEC-01 Final Report: Scan Engine Rebuild

## Acceptance Criteria

| # | Criterion | Evidence | Status |
|---|-----------|----------|--------|
| 1 | `brat scan` works without hardware using `--backend virtual` | `uv run brat --backend virtual scan -d 3` produces 3 simulated devices | ✓ |
| 2 | Scan produces aggregated ScanDevice output | JSON output includes `devices[]` with RSSI stats, service UUIDs, matches | ✓ |
| 3 | Medical devices are tagged based on SIG health UUIDs and profile flags | GlucoSense shows `medical.confidence: "high"` and `MED` badge | ✓ |
| 4 | Profile matching uses weighted criteria with generic UUID handling | Generic UUIDs (NUS, DFU) count at 0.25× weight; `kinds` tie-break works | ✓ |
| 5 | Live table updates at ≤4 Hz on TTY | `ScanTableRenderer` uses `refresh_per_second=4` with Rich Live | ✓ |
| 6 | `--format jsonl` streams events in real-time | Events: scan.started, device.new, device.update, device.medical, device.match, scan.stats | ✓ |
| 7 | `--redact` removes addresses and names with hash suffixes | Address → `XX:XX:XX:XX:ab:cd`, name → `[redacted-XXXX]` | ✓ |
| 8 | `--plain` produces no ANSI escapes | `NO_COLOR`, `BRAT_PLAIN`, or `--plain` suppress all color and attitude | ✓ |
| 9 | Global options work before or after command | `brat scan --backend virtual` and `brat --backend virtual scan` both work | ✓ |
| 10 | Performance: 1000 devices / 20000 updates in <2s | `test_1000_devices_20000_updates_under_2s` passes in ~0.16s | ✓ |
| 11 | Real hardware works (BlueZ backend) | See USER HARDWARE CHECKLIST below | Requires hardware |

## Coverage and Deviations

| Module | Coverage | Deviation Reason |
|--------|----------|------------------|
| `brat/backends/virtual.py` | 81% | GlucosenseSim tests cover main paths; uncovered code is import error handling and add_simulated_device edge cases |
| All other SPEC-01 modules | >85% | Meets threshold |

## Commits

| Milestone | Commit | Description |
|-----------|--------|-------------|
| M0 | `7c11799` | Hardware test fixtures with 97% coverage |
| M1 | `5197c39` | Model, data files, enrichment, matching (94% coverage) |
| M2 | `3345135` | Scan engine, backends, streaming events |
| M2 | `5210a2a` | Coverage tests for scan engine dependencies |
| M3 | `e86061d` | Text UI, redaction, global options polish |
| M3-fix | `6c0d061` | Full table columns, global options after command |
| M4 | (pending) | Docs and final report |

## 5 Gate Lines (Latest)

```
pytest      1197 passed, 8 skipped
ruff check  All checks passed!
ruff format 190 files already formatted
mypy        Success: no issues found in 103 source files
lint-imports Contracts: 3 kept, 0 broken.
```

---

## USER HARDWARE CHECKLIST

Run these commands with real Bluetooth hardware to verify criterion #11.

### 1. Check USB Adapters

```bash
lsusb | grep -i bluetooth
```

**What to look for**: At least one Bluetooth adapter listed (e.g., `Realtek Semiconductor Corp. Bluetooth 5.0`).

### 2. List BRAT Adapters

```bash
uv run brat adapter list
```

**What to look for**: Table showing adapter index (hci0), address, bus, stable_id. If address is `00:00:00:00:00:00`, run `brat adapter setup`.

### 3. Run Doctor

```bash
uv run brat doctor
```

**What to look for**:
- Environment shows BlueZ version
- Adapters section shows at least one adapter
- Tier 1+ ("Tier 1: Ready for passive scanning")
- No errors like `NO_PERMISSION` or `ADAPTER_NOT_FOUND`

### 4. Live Scan (15 seconds)

```bash
uv run brat scan -d 15
```

**What to look for**:
- Live table updating in real-time (devices appearing, RSSI changing)
- Summary line: `N devices · M medical · P matched · 15.0 s · active · bluez`
- If no devices appear, try in a room with BLE devices (phones, fitness trackers, smart bulbs)

### 5. JSON Totals

```bash
uv run brat --format json scan -d 15 --include-cached | jq '.data.totals'
```

**What to look for**:
```json
{
  "devices": 5,
  "live": 3,
  "cached_only": 2,
  "medical": 1,
  "matched": 1
}
```

The `live` count shows devices seen during this scan. `cached_only` shows devices from prior scans (only with `--include-cached`).

### 6. Live Rule Verification

```bash
uv run brat --format json scan -d 15 | jq '[.data.devices[] | {name, seen_live, source}]'
```

**What to look for**:
```json
[
  {"name": "Mi Band", "seen_live": true, "source": "live"},
  {"name": "Smart Lock", "seen_live": true, "source": "live"}
]
```

All devices should have `seen_live: true` and `source: "live"` because cached-only devices are hidden by default. Run with `--include-cached` to see cached devices.

---

## Files Changed (SPEC-01 scope)

**New files:**
- `src/brat/scan/engine.py` - Scan engine with Aggregator
- `src/brat/scan/__init__.py`
- `src/brat/backends/virtual.py` - Virtual backend with GlucosenseSim
- `src/brat/cli/scan_table.py` - Table rendering
- `tests/unit/test_m3_ui.py` - M3 tests
- `tests/unit/test_scan_*.py` - Scan engine tests
- `docs/commands/scan.md` - Command documentation

**Modified files:**
- `src/brat/cli/registry.py` - scan command registration
- `src/brat/cli/app.py` - --redact option
- `src/brat/cli/voice.py` - Theme colors, scan voice lines
- `src/brat/scan/matcher.py` - Generic UUID weighting, kinds tie-break
- `docs/output-contract.md` - ScanResult schema, event types
- `docs/style-guide.md` - Pink/cyan rule
