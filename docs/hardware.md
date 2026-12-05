# BRAT Hardware Guide

## Capability Tiers

BRAT operates in three tiers based on available hardware:

| Tier | Hardware | Commands Available |
|------|----------|-------------------|
| 0 | No adapter | None |
| 1 | ≥1 working LE adapter | scan, enum, posture, clone, drive, impersonate, inject |
| 2 | ≥2 adapters with distinct stable_ids | All Tier 1 + relay |

**Tiers depend ONLY on hardware.** Missing Python extras (like `bless` for
peripheral mode) show as "blocked: run uv sync --extra peripheral" in the
ready-for list, never as a lower tier.

## Known Adapters

Adapters are identified by USB VID:PID. Known quirks are in
`hw/known_adapters.toml`:

| VID:PID | Chipset | Quirks |
|---------|---------|--------|
| 2fe3:000b | nRF52840 (Zephyr hci_usb) | zero_address, peripheral_capable |
| 0bda:8771 | RTL8761B | peripheral_capable |
| 0a12:0001 | CSR8510 | ble_unreliable |
| 8087:0032 | Intel AX2xx | shares_radio_with_wifi |

## Relay Checks

Single-adapter relay (using one adapter for both central and peripheral)
requires specific controller capabilities. These are checked from
controller-reported data, never from chip names:

| Check | Source | Required for Relay |
|-------|--------|-------------------|
| le_multi_role | adapter.roles (CENTRAL + PERIPHERAL) | Yes |
| ext_adv | LE features (D-Bus LEAdvertisingManager1.SupportedFeatures) | Yes |
| max_adv_sets | LEAdvertisingManager1.SupportedInstances | >1 |
| adv_set_random_addr | HCI supported commands | Yes |

If controller data is unreadable, the check returns "unknown".

## Static Address Setup

Adapters with zero address (like nRF52840 with Zephyr firmware) need a
static random address assigned:

```bash
brat adapter setup <stable-id>
```

### Address Generation

By default, BRAT generates a deterministic address from the adapter's
stable_id using SHA-256. This ensures the same adapter gets the same
address across runs.

**DEVIATION:** Uses SHA-256 instead of random generation for reproducibility.

Override with:
- CLI: `--address XX:XX:XX:XX:XX:XX`
- Config: `[adapters.<alias>].address = "XX:XX:XX:XX:XX:XX"`

### Address Validation

Static random addresses must:
1. Have top two bits = 11 (0xC0 mask)
2. Not be all-ones (0xFF:FF:FF:FF:FF:FF is reserved)

## Feature Table

| Feature | Tier 1 | Tier 2 | Notes |
|---------|--------|--------|-------|
| Passive scan | Yes | Yes | Observer only |
| Active scan | Yes | Yes | May trigger device responses |
| Connection | Yes | Yes | Central role |
| GATT enumeration | Yes | Yes | Read services/characteristics |
| GATT read | Yes | Yes | Read values |
| GATT write | Yes | Yes | Requires --allow-modify |
| Peripheral mode | Yes* | Yes | Requires bless extra |
| Impersonate | Yes* | Yes | Requires bless extra |
| Inject | Yes* | Yes | Requires bless extra |
| Relay | No | Yes | Requires 2 distinct adapters |

\* Peripheral operations require `uv sync --extra peripheral` for bless.

## Diagnostic Commands

### Check System Readiness

```bash
brat doctor
```

Shows:
- Environment (kernel, BlueZ, Python, library versions)
- Adapters (index, address, bus, stable_id)
- Problems (codes + hints)
- Tier level
- Ready-for list (commands + blockers)
- Relay checks (capabilities + sources)

### List Adapters

```bash
brat adapter list
```

Shows all discovered adapters with stable IDs.

### Setup Adapter

```bash
brat adapter setup <stable-id>
```

Configures adapter for BRAT use:
- Sets static address if needed
- Powers on adapter
- Idempotent (safe to run multiple times)

## Troubleshooting

### No Adapters Found

1. Check if Bluetooth is blocked: `rfkill list bluetooth`
2. Check if adapter is plugged in: `lsusb | grep -i bluetooth`
3. Start BlueZ: `sudo systemctl start bluetooth`

### Permission Denied

BRAT never runs sudo. On permission failure, it shows the exact command:

```
error: Permission denied: btmgmt --index hci0 info
hint: Run with elevated privileges: sudo btmgmt --index hci0 info
```

### Zero Address Adapter

nRF52840 dongles with Zephyr firmware boot with 00:00:00:00:00:00:

```bash
# Check adapter address
brat doctor

# Setup with auto-generated address
brat adapter setup usb:2fe3:000b:ABC

# Setup with custom address
brat adapter setup usb:2fe3:000b:ABC --address C0:11:22:33:44:55
```

### BlueZ Not Running

```bash
sudo systemctl start bluetooth
sudo systemctl enable bluetooth  # Start on boot
```

## User Hardware Checklist

```bash
# 1. List USB devices
lsusb

# 2. List BRAT-visible adapters
uv run brat adapter list

# 3. Check system readiness
uv run brat doctor

# 4. Setup adapter (first run)
uv run brat adapter setup <dongle-stable-id>

# 5. Verify idempotent (second run, no changes)
uv run brat adapter setup <dongle-stable-id>

# 6. Confirm all good
uv run brat doctor
```
