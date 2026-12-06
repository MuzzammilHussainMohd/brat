# brat scan

Passive BLE discovery with profile fingerprinting.

## Usage

```bash
brat scan [OPTIONS]
```

## Options

| Option | Description | Default |
|--------|-------------|---------|
| `-d, --duration FLOAT` | Scan duration in seconds | 10.0 |
| `--name TEXT` | Filter by device name (substring) | - |
| `--name-re TEXT` | Filter by device name (regex) | - |
| `--address TEXT` | Filter by exact address | - |
| `--min-rssi INT` | Minimum RSSI threshold | - |
| `--medical` | Show only devices tagged as medical | false |
| `--matched` | Show only profile-matched devices | false |
| `--profile TEXT` | Filter to specific profile slug | - |
| `--no-profiles` | Skip profile fingerprinting | false |
| `--until-found TEXT` | Stop when address is found | - |
| `--count INT` | Stop after N devices | - |
| `--include-cached` | Include cached-only devices | false |
| `--no-live` | Disable live table updates | false |

## Global Options

These work before or after the command:

```bash
brat --backend virtual scan -d 5
brat scan --backend virtual -d 5    # same effect
```

| Option | Description |
|--------|-------------|
| `--format, -f` | Output format: text, json, jsonl |
| `--backend, -b` | Backend: bluez, replay, virtual |
| `--plain` | No colors, no ANSI escapes |
| `--adapter, -a` | BLE adapter (hci0, stable_id, alias) |
| `-v, --verbose` | Verbose output |
| `-q, --quiet` | Quiet output (errors only) |
| `-o, --output` | Write output to file |
| `--redact` | Redact addresses and names |

## Filter Examples

```bash
# Filter by name
brat scan --name "Glucose"
brat scan --name-re "^Gluco.*"

# Filter by address
brat scan --address "C1:62:63:04:05:06"

# Filter by RSSI (close devices only)
brat scan --min-rssi -60

# Medical devices only
brat scan --medical

# Profile-matched devices only
brat scan --matched

# Specific profile
brat scan --profile glucosense-open

# Stop on first match
brat scan --until-found "C1:62:63:04:05:06"

# Stop after 5 devices
brat scan --count 5
```

## Profile Matching

BRAT matches devices against YAML profiles in `brat/profiles/`. Each profile has a `match:` block with weighted criteria:

| Criteria | Weight | Description |
|----------|--------|-------------|
| `name` | 0.3 | Substring match (case-insensitive) |
| `name_re` | 0.3 | Regex match |
| `service_uuids` | 0.5 | Service UUID match |
| `manufacturer` | 0.4 | Manufacturer ID + optional prefix |

### Generic UUID Weighting

Some UUIDs are "generic" (used by many devices):
- Nordic UART Service (NUS)
- Device Firmware Update (DFU)
- Generic Access, Generic Attribute

**Generic UUIDs count at 0.25× weight** to prevent false matches. A device matching only NUS won't match a profile that lists NUS as the sole criterion.

### Tie-Breaking

When multiple profiles match with the same score, BRAT uses `kinds` (distinct matcher types hit) as a tie-breaker. A device matching both name and UUID (2 kinds) ranks above one matching two name patterns (1 kind).

## Medical Tagging

Devices are tagged as medical based on:

| Reason | Confidence |
|--------|------------|
| SIG Health Service UUID (Glucose, Blood Pressure, etc.) | high |
| Profile with `medical: true` | high |
| Name contains health keywords | medium |
| Vendor UUID from known medical manufacturers | medium |

Medical devices display the `MED` badge in output.

## The Live Rule

By default, `brat scan` shows only devices seen live during the scan. Cached-only devices (from prior scans) are hidden unless `--include-cached` is passed.

```bash
# Show only live devices (default)
brat scan -d 15

# Include cached devices (marked with source: "cache")
brat scan -d 15 --include-cached
```

In JSON output:
- `seen_live: true` = device was seen during this scan
- `source: "live"` or `"cache"` = where data came from

## BlueZ Limits

On Linux with BlueZ:

| Limitation | Workaround |
|------------|------------|
| Interval estimates are approximate | `interval_approx: true` in output |
| Some AD fields unavailable | Check `backend_limits` in result |
| Requires `btmgmt` for adapter setup | Run `brat adapter setup` first |

## --redact Mode

Privacy mode for sharing scan results:

```bash
brat scan --redact -d 10
```

| Field | Redacted To |
|-------|-------------|
| Address | `XX:XX:XX:XX:ab:cd` (hash suffix for distinguishability) |
| Name | `[redacted-XXXX]` (4-char hash) |

Hash suffixes use run_id as salt, so devices are distinguishable within a run but not linkable across runs.

## Output Table

Text mode displays a table with these columns:

| Column | Description |
|--------|-------------|
| # | Row number |
| Name | Device name (truncated) |
| Address | Address + type (pub/static/rpa/nrpa) |
| RSSI | Signal strength + 5-char bar |
| Seen | Advertisement update count |
| Int | Interval in ms (~prefix if approximate) |
| Conn | Connectable (Y/N/?) |
| Mfr | Manufacturer name |
| Services | Up to 2 service names + count |
| Match | Profile slug + score |
| MED | Medical badge |

Summary line: `3 devices · 1 medical · 1 matched · 5.0 s · active · virtual`

## Examples

```bash
# Basic scan
brat scan -d 10

# JSON output for scripting
brat --format json scan -d 15 | jq '.data.totals'

# JSONL streaming for real-time processing
brat --format jsonl scan -d 30 | jq -c 'select(.type == "device.new")'

# Virtual backend for testing
brat --backend virtual scan -d 3

# Redacted output for sharing
brat --redact scan -d 15 > scan-results.txt
```

## See Also

- [Output Contract](../output-contract.md) - ScanResult schema and event types
- [Style Guide](../style-guide.md) - Theme colors and formatting rules
