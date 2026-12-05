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
  "tool": {"name": "brat", "version": "0.5.0"},
  "command": "scan",
  "run_id": "123e4567-e89b-12d3-a456-426614174001",
  "status": "ok",
  "data": {
    "devices": [
      {
        "address": "AA:BB:CC:DD:EE:FF",
        "address_type": "public",
        "name": "GlucoSense-1234",
        "rssi": -65,
        "connectable": true,
        "profiles": ["glucose"]
      }
    ],
    "count": 1,
    "duration_s": 8.0
  },
  "findings": [],
  "started_at": "2024-12-05T10:00:00Z",
  "finished_at": "2024-12-05T10:00:08Z"
}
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
