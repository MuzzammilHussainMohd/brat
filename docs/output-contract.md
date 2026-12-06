# Output Contract

BRAT commands produce structured JSON output wrapped in an `Envelope`.
Every command outputs a single JSON object to stdout.

## Envelope Schema

```json
{
  "tool": {
    "name": "brat",
    "version": "0.5.0"
  },
  "command": "scan",
  "run_id": "a1b2c3d4...",
  "status": "ok",
  "data": { /* command-specific */ },
  "findings": [],
  "started_at": "2024-12-05T10:00:00Z",
  "finished_at": "2024-12-05T10:00:08Z"
}
```

| Field | Type | Description |
|-------|------|-------------|
| tool | ToolInfo | Tool name and version |
| command | string | Command that was run |
| run_id | string | UUID for the run |
| status | "ok" \| "error" | Outcome |
| data | object | Command-specific result |
| findings | Finding[] | Security findings |
| started_at | ISO 8601 | Start timestamp |
| finished_at | ISO 8601 | End timestamp |

## Command Examples

### adapter.list

```json
{
  "tool": {"name": "brat", "version": "0.5.0"},
  "command": "adapter.list",
  "run_id": "123e4567-e89b-12d3-a456-426614174000",
  "status": "ok",
  "data": {
    "adapters": [
      {
        "index": "hci0",
        "stable_id": "usb:0bda:8771:ABC",
        "address": {"value": "00:11:22:33:44:55", "type": "public"},
        "bus": "usb",
        "powered": true
      }
    ],
    "count": 1
  },
  "findings": [],
  "started_at": "2024-12-05T10:00:00Z",
  "finished_at": "2024-12-05T10:00:01Z"
}
```

### scan

```json
{
  "schema": "brat.result/1",
  "tool": {"name": "brat", "version": "0.5.0"},
  "command": "scan",
  "run_id": "01M96...",
  "status": "ok",
  "data": {
    "mode": "active",
    "duration_s": 10.5,
    "stopped_by": "duration",
    "filters": {
      "name": null,
      "name_re": null,
      "addresses": [],
      "service_uuids": [],
      "manufacturers": [],
      "min_rssi": null,
      "connectable": null,
      "medical": false,
      "matched": false,
      "profile": null,
      "include_cached": false
    },
    "devices": [
      {
        "address": {"value": "C1:62:63:04:05:06", "type": "random_static"},
        "rotating": false,
        "names": ["GlucoSense"],
        "name": "GlucoSense",
        "first_seen": "2026-12-06T10:00:00Z",
        "last_seen": "2026-12-06T10:00:08Z",
        "updates": 5,
        "interval_ms_est": 1250.0,
        "interval_approx": true,
        "rssi": {"last": -45, "min": -50, "max": -42, "avg": -46.0, "samples": 5},
        "tx_power": null,
        "connectable": true,
        "service_uuids": ["00001808-0000-1000-8000-00805f9b34fb"],
        "service_names": {"00001808-0000-1000-8000-00805f9b34fb": "Glucose"},
        "service_data": {},
        "manufacturer_data": {},
        "manufacturers": {},
        "medical": {
          "confidence": "high",
          "reasons": [{"kind": "sig_health_service", "detail": "Glucose"}]
        },
        "matches": [
          {"profile": "glucosense-open", "score": 0.61, "reasons": ["name", "service_uuid:00001808"], "kinds": 2}
        ],
        "seen_live": true,
        "source": "live",
        "recent": []
      }
    ],
    "totals": {
      "devices": 1,
      "live": 1,
      "cached_only": 0,
      "medical": 1,
      "matched": 1
    },
    "backend_limits": []
  },
  "findings": [],
  "started_at": "2026-12-06T10:00:00Z",
  "finished_at": "2026-12-06T10:00:10Z"
}
```

#### ScanDevice Fields

| Field | Type | Description |
|-------|------|-------------|
| address | BdAddr | Address with type (public, random_static, random_rpa, random_nrpa) |
| rotating | bool | True if address is RPA/NRPA |
| name | string \| null | Best current name |
| names | string[] | All distinct names seen |
| first_seen | ISO 8601 | First advertisement timestamp |
| last_seen | ISO 8601 | Most recent advertisement |
| updates | int | Advertisement update count |
| interval_ms_est | float \| null | Median interval between updates |
| interval_approx | bool | True on BlueZ (approximate) |
| rssi | RssiStats | Signal strength statistics |
| connectable | bool \| null | True if device accepts connections |
| service_uuids | string[] | Advertised service UUIDs (128-bit) |
| service_names | object | UUID -> SIG name mapping |
| medical | MedicalTag \| null | Medical device classification |
| matches | ProfileMatch[] | Matched profiles, sorted by score |
| seen_live | bool | True if seen during this scan |
| source | "live" \| "cache" | Data source |

#### Streaming Events (JSONL mode)

With `--format jsonl`, scan emits real-time events:

```bash
brat --format jsonl scan -d 30
```

