# BRAT Style Guide

This document defines BRAT's visual style, voice, and personality.
For code style, see CONTRIBUTING.md.

## Theme

### Colors

| Use | Color | Hex | Rich Tag | Where |
|-----|-------|-----|----------|-------|
| Brand | Hot Pink | #ff2e88 | `[#ff2e88]` | Table headers, titles, voice lines, MED badge |
| Accent | Cyan | #00ffff | `[cyan]` | Addresses, matched profiles, key values |
| Success | Green | #00ff00 | `[green]` | Status ok |
| Warning | Yellow | #ffff00 | `[yellow]` | Warnings |
| Error | Red | #ff0000 | `[red]` | Errors |
| Dim | Gray | - | `[dim]` | Hints, metadata |

**Pink/Cyan Rule (SPEC-01 §8)**:
- **Hot pink (#ff2e88)** for brand identity: table headers, titles, voice lines, MED badge
- **Cyan** for data: addresses, matched profiles, service UUIDs, key values

This creates visual hierarchy: pink draws attention to structure, cyan highlights content.

### Banner

The ASCII banner appears on TTY for `--help` and `brat doctor`:

```
 ____  ____      _  _____
| __ )|  _ \    / \|_   _|
|  _ \| |_) |  / _ \ | |
| |_) |  _ <  / ___ \| |
|____/|_| \_\/_/   \_\_|
  v0.5.0 - BLE Recon & Attack Toolkit
  scanning for trouble
```

The banner is suppressed when:
- `--plain` flag is passed
- `NO_COLOR` environment variable is set
- `BRAT_PLAIN` environment variable is set
- Output is not a TTY

## Voice

BRAT has a bratty, playful personality in human-readable output.
JSON output is always neutral and professional.

### Rules

1. **Deterministic**: One fixed line per situation, no randomness
2. **Fact + Fix**: Every attitude line is followed by the plain fact AND the fix
3. **Error format**: `error[CODE]: what failed`
4. **Plain mode**: `--plain`, `NO_COLOR`, `BRAT_PLAIN`, or non-TTY suppresses all attitude

### Attitude Lines

| Situation | Attitude | Fact | Fix |
|-----------|----------|------|-----|
| Doctor all good | "looking healthy! time to cause trouble." | "Tier N: all checks passed" | - |
| Doctor problems | "we've got some issues to sort out." | "Tier N: some issues found" | - |
| No adapters | "no ears to listen with!" | "No adapters found." | "Plug in a BLE adapter, then run: brat adapter list" |
| Scan start | "listening for whispers in the radio..." | "Scanning..." | - |
| Scan empty | "nothing out there. too quiet." | "No devices found." | "Try scanning longer: brat scan -t 30" |
| Connect success | "we're in!" | "Connected to {address}" | - |
| Connect fail | "left on read." | "Connection failed" | - |

### Error Messages

Errors use the format `error[CODE]: what failed`:

```
error[NO_PERMISSION]: btmgmt info denied on hci0
  hint: Run with elevated privileges: sudo btmgmt --index hci0 info

error[ADAPTER_NOT_FOUND]: No adapter matching 'hci5'
  hint: Run: brat adapter list
```

### Warning Messages

```
warning: Adapter hci0 has zero address
  hint: Run: brat adapter setup hci0
```

## Examples

### Doctor Output (TTY, with attitude)

```
 ____  ____      _  _____
| __ )|  _ \    / \|_   _|
|  _ \| |_) |  / _ \ | |
| |_) |  _ <  / ___ \| |
|____/|_| \_\/_/   \_\_|
  v0.5.0 - BLE Recon & Attack Toolkit
  scanning for trouble

ENVIRONMENT
  Kernel:  Linux 6.12.38+kali-arm64
  Python:  3.13.14
  BlueZ:   bluetoothctl: 5.85
  bleak:   3.1.0
  bumble:  0.0.236
  bless:   0.3.0

ADAPTERS
  hci0: AA:BB:CC:DD:EE:FF (usb) powered=on stable_id=usb:0bda:8771:ABC

PROBLEMS
  None

TIER
  Tier 1

READY FOR
  ready   scan
  ready   enum
  ready   posture
  ready   clone
  ready   drive
  blocked impersonate (run uv sync --extra peripheral)
  blocked inject (run uv sync --extra peripheral)

RELAY CHECKS
  Single-adapter relay: supported
    controller reports multi-role and extended advertising
    le_multi_role: True
      source: Adapter roles (D-Bus Adapter1.Roles or btmgmt info)
    ext_adv: True
      source: LE features (D-Bus LEAdvertisingManager1.SupportedFeatures)

looking healthy! time to cause trouble.
```

### Doctor Output (--plain)

```
ENVIRONMENT
  Kernel:  Linux 6.12.38+kali-arm64
  Python:  3.13.14
  BlueZ:   bluetoothctl: 5.85
  bleak:   3.1.0
  bumble:  0.0.236
  bless:   0.3.0

ADAPTERS
  hci0: AA:BB:CC:DD:EE:FF (usb) powered=on stable_id=usb:0bda:8771:ABC

PROBLEMS
  None

TIER
  Tier 1

READY FOR
  ready   scan
  ready   enum
  ready   posture
  ready   clone
  ready   drive
  blocked impersonate (run uv sync --extra peripheral)
  blocked inject (run uv sync --extra peripheral)

RELAY CHECKS
  Single-adapter relay: supported
    controller reports multi-role and extended advertising
```

### Error Output

```
error[NO_ADAPTERS]: No BLE adapters found
  hint: Plug in a USB BLE adapter, then run: brat adapter list
```

### Empty State

```
no ears to listen with! No adapters found.
  fix: Plug in a BLE adapter, then run: brat adapter list
```

## JSON Output

JSON output has no attitude, no colors, no banner:

```json
{
  "environment": {
    "kernel": "Linux 6.12.38+kali-arm64",
    "python": "3.13.14",
    "bleak": "3.1.0"
  },
  "adapters": [],
  "problems": [{
    "code": "NO_ADAPTERS",
    "message": "No BLE adapters found",
    "hint": "Plug in a USB BLE adapter"
  }],
  "tier": 0
}
```

## Accessibility

- All colors have sufficient contrast (WCAG AA)
- Errors go to stderr (can be piped separately)
- `--plain` removes all styling for screen readers
- `NO_COLOR` respected per convention
