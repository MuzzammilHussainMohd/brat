# SPEC-00.1 M4 Build Log

## Summary

M4: Real adapter discovery, doctor, setup, and tiers.

## Test Count

Expected test count with full extras (`uv sync --all-extras`):
- **660 passed, 7 skipped**

Skipped tests:
- 4x `@pytest.mark.hardware` - require real Bluetooth hardware
- 2x `@pytest.mark.vhci` - require root + hci_vhci + bluetoothd
- 1x other (varies by bless availability)

CI should run: `uv sync --extra dev --extra learn --extra peripheral`

## New Modules

### hw/mgmt.py
- Only module that spawns subprocesses for Bluetooth management
- `shell=False` always
- Argument validation (HCI index, BD_ADDR patterns)
- Never calls sudo
- On permission failure: exit 4 with exact sudo command

### hw/tiers.py
- Three-tier capability model:
  - Tier 1: Central only (scan, enum, posture, clone)
  - Tier 2: Central + Peripheral (impersonate, inject)
  - Tier 3: Relay (simultaneous central + peripheral)
- Known hardware quirks database
- `single_adapter_relay` assessment: supported / unlikely / unknown

### hw/setup.py
- `brat adapter setup` implementation
- Idempotent: second run changes nothing
- Uses `btmgmt static-addr`, not raw HCI
- Generates reproducible static addresses from stable_id

## New Tests (tests/unit/test_hw_adapters.py)

Mocked scenarios:
1. No adapter - empty list
2. bluetoothd down - btmgmt fails
3. rfkill blocked - power fails
4. powered off - detected in settings
5. permission denied - raises with sudo hint
6. One working adapter (Tier 1)
7. One adapter + bless (Tier 2 - impersonate/inject ready)
8. Two adapters (Tier 3 - relay ready)
9. Zephyr nRF52840 - zero address flagged
10. CSR8510 - ble_unreliable flagged
11. Intel - shares_radio_with_wifi flagged
12. single_adapter_relay = supported (extended advertising)
13. single_adapter_relay = unlikely (no ext adv)
14. single_adapter_relay = unknown (unrecognized hw)
15. Setup idempotency
16. Static address generation consistency
17. Argument validation (HCI index, BD_ADDR)
18. shell=False verification
19. btmgmt info parsing

## VHCI Integration Test (Optional)

`tests/integration/test_vhci.py`:
- Marked `@pytest.mark.vhci`, skipped by default
- Requires: root, hci_vhci kernel module, bluetoothd
- Attaches Bumble virtual controller to BlueZ
- Runs legacy scan/enum through real bleak

Run with: `sudo pytest -m vhci`

## tools/flash_hci.sh

Per §7.6:
- Removed address fix (use `brat adapter setup` instead)
- Removed hardcoded hci0 (takes HCI index as argument)
- Validates arguments
- Tells user exact sudo command on permission failure

## Gate Results

```
pytest -q           : 660 passed, 7 skipped
ruff check .        : All checks passed!
ruff format .       : All files formatted
mypy src/brat       : Success: no issues found
lint-imports        : Contracts: 3 kept, 0 broken
```