**scan.started**
```json
{"schema":"brat.event/1","run_id":"01M96...","ts":"2026-12-06T10:00:00Z","type":"scan.started","data":{"mode":"active","duration":30,"filters":{}}}
```

**device.new** - First sighting of a device
```json
{"schema":"brat.event/1","run_id":"01M96...","ts":"2026-12-06T10:00:01Z","type":"device.new","data":{"address":"C1:62:63:04:05:06","address_type":"random_static","name":"GlucoSense","rssi":-45}}
```

**device.update** - Existing device update (throttled to ≤1/s per device)
```json
{"schema":"brat.event/1","run_id":"01M96...","ts":"2026-12-06T10:00:02Z","type":"device.update","data":{"address":"C1:62:63:04:05:06","rssi":-48,"updates":3}}
```

**device.medical** - Device tagged as medical
```json
{"schema":"brat.event/1","run_id":"01M96...","ts":"2026-12-06T10:00:01Z","type":"device.medical","data":{"address":"C1:62:63:04:05:06","confidence":"high","reasons":["Glucose"]}}
```

**device.match** - Profile matched
```json
{"schema":"brat.event/1","run_id":"01M96...","ts":"2026-12-06T10:00:01Z","type":"device.match","data":{"address":"C1:62:63:04:05:06","profile":"glucosense-open","score":0.61,"reasons":["name","service_uuid:00001808"]}}
```

**scan.stats** - Periodic stats (every 5s, independent timer)
```json
{"schema":"brat.event/1","run_id":"01M96...","ts":"2026-12-06T10:00:05Z","type":"scan.stats","data":{"elapsed_s":5.0,"devices":3,"medical":1,"matched":1}}
```

**result** - Final envelope (same as JSON mode)
```json
{"schema":"brat.result/1","tool":{...},"command":"scan","status":"ok","data":{...}}
```

### enum

```json
{
  "tool": {"name": "brat", "version": "0.5.0"},
  "command": "enum",
  "run_id": "123e4567-e89b-12d3-a456-426614174002",
  "status": "ok",
  "data": {
    "address": "AA:BB:CC:DD:EE:FF",
    "services": [
      {
        "uuid": "00001800-0000-1000-8000-00805f9b34fb",
        "name": "Generic Access",
        "characteristics": [
          {
            "uuid": "00002a00-0000-1000-8000-00805f9b34fb",
            "name": "Device Name",
            "properties": ["read"]
          }
        ]
      }
    ],
    "service_count": 1
  },
  "findings": [],
  "started_at": "2024-12-05T10:00:00Z",
  "finished_at": "2024-12-05T10:00:05Z"
}
```

### doctor

```json
{
  "tool": {"name": "brat", "version": "0.5.0"},
  "command": "doctor",
  "run_id": "123e4567-e89b-12d3-a456-426614174003",
  "status": "ok",
  "data": {
    "environment": {
      "kernel": "Linux 6.12.38+kali-arm64",
      "python": "3.13.14",
      "bluez": "bluetoothctl: 5.85",
      "bleak": "3.1.0",
      "bumble": "0.0.236",
      "bless": "0.3.0"
    },
    "adapters": [],
    "problems": [
      {
        "code": "ADAPTER",
        "message": "No adapters found",
        "hint": "Plug in a USB BLE adapter"
      }
    ],
    "tier": 0,
    "ready_for": [],
    "relay_checks": [],
    "single_adapter_relay": "unknown"
  },
  "findings": [],
  "started_at": "2024-12-05T10:00:00Z",
  "finished_at": "2024-12-05T10:00:02Z"
}
```

### posture

```json
{
  "tool": {"name": "brat", "version": "0.5.0"},
  "command": "posture",
  "run_id": "123e4567-e89b-12d3-a456-426614174004",
  "status": "ok",
  "data": {
    "address": "AA:BB:CC:DD:EE:FF",
    "profile": "glucose",
    "vulnerabilities": []
  },
  "findings": [
    {
      "id": "finding-001",
      "severity": "medium",
      "confidence": "high",
      "category": "privacy",
      "title": "Device name contains PII",
      "description": "Device name 'John Doe Glucose' contains personal information"
    }
  ],
  "started_at": "2024-12-05T10:00:00Z",
  "finished_at": "2024-12-05T10:00:12Z"
}
```

## Status Codes

| Status | Meaning |
|--------|---------|
| ok | Command succeeded |
| error | Command failed |

## Exit Codes

| Code | Meaning |
|------|---------|
| 0 | Success |
| 1 | General error |
| 2 | Usage error (bad arguments) |
| 3 | Backend unsupported |
| 4 | Permission denied (needs sudo) |
| 5 | Target not found |
| 6 | Safety refused (out of scope) |
| 130 | Interrupted (SIGINT) |

## stdout Discipline

- **JSON mode** (`--format json`): Single JSON object to stdout. Errors go to stderr.
- **Text mode** (default): Rich-formatted human output to stdout.
- **JSONL mode** (`--format jsonl`): Compact JSON for streaming.

Warnings and errors go to stderr in all modes.
